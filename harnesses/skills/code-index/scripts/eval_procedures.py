#!/usr/bin/env python3
"""Compare search procedures over the live hierarchy-aware index on ground truth mined from the repository.

eval_embeddings compares models on in-memory vectors; this compares what a query does with the index already built:
flat search, a strict top-down descent (package, module, function), flat search re-scored by the similarity of each
function's enclosing class, module, and package (weights tuned on a held-out half of the queries), and flat search
fused with searches scoped to the nearest modules and classes. Each runs with and without generated docstrings.
Ground truth is eval_embeddings' commit and test tasks; the docstring task needs a docstring-free corpus, which the
live index is not.
"""

import argparse
import itertools
import json
import random
import statistics
import sys
import time
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import numpy as np
from build_index_temporal import GENERATED_DOCSTRING_FACET, get_git_info
from chromadb.api.types import Embeddings, Where
from eval_embeddings import (
    Query,
    build_commit_queries,
    build_test_queries,
    default_source_folder,
    load_corpus,
    sample_queries,
    score_rankings,
)
from query_temporal import (
    CONTAINER_LEVELS,
    POOL_SIZE,
    TARGET_LEVELS,
    CodeGraphQuery,
    EntityTree,
    ancestor_ids,
    fuse_rankings,
    load_entity_tree,
    propagated_ranking,
)

TOP_K_RESULTS = 10
# Every layout ranks POOL_SIZE deep, so MRR is MRR@POOL_SIZE for all of them
BEAM_WIDTH = 5
SCOPE_COUNT = 3
PROPAGATION_GRID = (0.0, 0.25, 0.5, 1.0)
# Each step searches its levels, restricted to descendants of the previous step's hits; () means every level
FLAT_STEPS = (((), POOL_SIZE),)
# Class is no step: functions outside any class would become unreachable
TOP_DOWN_STEPS = ((("package",), BEAM_WIDTH), (("module",), BEAM_WIDTH), (TARGET_LEVELS, POOL_SIZE))
SCOPED_STEPS = ((("module", "class"), SCOPE_COUNT), (TARGET_LEVELS, POOL_SIZE))
# flat_functions is propagation with zero weights: it separates the function-only pool from the hierarchy's effect
LAYOUTS = ("flat", "flat_functions", "top_down", "propagated", "scoped")
# Re-ranked from similarities after tuning, so run_layouts stores no ranking for them
PROPAGATION_LAYOUTS = frozenset({"propagated", "flat_functions"})
DOCSTRING_SOURCES: dict[str, list[Where]] = {
    "with_generated": [],
    "author_only": [{"facet": {"$ne": GENERATED_DOCSTRING_FACET}}],
}
PROGRESS_EVERY = 50


class Searcher(Protocol):
    """The part of CodeGraphQuery the procedures use, so tests can stand in for the server."""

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
        """Search like CodeGraphQuery.search.

        Args:
            query: Query text.
            n_results: Maximum entities.
            entity_type: Entity type filter.
            collection_name: One collection, or all.
            levels: Level filter.
            extra_filters: Further where clauses.
            query_embedding: Precomputed query vector.

        Returns:
            Rows nearest first, each with entity_id and distance.
        """
        ...


@dataclass
class SearchTrace:
    """One query's outcome under one docstring source: rankings, timings, and the inputs propagation re-scores."""

    rankings: dict[str, list[str]]
    milliseconds: dict[str, float]
    function_similarities: list[tuple[str, float]]
    container_similarities: dict[str, float]


def descendant_ids(tree: EntityTree, container_ids: Collection[str], levels: Collection[str]) -> list[str]:
    """Find entities at the given levels nested at any depth inside one of the containers.

    Args:
        tree: Entity tree.
        container_ids: Chosen containers.
        levels: Levels to return.

    Returns:
        Sorted entity ids, so the Chroma filter is the same on every run.
    """
    containers = set(container_ids)
    return sorted(
        entity_id
        for entity_id, level in tree.level_by_id.items()
        if level in levels and not containers.isdisjoint(ancestor_ids(tree, entity_id))
    )


def ranked_keys(entity_ids: list[str], tree: EntityTree) -> list[str]:  # style:allow - one rule, 5 layouts
    """Turn ranked entity ids into ranked corpus keys.

    Args:
        entity_ids: Entity ids, best first.
        tree: Supplies the keys.

    Returns:
        Keys best first, each once; an id outside the tree (a text chunk) stands for itself and keeps its slot.
    """
    return list(dict.fromkeys(tree.key_by_id.get(entity_id, entity_id) for entity_id in entity_ids))


def rank_matrix(rankings: list[list[str]], keys: list[str]) -> np.ndarray:
    """Encode ranked lists as scores so the matrix-based metrics and fusion in eval_embeddings apply.

    Args:
        rankings: One ranked key list per row.
        keys: Column keys; must cover every ranked key.

    Returns:
        (rows, keys) array of minus the rank, -inf where a list does not contain the key.
    """
    column_by_key = {key: column for column, key in enumerate(keys)}
    scores = np.full((len(rankings), len(keys)), -np.inf)
    for row, ranking in enumerate(rankings):
        for position, key in enumerate(ranking):
            scores[row, column_by_key[key]] = -position
    return scores


def score_layout(rankings: list[list[str]], queries: list[Query]) -> dict[str, float | int]:
    """Score a layout's ranked lists with eval_embeddings' metrics.

    Args:
        rankings: Ranked keys per query.
        queries: Queries aligned with rankings.

    Returns:
        `recall_at_<TOP_K_RESULTS>`, `mrr` over the ranked depth, and `queries`.
    """
    keys = list(
        dict.fromkeys(
            [*(key for ranking in rankings for key in ranking), *(key for query in queries for key in query.relevant)]
        )
    )
    return score_rankings(rank_matrix(rankings, keys), keys, queries, top_k=TOP_K_RESULTS)


def descend(
    searcher: Searcher,
    tree: EntityTree,
    text: str,
    query_embedding: Embeddings,
    extra_filters: list[Where],
    steps: Sequence[tuple[tuple[str, ...], int]],
) -> tuple[list[dict], float]:
    """Run searches level by level, each confined to descendants of the previous step's hits.

    Args:
        searcher: Index to search.
        tree: Supplies descendants.
        text: Query text, passed along for the record; the embedding is what is searched.
        query_embedding: The query, embedded once by the caller.
        extra_filters: Where clauses every step must also satisfy.
        steps: `(levels, width)` pairs from outermost to target; empty levels search every level.

    Returns:
        The last step's rows, nearest first, and wall milliseconds including the descendant lookups.
    """
    started = time.perf_counter()
    rows: list[dict] = []
    selected: list[str] | None = None
    for levels, width in steps:
        step_filters = list(extra_filters)
        if selected is not None:
            # Chroma types `$in` values as a list of any scalar, and list is invariant
            candidates: list[str | int | float | bool] = list(descendant_ids(tree, selected, levels))
            if not candidates:
                rows = []
                break
            step_filters.append({"entity_id": {"$in": candidates}})
        rows = searcher.search(
            text,
            n_results=width,
            levels=list(levels) or None,
            extra_filters=step_filters,
            query_embedding=query_embedding,
        )
        selected = [row["entity_id"] for row in rows]
    return rows, (time.perf_counter() - started) * 1000


def run_layouts(
    searcher: Searcher, tree: EntityTree, text: str, query_embedding: Embeddings, extra_filters: list[Where]
) -> SearchTrace:
    """Run every layout's searches for one query.

    Args:
        searcher: Index to search.
        tree: Entity tree.
        text: Query text.
        query_embedding: The query, embedded once.
        extra_filters: Where clauses for the docstring source under test.

    Returns:
        Rankings for every layout but propagation, whose weights are tuned later from the similarities kept here.
    """
    container_count = sum(level in CONTAINER_LEVELS for level in tree.level_by_id.values())
    flat_rows, flat_ms = descend(searcher, tree, text, query_embedding, extra_filters, FLAT_STEPS)
    top_down_rows, top_down_ms = descend(searcher, tree, text, query_embedding, extra_filters, TOP_DOWN_STEPS)
    scoped_rows, scoped_ms = descend(searcher, tree, text, query_embedding, extra_filters, SCOPED_STEPS)
    function_rows, function_ms = descend(
        searcher, tree, text, query_embedding, extra_filters, ((TARGET_LEVELS, POOL_SIZE),)
    )
    container_rows, container_ms = descend(
        searcher, tree, text, query_embedding, extra_filters, ((CONTAINER_LEVELS, container_count),)
    )
    flat = ranked_keys([row["entity_id"] for row in flat_rows], tree)
    # Collections use cosine space, so similarity is one minus distance
    return SearchTrace(
        rankings={
            "flat": flat,
            "top_down": ranked_keys([row["entity_id"] for row in top_down_rows], tree),
            "scoped": fuse_rankings([flat, ranked_keys([row["entity_id"] for row in scoped_rows], tree)]),
        },
        milliseconds={
            "flat": flat_ms,
            "top_down": top_down_ms,
            "scoped": flat_ms + scoped_ms,
            "flat_functions": function_ms,
            "propagated": function_ms + container_ms,
        },
        function_similarities=[(row["entity_id"], 1.0 - row["distance"]) for row in function_rows],
        container_similarities={row["entity_id"]: 1.0 - row["distance"] for row in container_rows},
    )


def tune_weights(traces: list[SearchTrace], queries: list[Query], tree: EntityTree) -> dict[str, float]:
    """Grid-search propagation weights for MRR on the tuning queries.

    Args:
        traces: Traces aligned with queries.
        queries: Tuning queries.
        tree: Entity tree.

    Returns:
        Weight per container level; all zeros (no propagation) unless some weighting strictly beats it.
    """
    best_weights = dict.fromkeys(CONTAINER_LEVELS, 0.0)
    best_mrr = -1.0
    for combination in itertools.product(PROPAGATION_GRID, repeat=len(CONTAINER_LEVELS)):
        weights = dict(zip(CONTAINER_LEVELS, combination, strict=True))
        rankings = [
            ranked_keys(
                [
                    entity_id
                    for entity_id, _ in propagated_ranking(
                        trace.function_similarities, trace.container_similarities, tree, weights
                    )
                ],
                tree,
            )
            for trace in traces
        ]
        mrr = float(score_layout(rankings, queries)["mrr"])
        if mrr > best_mrr:
            best_weights, best_mrr = weights, mrr
    return best_weights


def split_queries(queries: list[Query], seed: int) -> tuple[list[Query], list[Query]]:
    """Split queries into a tuning half and an evaluation half.

    Args:
        queries: One task's queries.
        seed: Random seed.

    Returns:
        Tuning and evaluation queries; the evaluation half gets the odd one out.
    """
    shuffled = random.Random(seed).sample(queries, len(queries))  # noqa: S311 sampling, not security
    half = len(shuffled) // 2
    return shuffled[:half], shuffled[half:]


def layout_report(
    traces_by_task: dict[str, list[SearchTrace]],
    queries_by_task: dict[str, list[Query]],
    tree: EntityTree,
    weights: dict[str, float],
) -> dict[str, dict]:
    """Score every layout on the evaluation queries.

    Args:
        traces_by_task: Evaluation traces per task.
        queries_by_task: Evaluation queries per task, aligned with the traces.
        tree: Entity tree.
        weights: Tuned propagation weights.

    Returns:
        Layout mapped to its median query ms and per-task metrics.
    """
    report: dict[str, dict] = {}
    all_traces = [trace for traces in traces_by_task.values() for trace in traces]
    layout_weights = {"propagated": weights, "flat_functions": dict.fromkeys(CONTAINER_LEVELS, 0.0)}
    for layout in LAYOUTS:
        tasks = {
            task: score_layout(
                [
                    ranked_keys(
                        [
                            entity_id
                            for entity_id, _ in propagated_ranking(
                                trace.function_similarities, trace.container_similarities, tree, layout_weights[layout]
                            )
                        ],
                        tree,
                    )
                    if layout in PROPAGATION_LAYOUTS
                    else trace.rankings[layout]
                    for trace in traces
                ],
                queries_by_task[task],
            )
            for task, traces in traces_by_task.items()
        }
        durations = [trace.milliseconds[layout] for trace in all_traces]
        report[layout] = {"query_ms": round(statistics.median(durations), 2) if durations else 0.0, "tasks": tasks}
    return report


def main() -> None:
    """Mine ground truth, run every layout against the live index, and write the JSON report."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("repo", type=Path, help="Indexed repository to mine ground truth from")
    parser.add_argument("--index-dir", type=Path, help="Index directory (default: REPO/.harness/code-index)")
    parser.add_argument("--source", type=Path, help="Package folder relative to repo (default: guessed)")
    parser.add_argument("--tests", type=Path, default=Path("tests"), help="Tests folder relative to repo")
    parser.add_argument("--max-commits", type=int, default=400, help="Newest commits mined for subject queries")
    parser.add_argument("--max-queries", type=int, default=300, help="Per-task query cap, sampled with --seed")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--output", type=Path, help="Write the report here instead of stdout")
    args = parser.parse_args()

    repo = args.repo.resolve()
    index_dir = (args.index_dir or repo / ".harness" / "code-index").resolve()
    source_folder = (repo / args.source).resolve() if args.source else default_source_folder(repo)
    tests_folder = (repo / args.tests).resolve()

    print(f"Extracting corpus from {source_folder}", file=sys.stderr)
    corpus = load_corpus(repo, source_folder)
    all_tasks = {
        "commit": build_commit_queries(repo, source_folder, {record.key for record in corpus}, args.max_commits),
        "test": build_test_queries(repo, tests_folder, corpus) if tests_folder.is_dir() else [],
    }
    splits = {
        task: split_queries(sample_queries(queries, args.max_queries, args.seed), args.seed)
        for task, queries in all_tasks.items()
    }
    tree = load_entity_tree(index_dir / "code_graph.db", repo)
    index_keys = set(tree.key_by_id.values())
    relevant_keys = [
        key for tune, evaluation in splits.values() for query in [*tune, *evaluation] for key in query.relevant
    ]

    searcher = CodeGraphQuery(index_dir)
    try:
        searcher.get_collections()
        if searcher.embedder is None:
            raise RuntimeError("get_collections did not set the embedder")
        embeddings: dict[str, Embeddings] = {}
        embed_durations: list[float] = []
        for tune, evaluation in splits.values():
            for query in [*tune, *evaluation]:
                if query.text not in embeddings:
                    started = time.perf_counter()
                    embeddings[query.text] = searcher.embedder.embed_query([query.text])
                    embed_durations.append((time.perf_counter() - started) * 1000)

        sources: dict[str, dict] = {}
        for source_name, extra_filters in DOCSTRING_SOURCES.items():
            traces: dict[str, tuple[list[SearchTrace], list[SearchTrace]]] = {}
            for task, (tune, evaluation) in splits.items():
                print(f"{source_name}: {task}, {len(tune) + len(evaluation)} queries", file=sys.stderr)
                task_traces: list[SearchTrace] = []
                for position, query in enumerate([*tune, *evaluation], start=1):
                    task_traces.append(run_layouts(searcher, tree, query.text, embeddings[query.text], extra_filters))
                    if position % PROGRESS_EVERY == 0:
                        print(f"  {position}", file=sys.stderr)
                traces[task] = (task_traces[: len(tune)], task_traces[len(tune) :])
            weights = tune_weights(
                [trace for tune_traces, _ in traces.values() for trace in tune_traces],
                [query for tune, _ in splits.values() for query in tune],
                tree,
            )
            sources[source_name] = {
                "propagation_weights": weights,
                "layouts": layout_report(
                    {task: evaluation_traces for task, (_, evaluation_traces) in traces.items()},
                    {task: evaluation for task, (_, evaluation) in splits.items()},
                    tree,
                    weights,
                ),
            }
        index_commit = searcher.stats().get("commit")
    finally:
        searcher.close()

    head_sha, _ = get_git_info(repo)
    result = {
        "repo": str(repo),
        "head": head_sha,
        "index_commit": index_commit,
        "source": str(source_folder),
        "tests": str(tests_folder),
        "settings": {
            "top_k": TOP_K_RESULTS,
            "pool_size": POOL_SIZE,
            "beam_width": BEAM_WIDTH,
            "scope_count": SCOPE_COUNT,
            "propagation_grid": PROPAGATION_GRID,
        },
        "queries_before_sampling": {task: len(queries) for task, queries in all_tasks.items()},
        "queries": {
            task: {"tune": len(tune), "evaluation": len(evaluation)} for task, (tune, evaluation) in splits.items()
        },
        # Below 1.0 means corpus and index disagree on keys, and every metric undercounts
        "relevant_keys_in_index": round(sum(key in index_keys for key in relevant_keys) / len(relevant_keys), 4)
        if relevant_keys
        else 0.0,
        "embed_ms": round(statistics.median(embed_durations), 2) if embed_durations else 0.0,
        "docstring_sources": sources,
    }
    report_text = json.dumps(result, indent=2)
    if args.output:
        args.output.write_text(report_text + "\n")
    else:
        print(report_text)


if __name__ == "__main__":
    main()
