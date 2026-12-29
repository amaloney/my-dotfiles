#!/usr/bin/env python3
"""Generate missing docstrings for a repo the index must not edit, keeping them in the index's side table.

Cycle: `prepare` writes batches of undocumented entities to docgen/; a model answers each batch in
`batch-NNN.out.json`; `ingest` stores the answers in generated_docstrings; the next build embeds them. Only
`<repo>/.harness/code-index/` is ever written.
"""

import argparse
import contextlib
import json
import sqlite3
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

from build_index_temporal import (
    CONTAINER_TYPES,
    LEVELS,
    CodeEntity,
    attach_generated_docstrings,
    extract_from_file,
    find_files,
    init_database,
    link_parents,
    load_config,
    matches_pattern,
    resolve_collections,
)

# docblocks lives with the harness style gates, not in the per-repo copy of these scripts
sys.path.append(str(Path.home() / ".config" / "harnesses" / "scripts"))
from docblocks import PLACEHOLDER, find_helper, request_docblock  # noqa: E402  # pyrefly: ignore[missing-import]

DOCGEN_DIR = "docgen"
DEFAULT_BATCH_SIZE = 40
UNKNOWN_MODEL = "unknown"
# Docgen never stores entities, so the git stamps extraction asks for are never read
NO_COMMIT = ("", "")
ANSWER_OUTCOMES = ("stored", "empty", "placeholder", "unknown")


def describable_entities(conn: sqlite3.Connection, collections: dict[str, Path], repo_path: Path) -> list[CodeEntity]:
    """Extract every Python package, module, class, function, and method the build would index.

    Args:
        conn: Index database; supplies docstrings generated for the current sources.
        collections: Folders to scan, from resolve_collections so entity IDs match the build's.
        repo_path: Repository root; module names are relative to it.

    Returns:
        Entities with parent links and any fresh generated docstring attached.
    """
    entities = [
        entity
        for folder in collections.values()
        for python_file in find_files(folder, frozenset({".py"}))
        for entity in extract_from_file(python_file, repo_path, NO_COMMIT)[0]
    ]
    link_parents(entities)
    attach_generated_docstrings(conn, entities)
    return entities


def entity_item(entity: CodeEntity, source: str, helper: str | None) -> dict:
    """Describe one entity for the model that will write its docstring.

    Args:
        entity: Entity without a docstring.
        source: What the model reads: the definition, or for a package its modules' docstrings.
        helper: vim-doge-helper path; None leaves the skeleton out.

    Returns:
        JSON-ready item; source_hash travels with it so ingest stores the hash the docstring was written against.
    """
    item: dict[str, object] = {
        "entity_id": entity.get_id(),
        "kind": entity.entity_type,
        "qualified_name": entity.qualified_name,
        "file": entity.file_path,
        "line": entity.line_start,
        "source_hash": entity.get_source_hash(),
        "source": source,
    }
    # The helper reads the file and prints JSON; a module or package has no def line to point it at
    if helper and entity.entity_type not in CONTAINER_TYPES:
        item["skeleton"] = request_docblock(helper, Path(entity.file_path), entity.line_start)
    return item


def pack_batches(groups: list[list[dict]], batch_size: int) -> list[list[dict]]:
    """Fill batches group by group, never splitting a group, so a model sees a whole module at once.

    Args:
        groups: Items that must stay together, in order.
        batch_size: Items per batch before the next group starts a new one; a larger group gets a batch alone.

    Returns:
        Batches in order.
    """
    batches: list[list[dict]] = []
    for group in groups:
        if batches and len(batches[-1]) + len(group) <= batch_size:
            batches[-1].extend(group)
        else:
            batches.append(list(group))
    return batches


def prepare(
    index_dir: Path,
    collections: dict[str, Path],
    repo_path: Path,
    batch_size: int,
    helper: str | None,
    exclude_patterns: list[str],
) -> list[Path]:
    """Write batches of entities that have neither an author docstring nor one generated for their current source.

    Packages come last and only once every module and subpackage in them is described, since their source is
    those descriptions.

    Args:
        index_dir: The repo's `.harness/code-index`; batches go to its docgen/ folder.
        collections: Folders to scan, as the build resolves them.
        repo_path: Repository root.
        batch_size: Items per batch, see pack_batches.
        helper: vim-doge-helper path, or None when it is not installed.
        exclude_patterns: Globs matched against the whole repo-relative path (`docgen_exclude`); matching
            entities are neither asked about nor listed in their package's source, so they never hold it back.

    Returns:
        Paths of the batch files written, in order.

    Raises:
        FileExistsError: Answers from an earlier round are still waiting for ingest; new batches would renumber
            the old ones and pair answers with the wrong items.
    """
    docgen_dir = index_dir / DOCGEN_DIR
    unanswered = sorted(docgen_dir.glob("batch-*.out.json"))
    if unanswered:
        raise FileExistsError(
            f"{len(unanswered)} answered batches in {docgen_dir} are not stored yet; run ingest first"
        )
    with contextlib.closing(init_database(index_dir / "code_graph.db")) as conn:
        entities = [
            entity
            for entity in describable_entities(conn, collections, repo_path)
            if not matches_pattern(Path(entity.file_path), exclude_patterns, repo_path)
        ]

    undescribed = [entity for entity in entities if not (entity.docstring or entity.generated_docstring)]
    undescribed_ids = {entity.get_id() for entity in undescribed}
    items_by_file: dict[str, list[dict]] = {}
    for entity in undescribed:
        if entity.entity_type != "package":
            items_by_file.setdefault(entity.file_path, []).append(entity_item(entity, entity.source_code, helper))

    children_by_parent: dict[str, list[CodeEntity]] = {}
    for entity in entities:
        if entity.entity_type in CONTAINER_TYPES and entity.parent_id:
            children_by_parent.setdefault(entity.parent_id, []).append(entity)
    package_items = []
    waiting_packages = 0
    for package in (entity for entity in undescribed if entity.entity_type == "package"):
        children = sorted(children_by_parent.get(package.get_id(), []), key=lambda child: child.qualified_name)
        if any(child.get_id() in undescribed_ids for child in children):
            waiting_packages += 1
            continue
        listing = "\n".join(
            f"{child.qualified_name}: {child.docstring or child.generated_docstring}" for child in children
        )
        package_items.append([entity_item(package, listing, helper)])

    batches = [*pack_batches(list(items_by_file.values()), batch_size), *pack_batches(package_items, batch_size)]
    docgen_dir.mkdir(parents=True, exist_ok=True)
    for stale_batch in docgen_dir.glob("batch-*.json"):
        stale_batch.unlink()
    batch_paths = []
    for number, batch in enumerate(batches, start=1):
        batch_path = docgen_dir / f"batch-{number:03d}.json"
        batch_path.write_text(json.dumps(batch, indent=2))
        batch_paths.append(batch_path)
    if waiting_packages:
        print(f"{waiting_packages} package(s) wait for their modules' docstrings; run prepare again after ingest")
    return batch_paths


def ingest(index_dir: Path) -> dict[str, int]:
    """Store every answered batch in generated_docstrings, then remove the batch and its answers.

    An answer file is either `[{entity_id, docstring}]` or `{"model": ..., "docstrings": [...]}`; an entry may
    carry its own `model`.

    Args:
        index_dir: The repo's `.harness/code-index`.

    Returns:
        Answers per outcome: stored, or rejected as empty, still holding a skeleton placeholder (PLACEHOLDER), or
        naming an entity its batch never asked about.
    """
    counts = Counter(dict.fromkeys(ANSWER_OUTCOMES, 0))
    docgen_dir = index_dir / DOCGEN_DIR
    with contextlib.closing(init_database(index_dir / "code_graph.db")) as conn:
        for answers_path in sorted(docgen_dir.glob("batch-*.out.json")):
            batch_path = answers_path.with_name(answers_path.name.replace(".out.json", ".json"))
            asked = (
                {item["entity_id"]: item for item in json.loads(batch_path.read_text())} if batch_path.exists() else {}
            )
            payload = json.loads(answers_path.read_text())
            answers = payload.get("docstrings", []) if isinstance(payload, dict) else payload
            batch_model = payload.get("model", UNKNOWN_MODEL) if isinstance(payload, dict) else UNKNOWN_MODEL
            for answer in answers:
                item = asked.get(answer.get("entity_id")) if isinstance(answer, dict) else None
                docstring = str(answer.get("docstring") or "").strip() if item else ""
                outcome = (
                    "unknown"
                    if item is None
                    else "empty"
                    if not docstring
                    else "placeholder"
                    if PLACEHOLDER in docstring
                    else "stored"
                )
                counts[outcome] += 1
                if item and outcome == "stored":
                    conn.execute(
                        "INSERT OR REPLACE INTO generated_docstrings "
                        "(entity_id, kind, source_hash, docstring, model, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                        (
                            item["entity_id"],
                            item["kind"],
                            item["source_hash"],
                            docstring,
                            answer.get("model", batch_model),
                            datetime.now().isoformat(),
                        ),
                    )
            conn.commit()
            answers_path.unlink()
            batch_path.unlink(missing_ok=True)
    return dict(counts)


def docstring_status(index_dir: Path, collections: dict[str, Path], repo_path: Path) -> dict[str, dict[str, int]]:
    """Count how each level is described.

    Args:
        index_dir: The repo's `.harness/code-index`.
        collections: Folders to scan, as the build resolves them.
        repo_path: Repository root.

    Returns:
        Level mapped to counts of author, generated (for the current source), and missing docstrings.
    """
    with contextlib.closing(init_database(index_dir / "code_graph.db")) as conn:
        entities = describable_entities(conn, collections, repo_path)
    counts = {level: dict.fromkeys(("author", "generated", "missing"), 0) for level in LEVELS}
    for entity in entities:
        state = "author" if entity.docstring else "generated" if entity.generated_docstring else "missing"
        counts[entity.entity_type][state] += 1
    return counts


def main() -> None:
    """Run one docgen step against the repo this index directory belongs to."""
    parser = argparse.ArgumentParser(prog="docgen", description="Generate missing docstrings into the index")
    parser.add_argument("--source-dir", help="The folder given to build_index_temporal.py, if any, so entity IDs match")
    subparsers = parser.add_subparsers(dest="command", required=True)
    prepare_parser = subparsers.add_parser("prepare", help="Write batches of undocumented entities to docgen/")
    prepare_parser.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE)
    subparsers.add_parser("ingest", help="Store docgen/batch-NNN.out.json answers")
    subparsers.add_parser("status", help="Count author, generated, and missing docstrings by level")
    args = parser.parse_args()

    index_dir = Path(__file__).parent.resolve()
    project_root = index_dir.parent.parent
    collections = resolve_collections(project_root, args.source_dir)

    if args.command == "prepare":
        try:
            batch_paths = prepare(
                index_dir,
                collections,
                project_root,
                args.batch_size,
                find_helper(),
                load_config().get("docgen_exclude", []),
            )
        except FileExistsError as error:
            parser.exit(1, f"{error}\n")
        for batch_path in batch_paths:
            print(batch_path)
    elif args.command == "ingest":
        counts = ingest(index_dir)
        print(", ".join(f"{outcome}: {count}" for outcome, count in counts.items()))
    else:
        print(f"{'level':10} {'author':>8} {'generated':>10} {'missing':>8}")
        for level, counts in docstring_status(index_dir, collections, project_root).items():
            print(f"{level:10} {counts['author']:>8} {counts['generated']:>10} {counts['missing']:>8}")


if __name__ == "__main__":
    main()
