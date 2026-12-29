#!/usr/bin/env python3
"""Query skill vector index with distance scores.

Usage:
    python query_skills.py "write a batch script"
    python query_skills.py "conda installer" -k 3
    python query_skills.py --stats
    python query_skills.py --list

Output shows cosine similarity scores (0-1, higher = closer match). The index lives in the `harness-skills` database
on the shared code-index services (`make code-index-up` in the dotfiles repo).
"""

import argparse
import contextlib
import sys
from collections.abc import Iterator, Mapping
from typing import Any

import chromadb.errors
from chromadb.api.models.Collection import Collection
from code_index.embedding import (
    EmbeddingSettings,
    check_collection_model,
    chroma_client,
    embedding_function,
    load_settings,
)
from llm_skills_network.common import SKILLS_DATABASE


@contextlib.contextmanager
def get_collection(settings: EmbeddingSettings) -> Iterator[Collection]:
    """Open the skills collection, refusing one built with another model.

    Args:
        settings: Service settings the collection must match.

    Returns:
        A context manager yielding the collection; it is usable only inside the with-block.
    """
    with chroma_client(SKILLS_DATABASE, settings) as client:
        try:
            collection = client.get_collection("skills")
        except (ValueError, chromadb.errors.NotFoundError):
            print("Collection 'skills' not found. Run: llm-skills-network build --skill-vectors", file=sys.stderr)
            sys.exit(1)
        check_collection_model(collection, settings)
        yield collection


def query(text: str, k: int = 5, threshold: float = 0.0) -> list[dict[str, Any]]:
    """Query the vector index and print results with scores and a recommendation.

    Args:
        text: What the task needs.
        k: Most results.
        threshold: Lowest similarity to show.

    Returns:
        Matches with name, score, description, path, and triggers, best first.
    """
    embedder = embedding_function()
    with get_collection(embedder.settings) as collection:
        # include= guarantees these fields, so read the payload untyped instead of narrowing each Optional
        results: Mapping[str, Any] = collection.query(
            query_embeddings=embedder.embed_query([text]),
            n_results=k,
            include=["documents", "metadatas", "distances"],
        )

    if not results["ids"][0]:
        print("No results found.")
        return []

    print(f'\nQuery: "{text}"')
    print("-" * 60)

    matches = []
    for doc_id, document, metadata, distance in zip(
        results["ids"][0],
        results["documents"][0],
        results["metadatas"][0],
        results["distances"][0],
        strict=True,
    ):
        score = 1 - distance  # Cosine distance to similarity

        if score < threshold:
            continue

        matches.append(
            {
                "name": metadata.get("name", doc_id),
                "score": score,
                "description": metadata.get("description", ""),
                "path": metadata.get("path", ""),
                "triggers": metadata.get("triggers", ""),
            }
        )

        preview = document[:200].replace("\n", " ")
        if len(document) > 200:
            preview += "..."

        print(f"\n{metadata.get('name', doc_id)}")
        print(f"  Score: {score:.3f}")
        print(f"  Desc: {metadata.get('description', 'N/A')}")
        if metadata.get("triggers"):
            print(f"  Triggers: {metadata['triggers'][:60]}...")
        print(f"  Preview: {preview}")

    print("-" * 60)

    if matches:
        best = matches[0]
        if best["score"] >= 0.7:
            print(f"\nRECOMMENDATION: Load '{best['name']}' (high confidence)")
        elif best["score"] >= 0.4:
            print(f"\nSUGGESTION: Consider '{best['name']}' (moderate match)")
        else:
            print("\nNO STRONG MATCH: Ask user for docs/reference")
    else:
        print("\nNO MATCH: Ask user for authoritative source")

    return matches


def show_stats() -> None:
    """Show index statistics."""
    with get_collection(load_settings()) as collection:
        total = collection.count()
        all_docs: Mapping[str, Any] = collection.get(include=["metadatas"])

    chunks_per_skill: dict[str, int] = {}
    for metadata in all_docs["metadatas"]:
        name = metadata.get("name", "unknown")
        chunks_per_skill[name] = chunks_per_skill.get(name, 0) + 1

    print("\nSkill Vector Index Statistics")
    print("=" * 40)
    print(f"Total chunks: {total}")
    print(f"Unique skills: {len(chunks_per_skill)}")
    print()
    print("By skill (chunks):")
    for name, count in sorted(chunks_per_skill.items()):
        print(f"  {name}: {count}")


def list_skills() -> None:
    """List all indexed skills."""
    with get_collection(load_settings()) as collection:
        all_docs: Mapping[str, Any] = collection.get(include=["metadatas"])

    skills: dict[str, dict[str, str]] = {}
    for metadata in all_docs["metadatas"]:
        name = metadata.get("name", "unknown")
        if name not in skills:
            skills[name] = {
                "description": metadata.get("description", ""),
                "path": metadata.get("path", ""),
            }

    print("\nIndexed Skills")
    print("=" * 60)
    for name, info in sorted(skills.items()):
        print(f"\n{name}")
        print(f"  {info['description'][:70]}..." if len(info["description"]) > 70 else f"  {info['description']}")


def main() -> None:
    """Parse arguments and run the query, stats, or list command."""
    parser = argparse.ArgumentParser(
        description="Query skill vector index with distance scores",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s "write a batch script"
  %(prog)s "conda custom installer" -k 3
  %(prog)s "frustrated customer QA" --threshold 0.4
  %(prog)s --stats
  %(prog)s --list
        """,
    )

    parser.add_argument("query", nargs="?", help="Search query")
    parser.add_argument("-k", type=int, default=5, help="Number of results (default: 5)")
    parser.add_argument("--threshold", type=float, default=0.0, help="Minimum similarity score (0-1)")
    parser.add_argument("--stats", action="store_true", help="Show index statistics")
    parser.add_argument("--list", action="store_true", help="List all indexed skills")

    args = parser.parse_args()

    if args.stats:
        show_stats()
    elif args.list:
        list_skills()
    elif args.query:
        query(args.query, args.k, args.threshold)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
