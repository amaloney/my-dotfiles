"""Tests for eval_procedures: the entity tree, the search layouts, score propagation, and metrics."""

import shutil
import sys
from pathlib import Path

import numpy as np
import pytest
from chromadb.api.types import Embeddings, Where

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from build_index_temporal import CodeEntity, init_database, store_entities  # noqa: E402
from eval_embeddings import Query  # noqa: E402
from eval_procedures import (  # noqa: E402
    LAYOUTS,
    TARGET_LEVELS,
    EntityTree,
    SearchTrace,
    descend,
    descendant_ids,
    layout_report,
    load_entity_tree,
    propagated_ranking,
    ranked_keys,
    run_layouts,
    score_layout,
    split_queries,
    tune_weights,
)

QUERY_VECTOR: Embeddings = [np.array([1.0], dtype=np.float32)]
# id -> (level, parent id, key)
TREE_ROWS = {
    "pkg": ("package", None, "pkg/__init__.py::pkg"),
    "fruit": ("module", "pkg", "pkg/fruit.py::pkg.fruit"),
    "basket": ("class", "fruit", "pkg/fruit.py::pkg.fruit.Basket"),
    "count": ("method", "basket", "pkg/fruit.py::pkg.fruit.Basket.count"),
    "peel": ("function", "fruit", "pkg/fruit.py::pkg.fruit.peel"),
    "veg": ("module", "pkg", "pkg/veg.py::pkg.veg"),
    "chop": ("function", "veg", "pkg/veg.py::pkg.veg.chop"),
}


@pytest.fixture
def tree() -> EntityTree:
    """Package pkg holding module fruit (class Basket with method count, function peel) and module veg (chop).

    Returns:
        A fresh tree per test, so a test may add entities.
    """
    return EntityTree(
        key_by_id={entity_id: key for entity_id, (_, _, key) in TREE_ROWS.items()},
        parent_by_id={entity_id: parent for entity_id, (_, parent, _) in TREE_ROWS.items()},
        level_by_id={entity_id: level for entity_id, (level, _, _) in TREE_ROWS.items()},
    )


class FakeSearcher:
    """Stands in for CodeGraphQuery.search, applying level and entity_id filters to canned distances."""

    def __init__(self, distances: dict[str, float], tree: EntityTree) -> None:
        """Hold canned distances.

        Args:
            distances: Entity id mapped to its distance from the query; absent ids have no entry in the index.
            tree: Supplies each id's level.
        """
        self.distances = distances
        self.tree = tree
        self.calls: list[dict] = []

    def search(
        self,
        query: str,
        n_results: int = 5,
        entity_type: str | None = None,
        collection_name: str | None = None,
        levels: list[str] | None = None,
        extra_filters: list[dict] | None = None,
        query_embedding: object = None,
    ) -> list[dict]:
        """Answer like CodeGraphQuery.search and record the call.

        Args:
            query: Ignored; distances are canned.
            n_results: Maximum rows.
            entity_type: Ignored.
            collection_name: Ignored.
            levels: Keep only ids at these levels; all when None.
            extra_filters: An `entity_id` `$in` filter restricts the ids; others are only recorded.
            query_embedding: Recorded.

        Returns:
            Rows with entity_id and distance, nearest first.
        """
        self.calls.append({"levels": levels, "extra_filters": extra_filters, "query_embedding": query_embedding})
        allowed: set[str] | None = None
        for extra_filter in extra_filters or []:
            if "entity_id" in extra_filter:
                allowed = set(extra_filter["entity_id"]["$in"])
        rows = [
            {"entity_id": entity_id, "distance": distance}
            for entity_id, distance in sorted(self.distances.items(), key=lambda item: item[1])
            if (levels is None or self.tree.level_by_id[entity_id] in levels)
            and (allowed is None or entity_id in allowed)
        ]
        return rows[:n_results]


def test_load_entity_tree_keys_match_the_eval_corpus(tmp_path: Path) -> None:
    """Index paths are absolute; keys must be repo-relative like load_corpus's, or no answer ever matches."""
    index_dir = tmp_path / ".harness" / "code-index"
    index_dir.mkdir(parents=True)
    shutil.copy(SCRIPTS / "schema.sql", index_dir / "schema.sql")
    conn = init_database(index_dir / "code_graph.db")
    common = {"line_end": None, "signature": None, "docstring": None, "decorators": [], "valid_from": "t"}
    module = CodeEntity(
        name="fruit",
        entity_type="module",
        qualified_name="pkg.fruit",
        file_path=str(tmp_path / "pkg" / "fruit.py"),
        line_start=1,
        parent_id=None,
        **common,
    )
    peel = CodeEntity(
        name="peel",
        entity_type="function",
        qualified_name="pkg.fruit.peel",
        file_path=str(tmp_path / "pkg" / "fruit.py"),
        line_start=3,
        parent_id=module.get_id(),
        **common,
    )
    store_entities(conn, [module, peel])
    conn.close()

    loaded = load_entity_tree(index_dir / "code_graph.db", tmp_path)

    assert loaded.key_by_id[peel.get_id()] == "pkg/fruit.py::pkg.fruit.peel"
    assert loaded.parent_by_id[peel.get_id()] == module.get_id()
    assert loaded.level_by_id[module.get_id()] == "module"


def test_ranked_keys_list_a_key_once_and_keep_unknown_ids(tree: EntityTree) -> None:
    """Two entities sharing a key (a property setter) rank once; ids outside the tree still hold their slot."""
    tree.key_by_id["peel-setter"] = tree.key_by_id["peel"]

    keys = ranked_keys(["peel", "doc-section", "peel-setter"], tree)

    assert keys == ["pkg/fruit.py::pkg.fruit.peel", "doc-section"]


def test_descendants_reach_methods_through_their_class(tree: EntityTree) -> None:
    """A module scope covers its classes' methods, not only its top-level functions."""
    assert descendant_ids(tree, ["fruit"], TARGET_LEVELS) == ["count", "peel"]


def test_descend_is_strict_about_the_chosen_container(tree: EntityTree) -> None:
    """The nearest function is lost when its module was not chosen: the cost a top-down search pays."""
    searcher = FakeSearcher({"fruit": 0.1, "veg": 0.9, "chop": 0.05, "peel": 0.3, "count": 0.4}, tree)

    rows, milliseconds = descend(searcher, tree, "query", QUERY_VECTOR, [], ((("module",), 1), (TARGET_LEVELS, 10)))

    assert [row["entity_id"] for row in rows] == ["peel", "count"]
    assert milliseconds >= 0


def test_descend_stops_when_a_level_selects_nothing(tree: EntityTree) -> None:
    """An undescribed package level has no entries, so a strict descent finds nothing below it."""
    searcher = FakeSearcher({"fruit": 0.1, "peel": 0.3}, tree)

    rows, _ = descend(searcher, tree, "query", QUERY_VECTOR, [], ((("package",), 5), (TARGET_LEVELS, 10)))

    assert rows == []


def test_descend_applies_caller_filters_and_embedding_at_every_step(tree: EntityTree) -> None:
    """The author-only variant must hold at every level, and the query is embedded once by the caller."""
    searcher = FakeSearcher({"fruit": 0.1, "peel": 0.3}, tree)
    author_only: Where = {"facet": {"$ne": "docstring:generated"}}

    descend(searcher, tree, "query", QUERY_VECTOR, [author_only], ((("module",), 1), (TARGET_LEVELS, 10)))

    assert all(author_only in call["extra_filters"] for call in searcher.calls)
    assert all(call["query_embedding"] is QUERY_VECTOR for call in searcher.calls)


def test_propagation_lifts_a_function_in_a_matching_module(tree: EntityTree) -> None:
    """With module weight, the function inside the better module wins; at zero weight, raw similarity rules."""
    functions = [("chop", 0.9), ("peel", 0.8)]
    containers = {"fruit": 0.9, "veg": 0.1}

    lifted = propagated_ranking(functions, containers, tree, {"package": 0.0, "module": 1.0, "class": 0.0})
    unweighted = propagated_ranking(functions, containers, tree, {"package": 0.0, "module": 0.0, "class": 0.0})

    assert lifted[0] == ("peel", pytest.approx(1.7))
    assert unweighted[0] == ("chop", pytest.approx(0.9))


def test_tune_weights_maximises_mrr_and_prefers_no_propagation_on_ties(tree: EntityTree) -> None:
    """Weights come from the tuning queries; when propagation does not help, the flat ranking is kept."""
    trace = SearchTrace(
        rankings={},
        milliseconds={},
        function_similarities=[("chop", 0.9), ("peel", 0.8)],
        container_similarities={"fruit": 0.9, "veg": 0.1},
    )
    wants_peel = [Query(text="q", relevant=frozenset({"pkg/fruit.py::pkg.fruit.peel"}))]
    wants_chop = [Query(text="q", relevant=frozenset({"pkg/veg.py::pkg.veg.chop"}))]

    assert tune_weights([trace], wants_peel, tree)["module"] > 0
    assert tune_weights([trace], wants_chop, tree) == {"package": 0.0, "module": 0.0, "class": 0.0}


def test_score_layout_reports_recall_at_ten_and_mrr() -> None:
    """A key outside a ranking is a miss; a hit at rank 2 gives RR 0.5."""
    queries = [
        Query(text="first", relevant=frozenset({"b"})),
        Query(text="second", relevant=frozenset({"z"})),
    ]

    metrics = score_layout([["a", "b"], ["a"]], queries)

    assert metrics == {"recall_at_10": 0.5, "mrr": 0.25, "queries": 2}


def test_split_queries_is_disjoint_and_reproducible() -> None:
    """Weights are tuned on one half and reported on the other, the same halves on every run."""
    queries = [Query(text=str(index), relevant=frozenset({str(index)})) for index in range(10)]

    tune, evaluation = split_queries(queries, seed=3)

    assert (tune, evaluation) == split_queries(queries, seed=3)
    assert sorted(query.text for query in [*tune, *evaluation]) == sorted(query.text for query in queries)
    assert len(tune) == len(evaluation) == 5


def test_run_layouts_reports_every_layout_with_its_time(tree: EntityTree) -> None:
    """Every layout yields a ranking (propagation later, from the similarities) and a query time."""
    distances = {"pkg": 0.2, "fruit": 0.1, "veg": 0.6, "basket": 0.3, "count": 0.4, "peel": 0.25, "chop": 0.05}
    searcher = FakeSearcher(distances, tree)

    trace = run_layouts(searcher, tree, "query", QUERY_VECTOR, [])

    assert set(trace.milliseconds) == set(LAYOUTS)
    assert set(trace.rankings) == set(LAYOUTS) - {"propagated", "flat_functions"}
    assert trace.milliseconds["flat_functions"] <= trace.milliseconds["propagated"]
    assert trace.rankings["flat"][0] == "pkg/veg.py::pkg.veg.chop"
    assert dict(trace.function_similarities)["chop"] == pytest.approx(0.95)
    assert trace.container_similarities["fruit"] == pytest.approx(0.9)


def test_flat_functions_is_propagation_without_weights(tree: EntityTree) -> None:
    """The baseline separates the function-only filter from the hierarchy: same pool, no ancestor bonus."""
    trace = SearchTrace(
        rankings={},
        milliseconds=dict.fromkeys(LAYOUTS, 1.0),
        function_similarities=[("chop", 0.9), ("peel", 0.8)],
        container_similarities={"fruit": 0.9, "veg": 0.1},
    )
    wants_peel = [Query(text="q", relevant=frozenset({"pkg/fruit.py::pkg.fruit.peel"}))]
    trace.rankings = {layout: [] for layout in LAYOUTS if layout not in {"propagated", "flat_functions"}}

    report = layout_report(
        {"commit": [trace]}, {"commit": wants_peel}, tree, {"package": 0.0, "module": 1.0, "class": 0.0}
    )

    assert report["propagated"]["tasks"]["commit"]["mrr"] == 1.0
    assert report["flat_functions"]["tasks"]["commit"]["mrr"] == 0.5
