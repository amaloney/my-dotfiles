#!/usr/bin/env python3
"""Query bi-temporal code knowledge graph.

Supports semantic search (ChromaDB) and temporal/relational queries (SQLite).
"""

import argparse
import contextlib
import json
import os
import sqlite3
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from build_index_temporal import DOCSTRING_FACETS, ENTRIES_PER_ENTITY, LEVELS, best_per_entity, identifier_terms
from chroma_server import (
    STAGING_SUFFIX,
    EmbeddingSettings,
    ModelMismatchError,
    ServiceUnavailableError,
    TeiEmbeddingFunction,
    check_collection_model,
    chroma_client,
    embedding_function,
    load_settings,
    repo_database,
    rerank,
    reranker_port,
)
from chromadb.api import ClientAPI
from chromadb.api.models.Collection import Collection
from chromadb.api.types import Embeddings, Where

TARGET_LEVELS = ("function", "method")
CONTAINER_LEVELS = ("package", "module", "class")
# Functions ranked before propagation re-orders them; eval_procedures tuned the weights at this depth
POOL_SIZE = 50
# On the blind gold set every package and module weight from 0 to 0.25 scored within noise (top-1 0.53 to 0.56), so
# these are kept rather than re-chosen; class similarity never helped
PROPAGATION_WEIGHTS = {"package": 0.1, "module": 0.1, "class": 0.0}
# Stops a corrupt parent cycle, as the ancestors query does
MAX_DEPTH = 64
# Refs the gate weighs and prints; enough to show alternatives without burying the verdict
GATE_RESULTS = 5
# Modules the gate prints, as places a new function could go
GATE_MODULES = 3
# Standard RRF damping; keeps one list's top hit from drowning out agreement across lists
RRF_K = 60
# Cross-encoder pairs scored per query; each costs a model pass (about 0.2 s on CPU). On the blind gold set, 30 matched
# 10 on top-1 and the gate at three times the time (median 16 s against 5 s)
RERANK_POOL = 10


@dataclass
class RankedSearch:
    """A propagated search: its refs, the modules they sit in, and why the reranker was skipped if it was."""

    refs: list[dict]
    modules: list[dict]
    # None when reranking ran or was switched off
    rerank_error: str | None


@dataclass
class EntityTree:
    """Current entities of the index as a parent forest, keyed like eval_embeddings' corpus."""

    key_by_id: dict[str, str]
    parent_by_id: dict[str, str | None]
    level_by_id: dict[str, str]


def load_entity_tree(db_path: Path, repo: Path) -> EntityTree:
    """Read every current entity's level, parent, and corpus key from the index database.

    Args:
        db_path: The index's code_graph.db.
        repo: Repository root; the index stores absolute paths, the eval corpus repo-relative ones.

    Returns:
        The tree; a path outside repo keeps its stored form.
    """
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        rows = conn.execute(
            "SELECT id, entity_type, parent_id, file_path, qualified_name FROM current_entities"
        ).fetchall()
    tree = EntityTree(key_by_id={}, parent_by_id={}, level_by_id={})
    for entity_id, level, parent_id, file_path, qualified_name in rows:
        path = Path(file_path)
        relative = path.relative_to(repo) if path.is_relative_to(repo) else path
        tree.key_by_id[entity_id] = f"{relative.as_posix()}::{qualified_name}"
        tree.parent_by_id[entity_id] = parent_id
        tree.level_by_id[entity_id] = level
    return tree


def ancestor_ids(tree: EntityTree, entity_id: str) -> list[str]:
    """Climb parent links from an entity.

    Args:
        tree: Entity tree.
        entity_id: Starting entity, not included.

    Returns:
        Enclosing entity ids, innermost first.
    """
    ancestors: list[str] = []
    parent_id = tree.parent_by_id.get(entity_id)
    while parent_id is not None and len(ancestors) < MAX_DEPTH:
        ancestors.append(parent_id)
        parent_id = tree.parent_by_id.get(parent_id)
    return ancestors


def propagated_ranking(
    function_similarities: list[tuple[str, float]],
    container_similarities: dict[str, float],
    tree: EntityTree,
    weights: dict[str, float],
) -> list[tuple[str, float]]:
    """Re-rank the function pool by own similarity plus weighted similarity of the nearest ancestor per level.

    Args:
        function_similarities: `(entity_id, similarity)` for each pooled function or method.
        container_similarities: Similarity of each package, module, and class the search returned.
        tree: Supplies ancestors.
        weights: Container level mapped to its weight.

    Returns:
        `(entity_id, score)` best first; an ancestor with no index entry (undescribed) adds nothing.
    """
    scored: list[tuple[str, float]] = []
    for entity_id, similarity in function_similarities:
        # Reversed so the innermost ancestor of a level overwrites outer ones
        nearest = {tree.level_by_id.get(ancestor): ancestor for ancestor in reversed(ancestor_ids(tree, entity_id))}
        bonus = sum(
            weight * container_similarities.get(nearest.get(level, ""), 0.0) for level, weight in weights.items()
        )
        scored.append((entity_id, similarity + bonus))
    return sorted(scored, key=lambda pair: pair[1], reverse=True)


def module_ranking(
    function_scores: list[tuple[str, float]], container_similarities: Mapping[str, float], tree: EntityTree
) -> list[tuple[str, float]]:
    """Rank modules as places a new function could go: a module scores by its own match plus its pooled functions'.

    Args:
        function_scores: `(entity_id, propagated score)` for each pooled function or method.
        container_similarities: Similarity of each package, module, and class the search returned.
        tree: Supplies each function's nearest enclosing module.

    Returns:
        `(module_id, similarity + summed function scores)` best first; a module neither matched nor holding a pooled
        function is left out.
    """
    terms = {
        entity_id: similarity
        for entity_id, similarity in container_similarities.items()
        if tree.level_by_id.get(entity_id) == "module"
    }
    for entity_id, score in function_scores:
        module_id = next(
            (ancestor for ancestor in ancestor_ids(tree, entity_id) if tree.level_by_id.get(ancestor) == "module"), None
        )
        if module_id is not None:
            terms[module_id] = terms.get(module_id, 0.0) + score
    return sorted(terms.items(), key=lambda pair: pair[1], reverse=True)


def fuse_rankings(rankings: list[list[str]]) -> list[str]:
    """Merge ranked lists by reciprocal rank, since their scores (cosine, BM25) are on unrelated scales.

    Args:
        rankings: Ranked key lists.

    Returns:
        Every key from any list, best fused rank first; ties keep the order keys first appear in.
    """
    fused: dict[str, float] = {}
    for ranking in rankings:
        for position, key in enumerate(ranking):
            fused[key] = fused.get(key, 0.0) + 1.0 / (RRF_K + position + 1)
    # sorted is stable under reverse=True, so ties stay in first-seen order
    return sorted(fused, key=lambda key: fused[key], reverse=True)


def lexical_ranking(conn: sqlite3.Connection, query: str, levels: Sequence[str], limit: int) -> list[str]:
    """Rank current entities by BM25 over their identifier terms, catching names the embedding misses.

    Args:
        conn: The index's code_graph.db.
        query: Description or draft text; split into identifier terms as the builder splits entities.
        levels: Entity types to keep.
        limit: Maximum IDs.

    Returns:
        Entity IDs, best match first; ties ordered by ID so every run agrees. Empty when the query has no
        identifier.

    Raises:
        ValueError: The index predates the entity_terms table.
    """
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'entity_terms'").fetchone():
        raise ValueError("The index has no entity_terms table for lexical search; rebuild the index")
    terms = dict.fromkeys(identifier_terms(query).split())
    if not terms or not levels:
        return []
    # Quoted so query words such as OR and NOT are searched for, not read as FTS5 operators
    match = " OR ".join(f'"{term}"' for term in terms)
    placeholders = ", ".join("?" for _ in levels)
    rows = conn.execute(
        f"""
        SELECT entity_terms.entity_id FROM entity_terms
        JOIN current_entities ON current_entities.id = entity_terms.entity_id
        WHERE entity_terms MATCH ? AND current_entities.entity_type IN ({placeholders})
        ORDER BY bm25(entity_terms), entity_terms.entity_id
        LIMIT ?
        """,  # noqa: S608 - only `?` placeholders are interpolated
        (match, *levels, limit),
    ).fetchall()
    return [row[0] for row in rows]


class CodeGraphQuery:
    """Query interface for bi-temporal code graph."""

    def __init__(self, db_dir: Path) -> None:
        """Point at an index directory; connections open lazily on first query.

        Args:
            db_dir: The repo's .harness/code-index, holding code_graph.db and stats.json.
        """
        self.db_dir = db_dir
        self.db_path = db_dir / "code_graph.db"
        self.conn: sqlite3.Connection | None = None
        self.chroma_client: ClientAPI | None = None
        self.collections: dict[str, Collection] | None = None
        self.embedder: TeiEmbeddingFunction | None = None
        self.server_lifetime = contextlib.ExitStack()

    def get_conn(self) -> sqlite3.Connection:
        """Open the SQLite graph once, with rows addressable by column name.

        Returns:
            The shared connection.
        """
        if self.conn is None:
            self.conn = sqlite3.connect(self.db_path)
            self.conn.row_factory = sqlite3.Row
        return self.conn

    def get_collections(self, collection_name: str | None = None) -> dict[str, Collection]:
        """Connect to the repo's database once and keep the connection for the object's lifetime.

        Args:
            collection_name: Restrict to this collection; all when None.

        Returns:
            Collections by name; a running build's staging collections are left out.

        Raises:
            ValueError: collection_name does not exist; the message lists the available names.
        """
        if self.collections is None:
            self.embedder = embedding_function()
            database = repo_database(self.db_dir.parent.parent)
            self.chroma_client = self.server_lifetime.enter_context(chroma_client(database, self.embedder.settings))
            self.collections = {
                listed.name: self.chroma_client.get_collection(listed.name)
                for listed in self.chroma_client.list_collections()
                if not listed.name.endswith(STAGING_SUFFIX)
            }
            for collection in self.collections.values():
                check_collection_model(collection, self.embedder.settings)
        if collection_name is None:
            return self.collections
        if collection_name not in self.collections:
            available = ", ".join(sorted(self.collections))
            raise ValueError(f"Unknown collection {collection_name!r}; available: {available}")
        return {collection_name: self.collections[collection_name]}

    def close(self) -> None:
        """Close the SQLite connection and the Chroma client if either was opened."""
        if self.conn:
            self.conn.close()
        self.server_lifetime.close()

    def search(
        self,
        query: str,
        n_results: int = 5,
        entity_type: str | None = None,
        collection_name: str | None = None,
        levels: list[str] | None = None,
        extra_filters: list[Where] | None = None,
        query_embedding: Embeddings | None = None,
    ) -> list[dict]:
        """Semantic search across collections, merged by embedding distance.

        Args:
            query: Natural-language description or source text.
            n_results: Maximum results.
            entity_type: Restrict to `class`, `method`, `function`, `section`, or `file`.
            collection_name: Restrict to one collection; all when None.
            levels: Restrict to any of these LEVELS, on top of entity_type; text chunks have no level.
            extra_filters: Chroma where clauses that must also hold, such as a facet or entity_id restriction.
            query_embedding: query already embedded through the query role; reused so repeated searches skip TEI.

        Returns:
            Result dicts ordered nearest first, each with its collection, level, parent ID, and embedding distance.

        Raises:
            RuntimeError: get_collections left no embedder to embed the query with.
        """
        filters: list[Where] = []
        if entity_type:
            filters.append({"type": entity_type})
        if levels:
            # Chroma types `$in` values as a list of any scalar, and list is invariant
            level_values: list[str | int | float | bool] = list(levels)
            filters.append({"level": {"$in": level_values}})
        filters.extend(extra_filters or [])
        where: Where | None = {"$and": filters} if len(filters) > 1 else next(iter(filters), None)
        collections = self.get_collections(collection_name)
        if self.embedder is None:
            raise RuntimeError("get_collections did not set the embedder")
        if query_embedding is None:
            # Embedded once through the query role, so instruction-tuned models see their query prefix
            query_embedding = self.embedder.embed_query([query])
        entities = []
        for name, collection in collections.items():
            # include= guarantees these fields, so read the payload untyped instead of narrowing each Optional
            results: Mapping[str, Any] = collection.query(
                query_embeddings=query_embedding,
                n_results=n_results * ENTRIES_PER_ENTITY,
                where=where,
                include=["metadatas", "documents", "distances"],
            )
            for result_index in range(len(results["documents"][0])):
                meta = results["metadatas"][0][result_index]
                distance = results["distances"][0][result_index] if results.get("distances") else None
                entities.append(
                    {
                        # Indexes from before the split layout have one entry per entity and no entity_id
                        "entity_id": meta.get("entity_id", results["ids"][0][result_index]),
                        "facet": meta.get("facet"),
                        "collection": name,
                        "name": meta.get("name"),
                        "type": meta.get("type"),
                        "level": meta.get("level"),
                        # Stored as "" because Chroma metadata cannot hold None
                        "parent_id": meta.get("parent_id") or None,
                        "qualified_name": meta.get("qualified_name"),
                        "file": meta.get("file"),
                        "line": meta.get("line"),
                        "signature": meta.get("signature"),
                        "valid_from": meta.get("valid_from"),
                        "distance": distance,
                    }
                )
        # Distances share one embedding model, so they compare across collections
        return best_per_entity(entities, n_results)

    def pool_rows(
        self,
        dense_query: str,
        query_embedding: Embeddings,
        pool_size: int,
        entity_type: str | None,
        collection_name: str | None,
        levels: list[str],
        lexical_ids: list[str] | None,
    ) -> list[dict]:
        """Gather the functions propagation re-ranks: the dense top hits, fused with the lexical top hits.

        Args:
            dense_query: Description with any draft signature; what query_embedding encodes.
            query_embedding: dense_query embedded through the query role.
            pool_size: Entities taken from each ranking and kept after fusion.
            entity_type: `function`, `method`, or None for both.
            collection_name: Restrict to one collection; all when None.
            levels: Levels of TARGET_LEVELS to pool.
            lexical_ids: The identifier ranking to fuse in; dense alone when None.

        Returns:
            Search result rows with their distance, best fused rank first.
        """
        dense_rows = self.search(
            dense_query, pool_size, entity_type, collection_name, levels, query_embedding=query_embedding
        )
        if lexical_ids is None:
            return dense_rows
        row_by_id = {row["entity_id"]: row for row in dense_rows}
        # Chroma types `$in` values as a list of any scalar, and list is invariant
        missing: list[str | int | float | bool] = [entity_id for entity_id in lexical_ids if entity_id not in row_by_id]
        if missing:
            # Lexical hits need a distance too, since propagation starts from own similarity
            fetched = self.search(
                dense_query,
                len(missing),
                entity_type,
                collection_name,
                levels,
                extra_filters=[{"entity_id": {"$in": missing}}],
                query_embedding=query_embedding,
            )
            row_by_id.update({row["entity_id"]: row for row in fetched})
        fused = fuse_rankings([[row["entity_id"] for row in dense_rows], lexical_ids])
        # A lexical hit in a collection outside collection_name has no row
        return [row_by_id[entity_id] for entity_id in fused if entity_id in row_by_id][:pool_size]

    def rerank_documents(self, entity_ids: list[str], collection_name: str | None) -> dict[str, str]:
        """Pick the text the cross-encoder judges each entity by.

        Args:
            entity_ids: Entities to describe.
            collection_name: Restrict to one collection; all when None.

        Returns:
            Entity ID mapped to its docstring-facet text, or its body text when it has no docstring.
        """
        documents: dict[str, str] = {}
        if not entity_ids:
            return documents
        id_values: list[str | int | float | bool] = list(entity_ids)
        for collection in self.get_collections(collection_name).values():
            entries: Mapping[str, Any] = collection.get(
                where={"entity_id": {"$in": id_values}}, include=["metadatas", "documents"]
            )
            for meta, document in zip(entries["metadatas"], entries["documents"], strict=True):
                entity_id = meta.get("entity_id")
                # The docstring says what code is for, as the query does; the body stands in only without one
                if meta.get("facet") in DOCSTRING_FACETS or entity_id not in documents:
                    documents[entity_id] = document
        return documents

    def reranked(
        self, rerank_query: str, refs: list[dict], collection_name: str | None, settings: EmbeddingSettings
    ) -> list[dict]:
        """Re-order the head of the propagated refs by cross-encoder score.

        Args:
            rerank_query: Description with any draft signature.
            refs: Propagated refs, best first.
            collection_name: Collection the refs came from; all when None.
            settings: Port of the rerank server.

        Returns:
            The first RERANK_POOL refs by `rerank_score`, then the rest in propagated order; equal scores keep the
            propagated order.

        Raises:
            ServiceUnavailableError: No reranker is configured or it does not answer.
        """
        reranker_port(settings)  # refuse before fetching documents nobody will score
        head = refs[:RERANK_POOL]
        documents = self.rerank_documents([ref["entity_id"] for ref in head], collection_name)
        scores = rerank(
            rerank_query, [documents.get(ref["entity_id"], ref["qualified_name"] or "") for ref in head], settings
        )
        scored = [ref | {"rerank_score": score} for ref, score in zip(head, scores, strict=True)]
        # sorted is stable under reverse=True, so ties stay in propagated order
        return [*sorted(scored, key=lambda ref: ref["rerank_score"], reverse=True), *refs[RERANK_POOL:]]

    def module_rows(
        self, function_scores: list[tuple[str, float]], container_similarities: Mapping[str, float], tree: EntityTree
    ) -> list[dict]:
        """Describe the modules module_ranking puts first, for the gate to suggest as homes for new code.

        Args:
            function_scores: `(entity_id, propagated score)` for each pooled function or method.
            container_similarities: Similarity of each package, module, and class the search returned.
            tree: Supplies each function's enclosing module.

        Returns:
            Dicts with `entity_id`, `file`, own `similarity`, module term `score`, and `summary` (first docstring line,
            author else generated, or ""), best first.
        """
        modules = module_ranking(function_scores, container_similarities, tree)
        if not modules:
            return []
        placeholders = ", ".join("?" for _ in modules)
        rows = self.get_conn().execute(
            f"""
            SELECT id, file_path, COALESCE(docstring, generated_docstring) AS docstring
            FROM current_entities WHERE id IN ({placeholders})
            """,  # noqa: S608 - only `?` placeholders are interpolated
            [module_id for module_id, _ in modules],
        )
        row_by_id = {row["id"]: row for row in rows}
        return [
            {
                "entity_id": module_id,
                "file": row_by_id[module_id]["file_path"],
                "similarity": container_similarities.get(module_id, 0.0),
                "score": score,
                "summary": (row_by_id[module_id]["docstring"] or "").partition("\n")[0],
            }
            for module_id, score in modules
        ]

    def propagated_search(
        self,
        query: str,
        n_results: int = 5,
        entity_type: str | None = None,
        collection_name: str | None = None,
        levels: list[str] | None = None,
        signature: str | None = None,
        lexical: bool = True,
        propagation: bool = True,
        reranking: bool = True,
    ) -> RankedSearch:
        """Rank functions and methods: fuse dense and lexical pools, lift by enclosing module and package, rerank.

        Args:
            query: Natural-language description or source text.
            n_results: Maximum results.
            entity_type: `function` or `method`; other types have no propagated ranking.
            collection_name: Restrict to one collection; all when None.
            levels: Narrow the pool to these of TARGET_LEVELS.
            signature: Draft signature of the code about to be written; joins the dense and rerank queries.
            lexical: Fuse the identifier ranking into the pool.
            propagation: Add the weighted similarity of enclosing containers; own similarity alone when False.
            reranking: Re-order the head of the pool with the cross-encoder.

        Returns:
            Refs best first, each with its propagated `score`, own cosine `similarity`, and `rerank_score` when
            reranked; the modules they rank; and the reranker's error when it was on but could not run.

        Raises:
            ValueError: The filters leave no function or method level, collection_name does not exist, or the
                index predates the identifier table.
            RuntimeError: get_collections left no embedder to embed the query with.
        """
        pool_levels = [level for level in levels or TARGET_LEVELS if level in TARGET_LEVELS]
        if not pool_levels or entity_type not in (None, *TARGET_LEVELS):
            raise ValueError("Propagated search ranks functions and methods only; pass --flat to search other levels")
        self.get_collections(collection_name)
        if self.embedder is None:
            raise RuntimeError("get_collections did not set the embedder")
        # The signature carries argument and return types a description often leaves out
        dense_query = f"{signature}\n{query}" if signature else query
        # Embedded once and shared, so the pool and container searches cost one TEI call
        query_embedding = self.embedder.embed_query([dense_query])
        tree = load_entity_tree(self.db_path, self.db_dir.parent.parent)
        pool_size = max(POOL_SIZE, n_results)
        lexical_levels = [level for level in pool_levels if entity_type in (None, level)]
        # Same text as the dense query: argument and type names in a draft signature are identifiers to match
        lexical_ids = lexical_ranking(self.get_conn(), dense_query, lexical_levels, pool_size) if lexical else None
        function_rows = self.pool_rows(
            dense_query,
            query_embedding,
            pool_size,
            entity_type,
            collection_name,
            pool_levels,
            lexical_ids,
        )
        container_count = sum(level in CONTAINER_LEVELS for level in tree.level_by_id.values())
        container_rows = (
            self.search(
                dense_query,
                container_count,
                None,
                collection_name,
                list(CONTAINER_LEVELS),
                query_embedding=query_embedding,
            )
            if container_count
            else []
        )
        row_by_id = {row["entity_id"]: row for row in function_rows}
        # Collections use cosine space, so similarity is one minus distance
        container_similarities = {row["entity_id"]: 1.0 - row["distance"] for row in container_rows}
        ranking = propagated_ranking(
            [(row["entity_id"], 1.0 - row["distance"]) for row in function_rows],
            container_similarities,
            tree,
            PROPAGATION_WEIGHTS if propagation else {},
        )
        refs = [
            row_by_id[entity_id] | {"score": score, "similarity": 1.0 - row_by_id[entity_id]["distance"]}
            for entity_id, score in ranking
        ]
        if lexical_ids is not None:
            # Lexical votes on the order too; feeding only the pool let similarity alone decide it
            ref_by_id = {ref["entity_id"]: ref for ref in refs}
            fused_order = fuse_rankings([[ref["entity_id"] for ref in refs], lexical_ids])
            refs = [ref_by_id[entity_id] for entity_id in fused_order if entity_id in ref_by_id]
        rerank_error = None
        if reranking:
            try:
                refs = self.reranked(dense_query, refs, collection_name, self.embedder.settings)
            except ServiceUnavailableError as error:
                # Search still answers without the optional reranker; the caller reports the fallback
                rerank_error = str(error)
        return RankedSearch(refs[:n_results], self.module_rows(ranking, container_similarities, tree), rerank_error)

    def gate(self, query: str, signature: str | None = None) -> tuple[str, RankedSearch]:
        """Decide whether the index already holds code like the description, before someone writes it anew.

        Args:
            query: Description of the code about to be written.
            signature: Draft signature of that code.

        Returns:
            `similar`, `no-match`, or `unavailable`, with the top propagated refs and modules; both are empty when
            unavailable.
        """
        unavailable = RankedSearch([], [], None)
        # A missing or empty index, or a service down, must not read as no-match and wave duplicate code through
        if not self.db_path.is_file():
            return "unavailable", unavailable
        try:
            settings = load_settings()
            ranked = self.propagated_search(query, GATE_RESULTS, signature=signature)
        except (ServiceUnavailableError, ModelMismatchError, ValueError, sqlite3.Error):
            return "unavailable", unavailable
        if not self.collections:
            return "unavailable", unavailable
        # Rerank scores are on their own scale. Without them, own similarity, not the propagated score: a lifted
        # score can pass the threshold for unrelated code
        score_key, threshold = (
            ("rerank_score", settings.rerank_gate_score)
            if ranked.rerank_error is None
            else ("similarity", settings.gate_similarity)
        )
        verdict = "similar" if any(ref[score_key] >= threshold for ref in ranked.refs) else "no-match"
        return verdict, ranked

    def similar(self, entity_name: str, n_results: int = 5) -> list[dict]:
        """Find entities similar to a given one.

        Args:
            entity_name: Exact entity name.
            n_results: Maximum neighbours.

        Returns:
            Search results with the entity itself dropped; empty when the name is unknown.
        """
        for collection in self.get_collections().values():
            results: Mapping[str, Any] = collection.get(where={"name": entity_name}, include=["metadatas", "documents"])
            # Code-to-code similarity: search with the body text, never the docstring one
            documents = [
                document
                for meta, document in zip(results["metadatas"], results["documents"], strict=True)
                if meta.get("facet") not in DOCSTRING_FACETS
            ]
            if documents:
                # The nearest hit is the entity itself
                return self.search(documents[0], n_results + 1)[1:]
        return []

    def entities_at_time(self, timestamp: str) -> list[dict]:
        """Get entities that existed at a specific time.

        Args:
            timestamp: ISO timestamp.

        Returns:
            Entity rows valid at that instant, ordered by qualified name.
        """
        conn = self.get_conn()
        cursor = conn.execute(
            """
            SELECT * FROM entities
            WHERE valid_from <= ?
              AND (valid_until IS NULL OR valid_until > ?)
            ORDER BY qualified_name
        """,
            (timestamp, timestamp),
        )
        return [dict(row) for row in cursor.fetchall()]

    def changes_since(self, timestamp: str) -> dict:
        """Get entities added/removed since a timestamp.

        Args:
            timestamp: ISO timestamp.

        Returns:
            `added` and `removed` lists of entity rows, newest first.
        """
        conn = self.get_conn()

        added = conn.execute(
            """
            SELECT qualified_name, entity_type, file_path, valid_from
            FROM entities
            WHERE valid_from > ?
            ORDER BY valid_from DESC
        """,
            (timestamp,),
        ).fetchall()

        removed = conn.execute(
            """
            SELECT qualified_name, entity_type, file_path, valid_until
            FROM entities
            WHERE valid_until IS NOT NULL AND valid_until > ?
            ORDER BY valid_until DESC
        """,
            (timestamp,),
        ).fetchall()

        return {
            "added": [dict(row) for row in added],
            "removed": [dict(row) for row in removed],
        }

    def entity_history(self, name: str) -> list[dict]:
        """Get history of an entity by name.

        Args:
            name: Exact name or a substring of the qualified name.

        Returns:
            Entity rows with their commit message, newest first.
        """
        conn = self.get_conn()
        cursor = conn.execute(
            """
            SELECT e.*, c.message as commit_message
            FROM entities e
            LEFT JOIN commits c ON e.commit_sha_from = c.sha
            WHERE e.name = ? OR e.qualified_name LIKE ?
            ORDER BY e.valid_from DESC
        """,
            (name, f"%{name}%"),
        )
        return [dict(row) for row in cursor.fetchall()]

    def callers_of(self, name: str) -> list[dict]:
        """Find all entities that call a given function/method.

        Args:
            name: Substring matched against call targets.

        Returns:
            Caller rows with the calling line, ordered by file and line.
        """
        conn = self.get_conn()
        cursor = conn.execute(
            """
            SELECT e.name, e.entity_type, e.qualified_name, e.file_path, r.line_number
            FROM relations r
            JOIN entities e ON r.source_id = e.id
            WHERE r.rel_type = 'calls'
              AND r.target_name LIKE ?
              AND r.valid_until IS NULL
            ORDER BY e.file_path, r.line_number
        """,
            (f"%{name}%",),
        )
        return [dict(row) for row in cursor.fetchall()]

    def calls_from(self, name: str) -> list[dict]:
        """Find all functions/methods called by a given entity.

        Args:
            name: Exact name or a substring of the caller's qualified name.

        Returns:
            Distinct call targets with their line, in line order.
        """
        conn = self.get_conn()
        cursor = conn.execute(
            """
            SELECT DISTINCT r.target_name, r.line_number, e.entity_type as source_type
            FROM relations r
            JOIN entities e ON r.source_id = e.id
            WHERE r.rel_type = 'calls'
              AND (e.name = ? OR e.qualified_name LIKE ?)
              AND r.valid_until IS NULL
            ORDER BY r.line_number
        """,
            (name, f"%{name}%"),
        )
        return [dict(row) for row in cursor.fetchall()]

    def inheritance_tree(self, class_name: str) -> dict:
        """Get the direct parents and children of a class.

        Args:
            class_name: Exact name or a substring of the qualified name.

        Returns:
            `class`, `inherits_from` base names, and `inherited_by` subclasses.
        """
        conn = self.get_conn()

        parents = conn.execute(
            """
            SELECT r.target_name
            FROM relations r
            JOIN entities e ON r.source_id = e.id
            WHERE r.rel_type = 'inherits'
              AND (e.name = ? OR e.qualified_name LIKE ?)
              AND r.valid_until IS NULL
        """,
            (class_name, f"%{class_name}%"),
        ).fetchall()

        children = conn.execute(
            """
            SELECT e.name, e.qualified_name
            FROM relations r
            JOIN entities e ON r.source_id = e.id
            WHERE r.rel_type = 'inherits'
              AND r.target_name LIKE ?
              AND r.valid_until IS NULL
        """,
            (f"%{class_name}%",),
        ).fetchall()

        return {
            "class": class_name,
            "inherits_from": [row[0] for row in parents],
            "inherited_by": [{"name": row[0], "qualified_name": row[1]} for row in children],
        }

    def dependencies_of(self, name: str) -> dict:
        """Get all dependencies of an entity (calls, imports, uses_type).

        Args:
            name: Exact name or a substring of the qualified name.

        Returns:
            Relation type mapped to `{name, count}` targets, most frequent first.
        """
        conn = self.get_conn()
        cursor = conn.execute(
            """
            SELECT r.rel_type, r.target_name, COUNT(*) as count
            FROM relations r
            JOIN entities e ON r.source_id = e.id
            WHERE (e.name = ? OR e.qualified_name LIKE ?)
              AND r.valid_until IS NULL
            GROUP BY r.rel_type, r.target_name
            ORDER BY r.rel_type, count DESC
        """,
            (name, f"%{name}%"),
        )

        deps = {"calls": [], "imports": [], "uses_type": [], "inherits": [], "raises": []}
        for row in cursor.fetchall():
            rel_type = row[0]
            if rel_type in deps:
                deps[rel_type].append({"name": row[1], "count": row[2]})
        return deps

    def impact_of_change(self, name: str) -> dict:
        """Count callers, subclasses, and type users that would break if an entity changed.

        Args:
            name: Substring matched against relation targets.

        Returns:
            Caller count, the first ten callers, inheritors, type users, and their total.
        """
        conn = self.get_conn()

        callers = self.callers_of(name)

        inheritors = conn.execute(
            """
            SELECT e.name, e.qualified_name, e.file_path
            FROM relations r
            JOIN entities e ON r.source_id = e.id
            WHERE r.rel_type = 'inherits'
              AND r.target_name LIKE ?
              AND r.valid_until IS NULL
        """,
            (f"%{name}%",),
        ).fetchall()

        type_users = conn.execute(
            """
            SELECT e.name, e.qualified_name, e.file_path
            FROM relations r
            JOIN entities e ON r.source_id = e.id
            WHERE (r.rel_type = 'uses_type' OR r.rel_type = 'returns')
              AND r.target_name LIKE ?
              AND r.valid_until IS NULL
        """,
            (f"%{name}%",),
        ).fetchall()

        return {
            "entity": name,
            "direct_callers": len(callers),
            "callers": callers[:10],
            "inheritors": [dict(row) for row in inheritors],
            "type_users": [dict(row) for row in type_users],
            "total_impact": len(callers) + len(inheritors) + len(type_users),
        }

    def record_fix_attempt(
        self,
        package: str,
        error_type: str,
        fix_action: str,
        error_message: str = "",
        fix_details: str = "",
        file_path: str | None = None,
        commit_sha: str | None = None,
    ) -> int:
        """Record a fix attempt as pending so update_fix_outcome can resolve it later.

        Args:
            package: Package the fix targets.
            error_type: Category of the error being fixed.
            fix_action: Kind of fix applied.
            error_message: Original error text.
            fix_details: Free-form description of the change.
            file_path: File the fix touched.
            commit_sha: Commit the fix was made against.

        Returns:
            Row ID of the new attempt.

        Raises:
            RuntimeError: SQLite reported no row ID for the insert.
        """
        conn = self.get_conn()
        cursor = conn.execute(
            """
            INSERT INTO fix_attempts
            (package, error_type, error_message, fix_action, fix_details, file_path,
             attempted_at, commit_sha, outcome)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending')
        """,
            (
                package,
                error_type,
                error_message,
                fix_action,
                fix_details,
                file_path,
                datetime.now().isoformat(),
                commit_sha,
            ),
        )
        conn.commit()
        if cursor.lastrowid is None:
            raise RuntimeError("fix_attempts insert returned no row ID")
        return cursor.lastrowid

    def update_fix_outcome(self, fix_id: int, outcome: str, notes: str = "") -> None:
        """Resolve a pending fix attempt and stamp its completion time.

        Args:
            fix_id: Row ID from record_fix_attempt.
            outcome: Result, such as `success`.
            notes: Free-form notes.
        """
        conn = self.get_conn()
        conn.execute(
            """
            UPDATE fix_attempts
            SET outcome = ?, notes = ?, completed_at = ?
            WHERE id = ?
        """,
            (outcome, notes, datetime.now().isoformat(), fix_id),
        )
        conn.commit()

    def successful_fixes_for(self, error_type: str) -> list[dict]:
        """Get successful fixes for an error type.

        Args:
            error_type: Error category to look up.

        Returns:
            Fix actions with success counts and affected packages, most frequent first.
        """
        conn = self.get_conn()
        cursor = conn.execute(
            """
            SELECT fix_action, COUNT(*) as count,
                   GROUP_CONCAT(DISTINCT package) as packages
            FROM fix_attempts
            WHERE error_type = ? AND outcome = 'success'
            GROUP BY fix_action
            ORDER BY count DESC
        """,
            (error_type,),
        )
        return [dict(row) for row in cursor.fetchall()]

    def fix_history_for_package(self, package: str) -> list[dict]:
        """Get fix attempt history for a package.

        Args:
            package: Package name.

        Returns:
            Fix attempt rows, newest first.
        """
        conn = self.get_conn()
        cursor = conn.execute(
            """
            SELECT * FROM fix_attempts
            WHERE package = ?
            ORDER BY attempted_at DESC
        """,
            (package,),
        )
        return [dict(row) for row in cursor.fetchall()]

    def fix_success_rates(self) -> list[dict]:
        """Get success rates by error type and action.

        Returns:
            Rows of the fix_success_rates view.
        """
        conn = self.get_conn()
        cursor = conn.execute("SELECT * FROM fix_success_rates")
        return [dict(row) for row in cursor.fetchall()]

    def stats(self) -> dict:
        """Get index statistics.

        Returns:
            Contents of stats.json, or an empty dict before the first build.
        """
        stats_path = self.db_dir / "stats.json"
        if stats_path.exists():
            return json.loads(stats_path.read_text())
        return {}

    def list_classes(self) -> list[dict]:
        """List all current classes.

        Returns:
            Class rows ordered by file and line.
        """
        conn = self.get_conn()
        cursor = conn.execute("""
            SELECT name, qualified_name, file_path, line_start, signature
            FROM current_entities
            WHERE entity_type = 'class'
            ORDER BY file_path, line_start
        """)
        return [dict(row) for row in cursor.fetchall()]

    def list_methods(self, class_name: str | None = None) -> list[dict]:
        """List methods, optionally filtered by class.

        Args:
            class_name: Only methods whose qualified name contains `.class_name.`; all when None.

        Returns:
            Method rows in source order.
        """
        conn = self.get_conn()
        if class_name:
            cursor = conn.execute(
                """
                SELECT e.name, e.qualified_name, e.signature, e.file_path, e.line_start
                FROM current_entities e
                WHERE e.entity_type = 'method'
                  AND e.qualified_name LIKE ?
                ORDER BY e.line_start
            """,
                (f"%.{class_name}.%",),
            )
        else:
            cursor = conn.execute("""
                SELECT name, qualified_name, signature, file_path, line_start
                FROM current_entities
                WHERE entity_type = 'method'
                ORDER BY file_path, line_start
            """)
        return [dict(row) for row in cursor.fetchall()]

    def list_functions(self) -> list[dict]:
        """List all current functions.

        Returns:
            Function rows ordered by file and line.
        """
        conn = self.get_conn()
        cursor = conn.execute("""
            SELECT name, qualified_name, signature, file_path, line_start
            FROM current_entities
            WHERE entity_type = 'function'
            ORDER BY file_path, line_start
        """)
        return [dict(row) for row in cursor.fetchall()]

    def find_duplicates(self) -> list[dict]:
        """Find entities with the same name in different files (potential code clones).

        Returns:
            Pairs of functions/methods that share a name but live in different files. These are candidates for
            consolidation or indicate copy-paste duplication.
        """
        conn = self.get_conn()
        cursor = conn.execute(r"""
            SELECT e1.name, e1.entity_type as type1, e2.entity_type as type2,
                   e1.file_path as file1, e1.line_start as line1, e1.signature as sig1,
                   e2.file_path as file2, e2.line_start as line2, e2.signature as sig2
            FROM current_entities e1
            JOIN current_entities e2 ON e1.name = e2.name AND e1.file_path < e2.file_path
            WHERE e1.entity_type IN ('function', 'method')
              AND e2.entity_type IN ('function', 'method')
              AND e1.name NOT LIKE '\_%' ESCAPE '\'
            ORDER BY e1.name, e1.file_path
        """)
        return [dict(row) for row in cursor.fetchall()]

    def show(self, name: str) -> dict | None:
        """Return the newest matching entity with up to 20 outgoing and 20 incoming calls.

        Args:
            name: Exact name or a substring of the qualified name.

        Returns:
            Entity row plus `calls` and `called_by`, or None when nothing matches.
        """
        conn = self.get_conn()
        cursor = conn.execute(
            """
            SELECT * FROM entities
            WHERE name = ? OR qualified_name LIKE ?
            ORDER BY valid_from DESC
            LIMIT 1
        """,
            (name, f"%{name}%"),
        )
        row = cursor.fetchone()
        if row:
            entity = dict(row)
            entity["calls"] = self.calls_from(name)[:20]
            entity["called_by"] = self.callers_of(name)[:20]
            return entity
        return None

    def ancestors(self, name: str) -> list[dict]:
        """Climb parent links from the entity `show` would pick, so its class, module, and package come with it.

        Args:
            name: Exact name or a substring of the qualified name.

        Returns:
            The entity then each enclosing one, innermost first, with `level`, `docstring` (author, else generated),
            and `generated` (1 when the docstring came from docgen); empty when nothing matches.
        """
        conn = self.get_conn()
        cursor = conn.execute(
            """
            WITH RECURSIVE chain(id, depth) AS (
                SELECT id, 0 FROM (
                    SELECT id FROM entities
                    WHERE name = ? OR qualified_name LIKE ?
                    ORDER BY valid_from DESC
                    LIMIT 1
                )
                UNION ALL
                SELECT e.parent_id, chain.depth + 1
                FROM chain JOIN entities e ON e.id = chain.id
                -- The depth cap stops a corrupt parent cycle from recursing forever
                WHERE e.parent_id IS NOT NULL AND chain.depth < 64
            )
            SELECT e.id, e.name, e.entity_type AS level, e.qualified_name, e.file_path, e.line_start,
                   COALESCE(e.docstring, e.generated_docstring) AS docstring,
                   e.docstring IS NULL AND e.generated_docstring IS NOT NULL AS generated
            FROM chain JOIN entities e ON e.id = chain.id
            ORDER BY chain.depth
        """,
            (name, f"%{name}%"),
        )
        return [dict(row) for row in cursor.fetchall()]


def main() -> None:
    """Parse the subcommand, run its query against this directory's index, and print the result."""
    parser = argparse.ArgumentParser(prog="query_temporal", description="Query bi-temporal code knowledge graph")
    subparsers = parser.add_subparsers(dest="command", required=True)

    search_parser = subparsers.add_parser("search", help="Semantic search for code")
    search_parser.add_argument("query", help="Search query")
    search_parser.add_argument("-n", "--results", type=int, default=5)
    search_parser.add_argument("-t", "--type", choices=["class", "method", "function", "section", "file"])
    search_parser.add_argument("-c", "--collection", help="Search one collection instead of all")
    search_parser.add_argument(
        "-l", "--level", action="append", choices=LEVELS, help="Restrict to this level; repeat to allow several"
    )
    search_parser.add_argument(
        "--flat",
        action="store_true",
        help="Rank every level by own distance alone, not functions and methods lifted by their module and package",
    )
    signature_help = "Draft signature of the code about to be written, such as 'def f(x: int) -> str'"
    search_parser.add_argument("--signature", help=signature_help)

    gate_parser = subparsers.add_parser(
        "gate", help="Say whether code like this description already exists: similar, no-match, or unavailable"
    )
    gate_parser.add_argument("query", help="Description of the code about to be written")
    gate_parser.add_argument("--signature", help=signature_help)

    similar_parser = subparsers.add_parser("similar", help="Find similar entities")
    similar_parser.add_argument("name", help="Entity name")
    similar_parser.add_argument("-n", "--results", type=int, default=5)

    callers_parser = subparsers.add_parser("callers", help="Find callers of a function/method")
    callers_parser.add_argument("name", help="Function/method name")

    calls_parser = subparsers.add_parser("calls", help="Find what a function/method calls")
    calls_parser.add_argument("name", help="Function/method name")

    inheritance_parser = subparsers.add_parser("inheritance", help="Show inheritance tree")
    inheritance_parser.add_argument("class_name", help="Class name")

    deps_parser = subparsers.add_parser("deps", help="Show dependencies of an entity")
    deps_parser.add_argument("name", help="Entity name")

    impact_parser = subparsers.add_parser("impact", help="Analyze change impact")
    impact_parser.add_argument("name", help="Entity name")

    changes_parser = subparsers.add_parser("changes", help="Show changes since a date")
    changes_parser.add_argument("since", help="ISO timestamp or days ago (e.g., '7d')")

    history_parser = subparsers.add_parser("history", help="Show entity history")
    history_parser.add_argument("name", help="Entity name")

    subparsers.add_parser("list-classes", help="List all classes")
    list_methods_parser = subparsers.add_parser("list-methods", help="List methods")
    list_methods_parser.add_argument("class_name", nargs="?", help="Filter by class")
    subparsers.add_parser("list-functions", help="List all functions")

    subparsers.add_parser("duplicates", help="Find functions/methods with same name in different files")

    show_parser = subparsers.add_parser("show", help="Show entity details")
    show_parser.add_argument("name", help="Entity name")

    ancestors_parser = subparsers.add_parser("ancestors", help="Show an entity's enclosing class, module, and package")
    ancestors_parser.add_argument("name", help="Entity name")

    subparsers.add_parser("stats", help="Show index statistics")

    subparsers.add_parser("fix-rates", help="Show fix success rates")
    fix_history_parser = subparsers.add_parser("fix-history", help="Show fix history for package")
    fix_history_parser.add_argument("package", help="Package name")

    args = parser.parse_args()

    script_dir = Path(__file__).parent
    query = CodeGraphQuery(script_dir)

    try:
        if args.command == "search":
            try:
                if args.flat:
                    # A flat search has only the dense query to carry the signature
                    text = f"{args.signature}\n{args.query}" if args.signature else args.query
                    results = query.search(text, args.results, args.type, args.collection, args.level)
                else:
                    ranked = query.propagated_search(
                        args.query, args.results, args.type, args.collection, args.level, signature=args.signature
                    )
                    results = ranked.refs
                    if ranked.rerank_error:
                        print(f"reranker: unavailable ({ranked.rerank_error})", file=sys.stderr)
            except ValueError as error:
                parser.error(str(error))
            for result in results:
                dist = f" (dist: {result['distance']:.3f})" if result.get("distance") is not None else ""
                if "score" in result:
                    dist = f" (score: {result['score']:.3f}) (similarity: {result['similarity']:.3f}){dist}"
                if "rerank_score" in result:
                    dist = f" (rerank: {result['rerank_score']:.3f}){dist}"
                print(f"[{result['collection']}] {result['type']} {result['qualified_name']}{dist}")
                if result["signature"]:
                    print(f"         {result['signature']}")

        elif args.command == "gate":
            verdict, ranked = query.gate(args.query, signature=args.signature)
            print(f"verdict: {verdict}")
            # Relative to where the gate runs (the repo root), so refs stay short; each shows the number gated on
            ref_list = ", ".join(
                f"{os.path.relpath(ref['file'])}:{ref['qualified_name']} "
                f"({ref.get('rerank_score', ref['similarity']):.2f})"
                for ref in ranked.refs
            )
            print(f"refs: {ref_list or 'none'}")
            module_list = ", ".join(
                f"{os.path.relpath(module['file'])} ({module['similarity']:.2f}){' ' if module['summary'] else ''}"
                f"{module['summary']}"
                for module in ranked.modules[:GATE_MODULES]
            )
            print(f"modules: {module_list or 'none'}")
            if ranked.rerank_error:
                print(f"reranker: unavailable, verdict from similarity ({ranked.rerank_error})")

        elif args.command == "similar":
            results = query.similar(args.name, args.results)
            for result in results:
                print(f"[{result['collection']}] {result['type']} {result['qualified_name']}")

        elif args.command == "callers":
            results = query.callers_of(args.name)
            print(f"Callers of '{args.name}':")
            for result in results:
                print(f"  {result['qualified_name']}:{result['line_number']}")

        elif args.command == "calls":
            results = query.calls_from(args.name)
            print(f"Called by '{args.name}':")
            for result in results:
                print(f"  {result['target_name']} (line {result['line_number']})")

        elif args.command == "inheritance":
            tree = query.inheritance_tree(args.class_name)
            print(f"Inheritance tree for '{tree['class']}':")
            if tree["inherits_from"]:
                print(f"  Inherits from: {', '.join(tree['inherits_from'])}")
            if tree["inherited_by"]:
                print("  Inherited by:")
                for child in tree["inherited_by"]:
                    print(f"    - {child['qualified_name']}")

        elif args.command == "deps":
            deps = query.dependencies_of(args.name)
            print(f"Dependencies of '{args.name}':")
            for rel_type, items in deps.items():
                if items:
                    print(f"  {rel_type}:")
                    for item in items[:10]:
                        print(f"    - {item['name']} ({item['count']}x)")

        elif args.command == "impact":
            impact = query.impact_of_change(args.name)
            print(f"Impact analysis for '{args.name}':")
            print(f"  Total impact: {impact['total_impact']} entities")
            print(f"  Direct callers: {impact['direct_callers']}")
            if impact["inheritors"]:
                print(f"  Inheritors: {len(impact['inheritors'])}")
            if impact["type_users"]:
                print(f"  Type users: {len(impact['type_users'])}")

        elif args.command == "changes":
            since = args.since
            if since.endswith("d"):
                days = int(since[:-1])
                since = (datetime.now() - timedelta(days=days)).isoformat()

            changes = query.changes_since(since)
            print(f"Changes since {since}:")
            if changes["added"]:
                print(f"  Added ({len(changes['added'])}):")
                for added_entity in changes["added"][:10]:
                    print(f"    + {added_entity['qualified_name']}")
            if changes["removed"]:
                print(f"  Removed ({len(changes['removed'])}):")
                for removed_entity in changes["removed"][:10]:
                    print(f"    - {removed_entity['qualified_name']}")

        elif args.command == "history":
            history = query.entity_history(args.name)
            print(f"History for '{args.name}':")
            for version in history:
                status = "removed" if version.get("valid_until") else "current"
                print(f"  {version['valid_from'][:10]} [{status}] {version['qualified_name']}")

        elif args.command == "list-classes":
            classes = query.list_classes()
            current_file = None
            for class_row in classes:
                if class_row["file_path"] != current_file:
                    current_file = class_row["file_path"]
                    print(f"\n{current_file}:")
                print(f"  {class_row['name']} (line {class_row['line_start']})")

        elif args.command == "list-methods":
            methods = query.list_methods(getattr(args, "class_name", None))
            for method in methods:
                print(f"{method['qualified_name']}")

        elif args.command == "list-functions":
            functions = query.list_functions()
            for function in functions:
                print(f"{function['qualified_name']}")

        elif args.command == "duplicates":
            duplicates = query.find_duplicates()
            if not duplicates:
                print("No duplicate function/method names found across files.")
            else:
                print(f"Found {len(duplicates)} potential duplicates:\n")
                for duplicate in duplicates:
                    print(f"{duplicate['name']} ({duplicate['type1']}/{duplicate['type2']})")
                    print(f"  1. {duplicate['file1']}:{duplicate['line1']}")
                    print(f"     {duplicate['sig1'] or '(no signature)'}")
                    print(f"  2. {duplicate['file2']}:{duplicate['line2']}")
                    print(f"     {duplicate['sig2'] or '(no signature)'}")
                    print()

        elif args.command == "show":
            entity = query.show(args.name)
            if entity:
                print(json.dumps(entity, indent=2, default=str))
            else:
                print(f"Entity '{args.name}' not found")

        elif args.command == "ancestors":
            chain = query.ancestors(args.name)
            if not chain:
                print(f"Entity '{args.name}' not found")
            for depth, ancestor in enumerate(chain):
                summary = (ancestor["docstring"] or "").partition("\n")[0]
                marker = " (generated)" if ancestor["generated"] else ""
                print(f"{'  ' * depth}{ancestor['level']} {ancestor['qualified_name']}{marker}")
                if summary:
                    print(f"{'  ' * depth}  {summary}")

        elif args.command == "stats":
            stats = query.stats()
            print(json.dumps(stats, indent=2))

        elif args.command == "fix-rates":
            rates = query.fix_success_rates()
            print("Fix success rates:")
            for rate in rates:
                print(
                    f"  {rate['error_type']} + {rate['fix_action']}: "
                    f"{rate['success_rate']}% ({rate['successes']}/{rate['total']})"
                )

        elif args.command == "fix-history":
            history = query.fix_history_for_package(args.package)
            print(f"Fix history for '{args.package}':")
            for attempt in history:
                print(
                    f"  {attempt['attempted_at'][:10]} {attempt['error_type']} -> "
                    f"{attempt['fix_action']}: {attempt['outcome']}"
                )

    finally:
        query.close()


if __name__ == "__main__":
    main()
