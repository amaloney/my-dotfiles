"""Extract one concept's skills, rules, examples, and files as JSON, and inline it into an offline HTML map.

Stdlib-only like brief.py: the page is regenerated from a hook-free CLI call and must not need the vector stack.
"""

from __future__ import annotations

import html
import json
import re
import sys
from datetime import datetime
from pathlib import Path

from llm_skills_network.brief import (
    FRONTMATTER_RE,
    axiom_name,
    display_path,
    example_rows,
    first_words,
    frontmatter_fields,
    keyword_list,
    rule_rows,
)
from llm_skills_network.common import SKILLS_DIR, skill_edges, skill_files, skill_name
from llm_skills_network.graph import concept_adjacency

TEMPLATE_PATH = Path(__file__).resolve().parent / "templates" / "concept_map.html"
DEFAULT_OUTPUT_DIR = Path.home() / ".cache" / "llm-skills-network" / "maps"
PLACEHOLDER = "/*__CONCEPT_DATA__*/null"
FENCE_RE = re.compile(r"^```.*?^```[^\n]*$", re.DOTALL | re.MULTILINE)
# Same shape as brief.RULE_ID_RE, bounded so `CO1` does not match inside `CO10` or `xCO1`
CITED_ID_RE = re.compile(r"(?<!\w)[A-Z]{1,2}\d+(?!\w)")
MARKDOWN_LINK_RE = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
# Link targets that leave the skill tree
NON_FILE_LINK_PREFIXES = ("http://", "https://", "mailto:", "#")
SKIPPED_PATH_PARTS = frozenset(["__pycache__"])


def cited_ids(text: str, defined_ids: set[str]) -> list[str]:
    """Find rule IDs a text cites; only concept-defined IDs count, so incidental tokens like `A1` do not.

    Args:
        text: Markdown to scan.
        defined_ids: Rule IDs defined somewhere in the concept.

    Returns:
        Cited IDs in first-mention order, deduplicated, ignoring fenced code.
    """
    found = CITED_ID_RE.findall(FENCE_RE.sub("", text))
    return [rule_id for rule_id in dict.fromkeys(found) if rule_id in defined_ids]


def linked_files(text: str, skill_dir: Path, skills_dir: Path) -> list[Path]:
    """Resolve relative markdown links to existing files inside the skill tree.

    Args:
        text: SKILL.md text.
        skill_dir: Folder the links are relative to.
        skills_dir: Root of the harness skill tree.

    Returns:
        Linked file paths in first-link order, deduplicated.
    """
    files: list[Path] = []
    for target in MARKDOWN_LINK_RE.findall(FENCE_RE.sub("", text)):
        if target.startswith(NON_FILE_LINK_PREFIXES):
            continue
        linked = (skill_dir / target.split("#")[0]).resolve()
        if linked.is_file() and linked.is_relative_to(skills_dir.resolve()) and linked not in files:
            files.append(linked)
    return files


def owning_skill(path: Path, members: set[str], skills_dir: Path) -> str | None:
    """Find the innermost concept skill whose folder holds a file, so nested nodes own their own files.

    Args:
        path: A file under the concept folder.
        members: Skill names in the concept.
        skills_dir: Root of the harness skill tree.

    Returns:
        The owning skill name, or None when no member folder holds it.
    """
    for folder in path.parents:
        if not folder.is_relative_to(skills_dir):
            return None
        name = str(folder.relative_to(skills_dir))
        if name in members:
            return name
    return None


def extract(concept: str, skills_dir: Path = SKILLS_DIR) -> dict:
    """Collect everything in a concept as nodes and edges for the map template.

    Args:
        concept: Top-level skill name.
        skills_dir: Root of the harness skill tree.

    Returns:
        The map document: concept, generated timestamp, nodes, edges.

    Raises:
        KeyError: The concept has no SKILL.md.
    """
    resolved_root = skills_dir.resolve()
    members = set(concept_adjacency(concept, skills_dir))
    if concept not in members:
        raise KeyError(concept)
    ordered_members = [concept] + sorted(members - {concept})
    texts = {member: (skills_dir / member / "SKILL.md").read_text(encoding="utf-8") for member in ordered_members}

    nodes: dict[str, dict] = {}
    # dict keys keep insertion order and deduplicate
    edges: dict[tuple[str, str, str], None] = {}

    for member in ordered_members:
        fields = frontmatter_fields(texts[member])
        skill_path = skills_dir / member / "SKILL.md"
        node: dict[str, object] = {
            "id": member,
            "kind": "concept" if member == concept else "node",
            "label": member.split("/")[-1] if member != concept else member,
            "parent": None if member == concept else concept,
            "path": display_path(skill_path),
            "href": skill_path.resolve().as_uri(),
            "description": fields.get("description", ""),
            "body": FRONTMATTER_RE.sub("", texts[member], count=1),
        }
        if member == concept:
            node["keywords"] = keyword_list(fields.get("keywords", ""))
        nodes[member] = node

    definers: dict[str, str] = {}
    for member in ordered_members:
        for row in rule_rows(texts[member]):
            rule_node_id = f"rule:{row.rule_id}"
            if rule_node_id in nodes:
                continue
            definers[row.rule_id] = member
            nodes[rule_node_id] = {
                "id": rule_node_id,
                "kind": "rule",
                "label": row.rule_id,
                "parent": member,
                "text": row.text,
                "short": axiom_name(row.text) if member == concept else first_words(row.text),
                "source": row.source,
                "cutoff": row.hard_cutoff,
            }
            edges[(member, rule_node_id, "defines")] = None

    for member in ordered_members:
        examples_per_rule: dict[str, int] = {}
        for example in example_rows(texts[member]):
            ordinal = examples_per_rule.get(example.rule_id, 0)
            examples_per_rule[example.rule_id] = ordinal + 1
            example_id = f"example:{example.rule_id}:{ordinal}"
            rule_node_id = f"rule:{example.rule_id}"
            known = example.rule_id in definers
            nodes[example_id] = {
                "id": example_id,
                "kind": "example",
                "label": f"{example.rule_id} example {ordinal + 1}",
                "parent": rule_node_id if known else member,
                "rule": example.rule_id,
                "cells": [list(cell) for cell in example.cells],
            }
            if known:
                edges[(example_id, rule_node_id, "illustrates")] = None

    for member in ordered_members:
        links, _nexts = skill_edges(texts[member])
        for link in sorted(links - {member}):
            if link in members:
                edges[(member, link, "routes" if member == concept else "links")] = None
                continue
            external_id = f"ext:{link}"
            external_path = skills_dir / link / "SKILL.md"
            if not external_path.is_file():
                external_path = skills_dir / f"{link}.md"
            if external_id not in nodes:
                external_text = external_path.read_text(encoding="utf-8") if external_path.is_file() else ""
                nodes[external_id] = {
                    "id": external_id,
                    "kind": "external",
                    "label": link,
                    "parent": None,
                    "path": display_path(external_path),
                    "href": external_path.resolve().as_uri(),
                    "description": frontmatter_fields(external_text).get("description", ""),
                }
            edges[(member, external_id, "external")] = None

    for member in ordered_members:
        for linked in linked_files(texts[member], skills_dir / member, skills_dir):
            reference_id = f"ref:{linked.relative_to(resolved_root)}"
            if reference_id not in nodes:
                nodes[reference_id] = {
                    "id": reference_id,
                    "kind": "reference",
                    "label": linked.name,
                    "parent": member,
                    "path": display_path(linked),
                    "href": linked.resolve().as_uri(),
                    "body": linked.read_text(encoding="utf-8", errors="replace"),
                }
            edges[(member, reference_id, "references")] = None

    referenced = {node_id.removeprefix("ref:") for node_id in nodes if node_id.startswith("ref:")}
    for path in sorted((resolved_root / concept).rglob("*")):
        relative = path.relative_to(resolved_root)
        skipped = any(part.startswith(".") or part in SKIPPED_PATH_PARTS for part in relative.parts)
        if skipped or not path.is_file() or path.name == "SKILL.md" or str(relative) in referenced:
            continue
        owner = owning_skill(path, members, resolved_root)
        if owner is None:
            continue
        file_id = f"file:{relative}"
        nodes[file_id] = {
            "id": file_id,
            "kind": "file",
            "label": path.name,
            "parent": owner,
            "path": display_path(path),
            "href": path.as_uri(),
        }
        edges[(owner, file_id, "references")] = None

    defined_ids = set(definers)
    citing_texts = [(member, texts[member]) for member in ordered_members]
    citing_texts += [(node["id"], node["text"]) for node in nodes.values() if node["kind"] == "rule"]
    citing_texts += [(node["id"], node["body"]) for node in nodes.values() if node["kind"] == "reference"]
    for source_id, text in citing_texts:
        for rule_id in cited_ids(text, defined_ids):
            if source_id in (definers[rule_id], f"rule:{rule_id}"):
                continue
            edges[(source_id, f"rule:{rule_id}", "cites")] = None

    return {
        "concept": concept,
        "generated": datetime.now().isoformat(timespec="seconds"),
        "nodes": list(nodes.values()),
        "edges": [{"source": source, "target": target, "kind": kind} for source, target, kind in edges],
    }


def page_html(data: dict, template: Path) -> str:
    """Inline map data into the template's placeholder line.

    Args:
        data: Output of `extract`.
        template: HTML file holding PLACEHOLDER on its own line.

    Returns:
        The page.

    Raises:
        ValueError: The template lacks exactly one placeholder line.
    """
    lines = template.read_text(encoding="utf-8").split("\n")
    placeholder_lines = [index for index, line in enumerate(lines) if line.strip() == PLACEHOLDER]
    if len(placeholder_lines) != 1:
        raise ValueError(f"{template}: expected one `{PLACEHOLDER}` line, found {len(placeholder_lines)}")
    # `</` inside a string would close the inline <script>; `<\/` is the same string to JSON
    lines[placeholder_lines[0]] = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    return "\n".join(lines)


def render(
    concept: str, output: Path | None = None, skills_dir: Path = SKILLS_DIR, template: Path | None = None
) -> int:
    """Write one concept's map page and print where it went.

    Args:
        concept: Top-level skill name.
        output: Page path; defaults to DEFAULT_OUTPUT_DIR/<concept>.html.
        skills_dir: Root of the harness skill tree.
        template: Page template; defaults to TEMPLATE_PATH, read at call time so tests can swap it.

    Returns:
        0 on success, 1 for an unknown concept.
    """
    if "/" in concept or not (skills_dir / concept / "SKILL.md").is_file():
        print(f"error: unknown concept '{concept}'", file=sys.stderr)
        return 1
    output = output or DEFAULT_OUTPUT_DIR / f"{concept}.html"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(page_html(extract(concept, skills_dir), template or TEMPLATE_PATH), encoding="utf-8")
    print(output)
    return 0


def render_all(output_dir: Path | None = None, skills_dir: Path = SKILLS_DIR, template: Path | None = None) -> int:
    """Write a map for every concept that has nodes, plus an index page linking them.

    Args:
        output_dir: Folder for the pages; defaults to DEFAULT_OUTPUT_DIR.
        skills_dir: Root of the harness skill tree.
        template: Page template; defaults to TEMPLATE_PATH.

    Returns:
        0 on success.
    """
    output_dir = output_dir or DEFAULT_OUTPUT_DIR
    names = [skill_name(path, skills_dir) for path in skill_files(skills_dir)]
    concepts = [name for name in names if "/" not in name and any(other.startswith(f"{name}/") for other in names)]
    index_items: list[str] = []
    for concept in concepts:
        data = extract(concept, skills_dir)
        output = output_dir / f"{concept}.html"
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(page_html(data, template or TEMPLATE_PATH), encoding="utf-8")
        print(output)
        kind_counts = {kind: sum(node["kind"] == kind for node in data["nodes"]) for kind in ("node", "rule")}
        description = next(node["description"] for node in data["nodes"] if node["kind"] == "concept")
        index_items.append(
            f'<li><a href="{html.escape(concept)}.html">{html.escape(concept)}</a>'
            f" ({kind_counts['node']} nodes, {kind_counts['rule']} rules): {html.escape(description)}</li>"
        )
    index = output_dir / "index.html"
    output_dir.mkdir(parents=True, exist_ok=True)
    index.write_text(
        '<!doctype html>\n<html><head><meta charset="utf-8"><title>Concept maps</title></head><body>\n'
        "<h1>Concept maps</h1>\n<ul>\n" + "\n".join(index_items) + "\n</ul>\n</body></html>\n",
        encoding="utf-8",
    )
    print(index)
    return 0
