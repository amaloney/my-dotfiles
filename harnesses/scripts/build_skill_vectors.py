#!/usr/bin/env python3
"""Build vector index from harness skills.

Indexes:
- Skill files from ~/.config/harnesses/skills/ (dir/SKILL.md convention)
- Extracts name, description, trigger keywords, and content

Vectors live in the `harness-skills` database on the shared code-index Chroma server, embedded by its TEI server.

Deprecated entry point — use the unified CLI:
    llm-skills-network build --skill-vectors [--rebuild]

This module still hosts the implementation (imported by the CLI).
"""

import re
import sys
from pathlib import Path
from typing import Any

import chromadb.errors
import suggest_edges
from chromadb.api.models.Collection import Collection
from code_index.embedding import (
    chroma_client,
    collection_metadata,
    embedding_function,
    publish_collection,
    staging_collection,
)
from llm_skills_network import common
from llm_skills_network.common import SKILLS_DATABASE, skill_files

SKILLS_COLLECTION = "skills"


def parse_skill(skill_path: Path) -> dict[str, Any] | None:
    """Parse a skill file and extract metadata + content.

    Args:
        skill_path: A SKILL.md file.

    Returns:
        Name, description, invocation, trigger keywords, and body; None without YAML frontmatter.
    """
    content = skill_path.read_text()

    # Extract YAML frontmatter
    frontmatter_match = re.match(r"^---\s*\n(.*?)\n---\s*\n", content, re.DOTALL)
    if not frontmatter_match:
        return None

    frontmatter = frontmatter_match.group(1)
    body = content[frontmatter_match.end() :]

    # Parse frontmatter fields
    skill: dict[str, Any] = {
        "path": str(skill_path),
        "filename": skill_path.name,
    }

    for field in ["name", "description", "invocation"]:
        if field_match := re.search(rf"^{field}:\s*(.+)$", frontmatter, re.MULTILINE):
            skill[field] = field_match.group(1).strip().strip("\"'")

    if not skill.get("name"):
        skill["name"] = skill_path.stem

    # Extract trigger keywords from body (look for patterns like "batch", ".bat", etc)
    triggers = set()
    trigger_patterns = [
        r"`([^`]+)`",  # backtick code
        r"\|([^|]+)\|",  # table cells
    ]
    for pattern in trigger_patterns:
        for trigger_match in re.finditer(pattern, body):
            term = trigger_match.group(1).strip()
            if len(term) > 2 and len(term) < 30:
                triggers.add(term.lower())

    skill["triggers"] = list(triggers)[:50]  # Cap at 50
    skill["body"] = body

    return skill


def chunk_text(text: str, max_tokens: int = 400, overlap: int = 50) -> list[str]:
    """Split text into overlapping chunks.

    400 words stay far below EMBED_MAX_TOKENS, so the server never truncates a chunk.

    Args:
        text: Text to split.
        max_tokens: Words per chunk.
        overlap: Words shared by neighbouring chunks.

    Returns:
        The text itself when it fits, otherwise overlapping word windows.
    """
    words = text.split()
    if len(words) <= max_tokens:
        return [text]

    chunks = []
    start = 0
    while start < len(words):
        end = start + max_tokens
        chunk = " ".join(words[start:end])
        chunks.append(chunk)
        start = end - overlap

    return chunks


def index_skills(skills_dir: Path, collection: Collection) -> int:
    """Add every skill's chunks to the collection, which embeds them through its TEI embedding function.

    Args:
        skills_dir: Root of the harness skill tree.
        collection: Staging collection to fill.

    Returns:
        Number of chunks added.
    """
    ids: list[str] = []
    documents: list[str] = []
    metadatas: list[dict[str, str]] = []

    for skill_path in skill_files(skills_dir):
        skill = parse_skill(skill_path)
        if not skill:
            continue

        # Create embedding text: name + description + triggers + body
        embed_parts = []
        if skill.get("name"):
            embed_parts.append(f"Skill: {skill['name']}")
        if skill.get("description"):
            embed_parts.append(f"Description: {skill['description']}")
        if skill.get("triggers"):
            embed_parts.append(f"Keywords: {', '.join(skill['triggers'][:20])}")
        if skill.get("body"):
            embed_parts.append(skill["body"])

        chunks = chunk_text("\n".join(embed_parts))

        for chunk_index, chunk in enumerate(chunks):
            ids.append(f"{skill['name']}_{chunk_index}" if len(chunks) > 1 else skill["name"])
            documents.append(chunk)
            metadatas.append(
                {
                    "name": skill.get("name", ""),
                    "description": skill.get("description", ""),
                    "path": skill.get("path", ""),
                    "filename": skill.get("filename", ""),
                    "invocation": skill.get("invocation", ""),
                    "triggers": ",".join(skill.get("triggers", [])[:20]),
                }
            )
            print(f"  Indexed: {skill['name']} (chunk {chunk_index + 1}/{len(chunks)})")

    # One add: the embedding function batches the requests to TEI itself
    if ids:
        collection.add(ids=ids, documents=documents, metadatas=metadatas)  # pyrefly: ignore[bad-argument-type]
    return len(ids)


def build(rebuild: bool = False) -> int:
    """Build the skill vector index; snapshots pairwise scores at the end.

    Args:
        rebuild: Replace an existing index instead of keeping it.

    Returns:
        Exit code: 1 when the skills directory is missing, else 0.
    """
    skills_dir = common.SKILLS_DIR

    if not skills_dir.exists():
        print(f"Skills directory not found: {skills_dir}", file=sys.stderr)
        return 1

    embedder = embedding_function()
    with chroma_client(SKILLS_DATABASE, embedder.settings) as client:
        if not rebuild:
            try:
                existing = client.get_collection(SKILLS_COLLECTION).count()
            except (ValueError, chromadb.errors.NotFoundError):
                existing = 0
            if existing > 0:
                print(f"Collection has {existing} documents. Use --rebuild to reindex.")
                return 0

        # Built aside and swapped in on success, so sessions querying skills never see a half-built index
        staging = staging_collection(client, SKILLS_COLLECTION, collection_metadata(embedder.settings), embedder)
        print(f"Indexing skills from {skills_dir}...")
        chunk_count = index_skills(skills_dir, staging)
        publish_collection(client, staging, SKILLS_COLLECTION)

    print(f"\nTotal: {chunk_count} chunks indexed")
    print(f"Vector store: Chroma database {SKILLS_DATABASE}")

    # Record pairwise skill scores so drift detection has a fresh baseline
    suggest_edges.cmd_snapshot(suggest_edges.load_vectors())
    return 0


def main() -> None:
    """Deprecated shim: delegate to the unified CLI."""
    from llm_skills_network.cli import (
        main as cli_main,  # noqa: PLC0415 - cli imports this module; lazy breaks the cycle
    )

    print("deprecated: use llm-skills-network build --skill-vectors ...", file=sys.stderr)
    sys.exit(cli_main(["build", "--skill-vectors"] + sys.argv[1:]))


if __name__ == "__main__":
    main()
