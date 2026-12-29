#!/usr/bin/env python3
"""Query the semantic code index.

Usage:
    python query.py search "fetch package metadata"
    python query.py search "async http request" --type method
    python query.py list-classes
    python query.py list-methods [ClassName]
    python query.py show ClassName.method_name
    python query.py similar method_name
"""

import argparse
import atexit
import contextlib
import functools
import json
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import chromadb.errors
from build_index_temporal import BODY_FACET, DOCSTRING_FACETS, ENTRIES_PER_ENTITY, best_per_entity
from chroma_server import check_collection_model, chroma_client, embedding_function, load_settings, repo_database
from chromadb.api.models.Collection import Collection
from chromadb.api.types import Where

SCRIPT_DIR = Path(__file__).parent
# build_index.py's own stats; stats.json in this folder belongs to build_index_temporal.py
STATS_PATH = SCRIPT_DIR / "build_index_stats.json"
# One client per process: opened on first use, closed at exit
SERVER_LIFETIME = contextlib.ExitStack()
atexit.register(SERVER_LIFETIME.close)


@functools.cache
def get_collection() -> Collection:
    """Get the code entities collection.

    Returns:
        The code_entities collection from the repo's database on the shared Chroma server.
    """
    settings = load_settings()
    client = SERVER_LIFETIME.enter_context(chroma_client(repo_database(SCRIPT_DIR.parent.parent), settings))
    try:
        collection = client.get_collection("code_entities")
    except (ValueError, chromadb.errors.NotFoundError):
        print("Index not found. Run build_index.py first.")
        sys.exit(1)
    check_collection_model(collection, settings)
    return collection


def format_result(metadata: Mapping[str, Any], document: str | None = None, show_code: bool = False) -> str:
    """Format a single result for display.

    Args:
        metadata: Chroma metadata stored by build_index.
        document: Searchable text; its `code:` section is shown when show_code is set.
        show_code: Append up to 500 characters of source.

    Returns:
        Multi-line block with type, name, location, signature, and optional decorators and code.
    """
    file_rel = Path(metadata["file"]).name
    location = f"{file_rel}:{metadata['line']}"

    if metadata["type"] == "method" and metadata.get("parent_class"):
        name = f"{metadata['parent_class']}.{metadata['name']}"
    else:
        name = metadata["name"]

    output = [
        f"\n{'=' * 60}",
        f"[{metadata['type'].upper()}] {name}",
        f"Location: {location}",
        f"Signature: {metadata['signature']}",
    ]

    if metadata.get("decorators"):
        output.append(f"Decorators: {metadata['decorators']}")

    if show_code and document:
        code_start = document.find("code: ")
        if code_start != -1:
            code = document[code_start + 6 :]
            if len(code) > 500:
                code = code[:500] + "\n... (truncated)"
            output.append(f"\n{code}")

    return "\n".join(output)


def search(
    query: str,
    entity_type: str | None = None,
    n_results: int = 5,
    show_code: bool = False,
) -> None:
    """Print the entities closest to a natural-language query, ranked by relevance.

    Args:
        query: Natural-language description of the code sought.
        entity_type: Restrict to `class`, `method`, or `function`.
        n_results: Maximum results to print.
        show_code: Include source snippets.
    """
    collection = get_collection()
    where_filter: Where | None = {"type": entity_type} if entity_type else None

    # include= guarantees these fields, so read the payload untyped instead of narrowing each Optional
    results: Mapping[str, Any] = collection.query(
        query_embeddings=embedding_function().embed_query([query]),
        n_results=n_results * ENTRIES_PER_ENTITY,
        where=where_filter,
        include=["metadatas", "documents", "distances"],
    )
    hits = best_per_entity(
        [
            # Indexes from before the split layout have one entry per entity and no entity_id
            {"entity_id": meta.get("entity_id", row_id), "metadata": meta, "document": doc, "distance": dist}
            for row_id, meta, doc, dist in zip(
                results["ids"][0],
                results["metadatas"][0],
                results["documents"][0],
                results["distances"][0],
                strict=True,
            )
        ],
        n_results,
    )

    if not hits:
        print(f"No results found for: {query}")
        return

    # A docstring entry carries no code; its function's body entry does
    docstring_hits = [hit for hit in hits if hit["metadata"].get("facet") in DOCSTRING_FACETS]
    if show_code and docstring_hits:
        bodies: Mapping[str, Any] = collection.get(
            ids=[f"{hit['entity_id']}:{BODY_FACET}" for hit in docstring_hits], include=["metadatas", "documents"]
        )
        body_by_entity = {
            meta["entity_id"]: doc for meta, doc in zip(bodies["metadatas"], bodies["documents"], strict=True)
        }
        for hit in docstring_hits:
            hit["document"] = body_by_entity.get(hit["entity_id"])

    print(f"\nSearch: '{query}'\nFound {len(hits)} results:\n")

    for rank, hit in enumerate(hits):
        print(f"[{rank + 1}] Relevance: {1 - hit['distance']:.2f}")
        print(format_result(hit["metadata"], hit["document"], show_code))


def list_classes() -> None:
    """List all classes in the index."""
    collection = get_collection()
    results: Mapping[str, Any] = collection.get(where={"type": "class"}, include=["metadatas"])

    if not results["ids"]:
        print("No classes found.")
        return

    print(f"\nClasses ({len(results['ids'])}):\n")

    by_file: dict[str, list] = {}
    for meta in results["metadatas"]:
        file_name = Path(meta["file"]).name
        by_file.setdefault(file_name, []).append(meta)

    for file_name, classes in sorted(by_file.items()):
        print(f"\n{file_name}:")
        for cls in sorted(classes, key=lambda class_meta: class_meta["line"]):
            decorators = f" ({cls['decorators']})" if cls.get("decorators") else ""
            print(f"  {cls['name']}{decorators} (line {cls['line']})")


def list_methods(class_name: str | None = None) -> None:
    """Print method signatures grouped by class.

    Args:
        class_name: Only list this class's methods; all methods when None.
    """
    collection = get_collection()

    where_filter: Where = (
        {"$and": [{"type": "method"}, {"parent_class": class_name}]} if class_name else {"type": "method"}
    )

    results: Mapping[str, Any] = collection.get(where=where_filter, include=["metadatas"])
    # Every method has exactly one non-docstring entry, so skipping docstring entries lists each once
    method_metas = [meta for meta in results["metadatas"] if meta.get("facet") not in DOCSTRING_FACETS]

    if not method_metas:
        print(f"No methods found for class {class_name}" if class_name else "No methods found")
        return

    print(f"\nMethods ({len(method_metas)}):")

    by_class: dict[str, list] = {}
    for meta in method_metas:
        parent = meta.get("parent_class") or "(module level)"
        by_class.setdefault(parent, []).append(meta)

    for cls_name, methods in sorted(by_class.items()):
        print(f"\n{cls_name}:")
        for method in sorted(methods, key=lambda method_meta: method_meta["line"]):
            sig = method["signature"].removeprefix("def ").removeprefix("async def ")
            file_name = Path(method["file"]).name
            print(f"  {sig}  [{file_name}:{method['line']}]")


def list_functions() -> None:
    """List all standalone functions."""
    collection = get_collection()
    results: Mapping[str, Any] = collection.get(where={"type": "function"}, include=["metadatas"])
    # Every function has exactly one non-docstring entry, so skipping docstring entries lists each once
    function_metas = [meta for meta in results["metadatas"] if meta.get("facet") not in DOCSTRING_FACETS]

    if not function_metas:
        print("No standalone functions found.")
        return

    print(f"\nFunctions ({len(function_metas)}):\n")

    by_file: dict[str, list] = {}
    for meta in function_metas:
        file_name = Path(meta["file"]).name
        by_file.setdefault(file_name, []).append(meta)

    for file_name, funcs in sorted(by_file.items()):
        print(f"\n{file_name}:")
        for func in sorted(funcs, key=lambda function_meta: function_meta["line"]):
            sig = func["signature"].removeprefix("def ").removeprefix("async def ")
            if func["signature"].startswith("async"):
                sig = "async " + sig
            print(f"  {sig}  (line {func['line']})")


def show(name: str) -> None:
    """Print an entity's details with source, falling back to semantic search when no exact name matches.

    Args:
        name: `name` or `ClassName.method`.
    """
    collection = get_collection()

    if "." in name:
        class_name, method_name = name.split(".", 1)
        where_filter: Where = {"$and": [{"name": method_name}, {"parent_class": class_name}]}
    else:
        where_filter = {"name": name}

    results: Mapping[str, Any] = collection.get(where=where_filter, include=["metadatas", "documents"])

    if not results["ids"]:
        search(name, n_results=3)
        return

    for meta, doc in zip(results["metadatas"], results["documents"], strict=True):
        # The body entry already shows the code; its docstring entry would print the entity twice
        if meta.get("facet") not in DOCSTRING_FACETS:
            print(format_result(meta, doc, show_code=True))


def similar(name: str, n_results: int = 5) -> None:
    """Print entities whose embeddings are nearest the named entity, excluding the entity itself.

    Args:
        name: `name` or `ClassName.method`.
        n_results: Maximum neighbours to print.
    """
    collection = get_collection()

    if "." in name:
        class_name, method_name = name.split(".", 1)
        where_filter: Where = {"$and": [{"name": method_name}, {"parent_class": class_name}]}
    else:
        where_filter = {"name": name}

    target: Mapping[str, Any] = collection.get(where=where_filter, include=["metadatas", "embeddings"])
    # Code-to-code similarity: the body vector, never the docstring one
    target_embeddings = [
        embedding
        for meta, embedding in zip(target["metadatas"], target["embeddings"], strict=True)
        if meta.get("facet") not in DOCSTRING_FACETS
    ]

    if not target_embeddings:
        print(f"Entity not found: {name}")
        return

    # The stored vector is the entity as a document, which is what its neighbours are
    results: Mapping[str, Any] = collection.query(
        query_embeddings=[target_embeddings[0]],
        n_results=(n_results + 1) * ENTRIES_PER_ENTITY,
        include=["metadatas", "distances"],
    )
    neighbours = best_per_entity(
        [
            # Indexes from before the split layout have one entry per entity and no entity_id
            {"entity_id": meta.get("entity_id", row_id), "metadata": meta, "distance": dist}
            for row_id, meta, dist in zip(
                results["ids"][0], results["metadatas"][0], results["distances"][0], strict=True
            )
        ],
        n_results + 1,
    )

    print(f"\nEntities similar to '{name}':\n")

    count = 0
    for neighbour in neighbours:
        meta, dist = neighbour["metadata"], neighbour["distance"]
        if meta["name"] == name.split(".")[-1]:
            continue
        if meta["type"] == "method" and meta.get("parent_class"):
            full_name = f"{meta['parent_class']}.{meta['name']}"
        else:
            full_name = meta["name"]
        file_name = Path(meta["file"]).name
        print(f"  {1 - dist:.2f}  {meta['type']:8}  {full_name:40}  [{file_name}:{meta['line']}]")
        count += 1
        if count >= n_results:
            break


def stats() -> None:
    """Show index statistics."""
    if STATS_PATH.exists():
        data = json.loads(STATS_PATH.read_text())
        print("\nIndex Statistics:")
        print(f"  Files indexed: {data['files']}")
        print(f"  Classes: {data['classes']}")
        print(f"  Methods: {data['methods']}")
        print(f"  Functions: {data['functions']}")
        print(f"  Total entities: {data['total']}")
    else:
        collection = get_collection()
        print(f"\nTotal indexed entities: {collection.count()}")


def main() -> None:
    """Parse the subcommand and dispatch to its query."""
    parser = argparse.ArgumentParser(description="Query the semantic code index")
    subparsers = parser.add_subparsers(dest="command", required=True)

    search_p = subparsers.add_parser("search", help="Semantic search for code")
    search_p.add_argument("query", help="Search query")
    search_p.add_argument("--type", "-t", choices=["class", "method", "function"])
    search_p.add_argument("--n-results", "-n", type=int, default=5)
    search_p.add_argument("--code", "-c", action="store_true", help="Show source code")

    subparsers.add_parser("list-classes", help="List all classes")

    methods_p = subparsers.add_parser("list-methods", help="List methods")
    methods_p.add_argument("class_name", nargs="?", help="Filter by class name")

    subparsers.add_parser("list-functions", help="List standalone functions")

    show_p = subparsers.add_parser("show", help="Show entity details")
    show_p.add_argument("name", help="Entity name (e.g., ClassName.method)")

    similar_p = subparsers.add_parser("similar", help="Find similar entities")
    similar_p.add_argument("name", help="Entity name to compare against")
    similar_p.add_argument("--n-results", "-n", type=int, default=5)

    subparsers.add_parser("stats", help="Show index statistics")

    args = parser.parse_args()

    match args.command:
        case "search":
            search(args.query, args.type, args.n_results, args.code)
        case "list-classes":
            list_classes()
        case "list-methods":
            list_methods(args.class_name)
        case "list-functions":
            list_functions()
        case "show":
            show(args.name)
        case "similar":
            similar(args.name, args.n_results)
        case "stats":
            stats()


if __name__ == "__main__":
    main()
