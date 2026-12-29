"""Tests for querying the bi-temporal index: search merging, level filters, ancestors, and model checks."""

import contextlib
import shutil
import sqlite3
import sys
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from chromadb.api.types import Embeddings

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import query_temporal  # noqa: E402
from build_index_temporal import CodeEntity, init_database, store_entities, store_entity_terms  # noqa: E402
from chroma_server import (  # noqa: E402
    STAGING_SUFFIX,
    EmbeddingSettings,
    ModelMismatchError,
    ServiceUnavailableError,
    collection_metadata,
)
from query_temporal import (  # noqa: E402
    RRF_K,
    CodeGraphQuery,
    RankedSearch,
    fuse_rankings,
    lexical_ranking,
    load_entity_tree,
    module_ranking,
)

SETTINGS = EmbeddingSettings("org/model", "0123abcd", "query: ", "passage: ", 0, 0, 8192)


class FakeCollection:
    """Stands in for a Chroma collection so merging is testable without a server."""

    def __init__(self, hits: list[tuple[str, float]]) -> None:
        """Hold canned hits.

        Args:
            hits: `(name, distance)` pairs, nearest first.
        """
        self.hits = hits
        self.where_seen: object = None
        self.embeddings_seen: object = None
        self.n_results_seen = 0

    def query(self, query_embeddings: list[list[float]], n_results: int, where: object, include: list[str]) -> dict:
        """Answer like Chroma does for a single query vector.

        Args:
            query_embeddings: Recorded so tests can check the query went through the query embedder.
            n_results: Maximum hits.
            where: Recorded so tests can check the filter.
            include: Ignored; every field is returned.

        Returns:
            Chroma-shaped payload with one row per hit.
        """
        self.where_seen = where
        self.embeddings_seen = query_embeddings
        self.n_results_seen = n_results
        hits = self.hits[:n_results]
        return {
            "ids": [[f"{name}#{index}" for index, (name, _) in enumerate(hits)]],
            "documents": [[name for name, _ in hits]],
            # A repeated name is the same entity matched through another facet
            "metadatas": [
                [
                    {
                        "name": name,
                        "type": "function",
                        "level": "function",
                        "parent_id": f"{name}-module",
                        "qualified_name": name,
                        "entity_id": name,
                    }
                    for name, _ in hits
                ]
            ],
            "distances": [[distance for _, distance in hits]],
        }


class FakeEmbedder:
    """Query embedder that encodes a text as its length, so tests can see which text was embedded."""

    # No reranker port, so search falls back to the propagated order unless a test replaces rerank
    settings = SETTINGS

    def embed_query(self, input: list[str]) -> list[list[float]]:  # noqa: A002 - Chroma's EmbeddingFunction name
        """Embed queries.

        Args:
            input: Query texts.

        Returns:
            One single-element vector per text.
        """
        return [[float(len(text))] for text in input]


def query_with(collections: dict[str, FakeCollection], tmp_path: Path) -> CodeGraphQuery:
    """Build a query object whose collections are already loaded, so no server starts.

    Args:
        collections: Fake collections by name.
        tmp_path: Index directory.

    Returns:
        Query object wired to the fakes.
    """
    query = CodeGraphQuery(tmp_path)
    query.collections = collections  # pyrefly: ignore[bad-assignment]
    query.embedder = FakeEmbedder()  # pyrefly: ignore[bad-assignment]
    return query


def test_search_merges_every_collection_by_distance(tmp_path: Path) -> None:
    """Hits from different collections interleave by distance and are capped at N."""
    query = query_with(
        {
            "harnesses": FakeCollection([("a", 0.1), ("b", 0.5)]),
            "nvim": FakeCollection([("c", 0.3), ("d", 0.9)]),
        },
        tmp_path,
    )

    results = query.search("anything", n_results=3)

    assert [(result["collection"], result["name"]) for result in results] == [
        ("harnesses", "a"),
        ("nvim", "c"),
        ("harnesses", "b"),
    ]


def test_search_lists_each_entity_once_at_its_best_distance(tmp_path: Path) -> None:
    """Docstring and body hits of one function collapse; over-fetching still fills N distinct entities."""
    harnesses = FakeCollection([("a", 0.1), ("a", 0.2), ("b", 0.3), ("b", 0.4), ("c", 0.5)])
    query = query_with({"harnesses": harnesses}, tmp_path)

    results = query.search("anything", n_results=2)

    assert [(result["name"], result["distance"]) for result in results] == [("a", 0.1), ("b", 0.3)]
    assert harnesses.n_results_seen == 4


def test_search_restricted_to_one_collection(tmp_path: Path) -> None:
    """A named collection hides closer hits elsewhere and still applies the type filter."""
    harnesses = FakeCollection([("a", 0.1)])
    query = query_with({"harnesses": harnesses, "nvim": FakeCollection([("c", 0.0)])}, tmp_path)

    results = query.search("anything", entity_type="section", collection_name="harnesses")

    assert [result["name"] for result in results] == ["a"]
    assert harnesses.where_seen == {"type": "section"}


def test_unknown_collection_lists_available_ones(tmp_path: Path) -> None:
    """A typo in the collection name tells the user what exists."""
    query = query_with({"harnesses": FakeCollection([]), "nvim": FakeCollection([])}, tmp_path)

    with pytest.raises(ValueError, match="harnesses, nvim"):
        query.search("anything", collection_name="missing")


def test_search_sends_the_query_embedding(tmp_path: Path) -> None:
    """Queries go through the query-role embedder, not Chroma's document embedding."""
    harnesses = FakeCollection([("a", 0.1)])
    query = query_with({"harnesses": harnesses}, tmp_path)

    query.search("four")

    assert harnesses.embeddings_seen == [[4.0]]


class ServerDouble:
    """Chroma client double holding collections with metadata."""

    def __init__(self, metadata_by_name: dict[str, dict]) -> None:
        """Hold the collections a database contains.

        Args:
            metadata_by_name: Collection name mapped to its metadata.
        """
        self.metadata_by_name = metadata_by_name

    def list_collections(self) -> list[SimpleNamespace]:
        """List collections as objects with a name.

        Returns:
            One object per collection.
        """
        return [SimpleNamespace(name=name) for name in self.metadata_by_name]

    def get_collection(self, name: str) -> SimpleNamespace:
        """Open a collection.

        Args:
            name: Collection name.

        Returns:
            Object with the collection's name and metadata.
        """
        return SimpleNamespace(name=name, metadata=self.metadata_by_name[name])


def load_collections_from(
    metadata_by_name: dict[str, dict], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> dict[str, SimpleNamespace]:
    """Load collections through get_collections with the services replaced by doubles.

    Args:
        metadata_by_name: What the database holds.
        tmp_path: Index directory.
        monkeypatch: Replaces the service clients in query_temporal.

    Returns:
        The collections get_collections exposes.
    """

    @contextlib.contextmanager
    def fake_chroma_client(database: str, settings: object) -> Iterator[ServerDouble]:
        """Serve the double.

        Args:
            database: Ignored.
            settings: Ignored.

        Yields:
            The client double.
        """
        yield ServerDouble(metadata_by_name)

    monkeypatch.setattr(query_temporal, "chroma_client", fake_chroma_client)
    monkeypatch.setattr(query_temporal, "embedding_function", lambda: SimpleNamespace(settings=SETTINGS))
    monkeypatch.setattr(query_temporal, "repo_database", lambda project_root: "repo-0123abcd")
    return CodeGraphQuery(tmp_path).get_collections()  # pyrefly: ignore[bad-return]


def test_staging_collections_of_a_running_build_are_hidden(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A half-built collection must never answer a query."""
    metadata = collection_metadata(SETTINGS)

    collections = load_collections_from({"code": metadata, f"code{STAGING_SUFFIX}": metadata}, tmp_path, monkeypatch)

    assert list(collections) == ["code"]


def test_index_from_another_model_must_be_rebuilt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Distances against vectors from another model are meaningless, so the query refuses."""
    stale = collection_metadata(SETTINGS) | {"embed_model_id": "all-MiniLM-L6-v2"}

    with pytest.raises(ModelMismatchError, match="rebuild"):
        load_collections_from({"code": stale}, tmp_path, monkeypatch)


def test_search_filters_by_one_or_more_levels(tmp_path: Path) -> None:
    """Several levels widen the filter; none leaves the search unfiltered as before."""
    harnesses = FakeCollection([("a", 0.1)])
    query = query_with({"harnesses": harnesses}, tmp_path)

    query.search("anything", levels=["module", "package"])
    assert harnesses.where_seen == {"level": {"$in": ["module", "package"]}}

    query.search("anything")
    assert harnesses.where_seen is None


def test_level_filter_adds_to_the_type_filter(tmp_path: Path) -> None:
    """Both filters must hold, so neither silently replaces the other."""
    harnesses = FakeCollection([("a", 0.1)])
    query = query_with({"harnesses": harnesses}, tmp_path)

    query.search("anything", entity_type="method", levels=["method"])

    assert harnesses.where_seen == {"$and": [{"type": "method"}, {"level": {"$in": ["method"]}}]}


def test_search_with_a_precomputed_embedding_skips_the_embedder(tmp_path: Path) -> None:
    """Several searches for one query embed it once, so their timings measure the index alone."""
    harnesses = FakeCollection([("a", 0.1)])
    query = query_with({"harnesses": harnesses}, tmp_path)

    precomputed: Embeddings = [np.array([9.0], dtype=np.float32)]

    query.search("four", query_embedding=precomputed)

    assert harnesses.embeddings_seen is precomputed


def test_extra_filters_add_to_the_level_filter(tmp_path: Path) -> None:
    """A caller's filter narrows the search without replacing the level filter."""
    harnesses = FakeCollection([("a", 0.1)])
    query = query_with({"harnesses": harnesses}, tmp_path)

    query.search("anything", levels=["method"], extra_filters=[{"facet": {"$ne": "docstring:generated"}}])

    assert harnesses.where_seen == {"$and": [{"level": {"$in": ["method"]}}, {"facet": {"$ne": "docstring:generated"}}]}


def test_search_results_carry_level_and_parent(tmp_path: Path) -> None:
    """A hit names its level and its parent so the caller can climb to the enclosing module or package."""
    query = query_with({"harnesses": FakeCollection([("a", 0.1)])}, tmp_path)

    (result,) = query.search("anything")

    assert (result["level"], result["parent_id"]) == ("function", "a-module")


def stored_chain(index_dir: Path) -> None:
    """Store package -> module -> class -> method, with the module described only by a generated docstring.

    Args:
        index_dir: Directory standing in for `.harness/code-index`.
    """
    shutil.copy(SCRIPTS / "schema.sql", index_dir / "schema.sql")
    conn = init_database(index_dir / "code_graph.db")
    common = {"file_path": "pkg/fruit.py", "line_end": None, "signature": None, "decorators": [], "valid_from": "t"}
    package = CodeEntity(
        name="pkg",
        entity_type="package",
        qualified_name="pkg",
        line_start=1,
        docstring="Fruit tools.",
        parent_id=None,
        **common,
    )
    module = CodeEntity(
        name="fruit",
        entity_type="module",
        qualified_name="pkg.fruit",
        line_start=1,
        docstring=None,
        parent_id=package.get_id(),
        generated_docstring="Count fruit.",
        **common,
    )
    basket = CodeEntity(
        name="Basket",
        entity_type="class",
        qualified_name="pkg.fruit.Basket",
        line_start=3,
        docstring="Hold fruit.",
        parent_id=module.get_id(),
        **common,
    )
    count = CodeEntity(
        name="count",
        entity_type="method",
        qualified_name="pkg.fruit.Basket.count",
        line_start=4,
        docstring=None,
        parent_id=basket.get_id(),
        **common,
    )
    store_entities(conn, [package, module, basket, count])
    conn.close()


def test_ancestors_climb_from_method_to_package_with_docstrings(tmp_path: Path) -> None:
    """Each level up comes with its description, author or generated, so context is one query away."""
    stored_chain(tmp_path)
    query = CodeGraphQuery(tmp_path)

    chain = query.ancestors("count")

    assert [(row["level"], row["qualified_name"], row["docstring"], row["generated"]) for row in chain] == [
        ("method", "pkg.fruit.Basket.count", None, 0),
        ("class", "pkg.fruit.Basket", "Hold fruit.", 0),
        ("module", "pkg.fruit", "Count fruit.", 1),
        ("package", "pkg", "Fruit tools.", 0),
    ]
    query.close()


def test_ancestors_of_an_unknown_name_are_empty(tmp_path: Path) -> None:
    """A typo yields nothing rather than an error."""
    stored_chain(tmp_path)
    query = CodeGraphQuery(tmp_path)

    assert query.ancestors("missing") == []
    query.close()


class LevelCollection:
    """Chroma collection double that honours the level and type filters, so pool and container searches differ."""

    def __init__(self, hits: list[tuple[CodeEntity, float]], beyond_pool: frozenset[str] = frozenset()) -> None:
        """Hold canned hits.

        Args:
            hits: `(entity, distance)` pairs, nearest first.
            beyond_pool: Names returned only when asked for by entity_id, like a hit ranked past the dense pool.
        """
        self.hits = hits
        self.beyond_pool = beyond_pool
        self.embeddings_seen: list[object] = []

    def query(self, query_embeddings: list[list[float]], n_results: int, where: dict, include: list[str]) -> dict:
        """Answer like Chroma for entities passing the where clause.

        Args:
            query_embeddings: Recorded so tests can count embeddings.
            n_results: Maximum hits.
            where: Level, type, and entity_id clauses, alone or under `$and`.
            include: Ignored; every field is returned.

        Returns:
            Chroma-shaped payload with one row per hit.
        """
        self.embeddings_seen.append(query_embeddings)
        clauses = where.get("$and", [where]) if where else []
        allowed_levels = next((clause["level"]["$in"] for clause in clauses if "level" in clause), None)
        allowed_type = next((clause["type"] for clause in clauses if "type" in clause), None)
        allowed_ids = next((clause["entity_id"]["$in"] for clause in clauses if "entity_id" in clause), None)
        hits = [
            (entity, distance)
            for entity, distance in self.hits
            if (allowed_levels is None or entity.entity_type in allowed_levels)
            and (allowed_type is None or entity.entity_type == allowed_type)
            and (entity.get_id() in allowed_ids if allowed_ids is not None else entity.name not in self.beyond_pool)
        ][:n_results]
        return {
            "ids": [[entity.get_id() for entity, _ in hits]],
            "documents": [[entity.name for entity, _ in hits]],
            "metadatas": [
                [
                    {
                        "entity_id": entity.get_id(),
                        "name": entity.name,
                        "type": entity.entity_type,
                        "level": entity.entity_type,
                        "parent_id": entity.parent_id or "",
                        "qualified_name": entity.qualified_name,
                        "file": entity.file_path,
                    }
                    for entity, _ in hits
                ]
            ],
            "distances": [[distance for _, distance in hits]],
        }

    def get(self, where: dict, include: list[str]) -> dict:
        """Return every facet entry of the requested entities, laid out as the builder stores them.

        Args:
            where: An `entity_id` `$in` clause.
            include: Ignored; metadatas and documents are returned.

        Returns:
            Chroma-shaped flat payload, one row per facet.
        """
        wanted = where["entity_id"]["$in"]
        entries = [
            (entity, facet, document)
            for entity, _ in self.hits
            if entity.get_id() in wanted
            for facet, document in entity.search_documents().items()
        ]
        return {
            "metadatas": [{"entity_id": entity.get_id(), "facet": facet} for entity, facet, _ in entries],
            "documents": [document for _, _, document in entries],
        }


def two_module_package(index_dir: Path) -> dict[str, CodeEntity]:
    """Store package pkg with module fruit (function peel) and module veg (function chop).

    Args:
        index_dir: Directory standing in for `.harness/code-index`.

    Returns:
        The stored entities by name.
    """
    shutil.copy(SCRIPTS / "schema.sql", index_dir / "schema.sql")
    conn = init_database(index_dir / "code_graph.db")
    common = {"line_end": None, "signature": None, "decorators": [], "valid_from": "t", "docstring": None}
    package = CodeEntity(
        name="pkg",
        entity_type="package",
        qualified_name="pkg",
        file_path="pkg/__init__.py",
        line_start=1,
        parent_id=None,
        **common,
    )
    fruit = replace(
        CodeEntity(
            name="fruit",
            entity_type="module",
            qualified_name="pkg.fruit",
            file_path="pkg/fruit.py",
            line_start=1,
            parent_id=package.get_id(),
            **common,
        ),
        docstring="Fruit handling.\n\nPeeling and coring.",
    )
    veg = CodeEntity(
        name="veg",
        entity_type="module",
        qualified_name="pkg.veg",
        file_path="pkg/veg.py",
        line_start=1,
        parent_id=package.get_id(),
        **common,
    )
    peel = replace(
        CodeEntity(
            name="peel",
            entity_type="function",
            qualified_name="pkg.fruit.peel",
            file_path="pkg/fruit.py",
            line_start=3,
            parent_id=fruit.get_id(),
            source_code="def peel(): ...",
            **common,
        ),
        docstring="Remove the skin.",
    )
    chop = CodeEntity(
        name="chop",
        entity_type="function",
        qualified_name="pkg.veg.chop",
        file_path="pkg/veg.py",
        line_start=3,
        parent_id=veg.get_id(),
        source_code="def chop(): ...",
        **common,
    )
    entities = {entity.name: entity for entity in (package, fruit, veg, peel, chop)}
    store_entities(conn, list(entities.values()))
    store_entity_terms(conn, [peel, chop])
    conn.close()
    return entities


def propagation_fixture(
    tmp_path: Path, beyond_pool: frozenset[str] = frozenset()
) -> tuple[CodeGraphQuery, LevelCollection]:
    """Wire a query to a two-module package where chop is nearest alone but peel sits in the matching module.

    Args:
        tmp_path: Index directory.
        beyond_pool: Names the dense search misses, as LevelCollection describes.

    Returns:
        The query object and its one collection.
    """
    entities = two_module_package(tmp_path)
    collection = LevelCollection(
        [
            (entities["chop"], 0.10),
            (entities["fruit"], 0.10),
            (entities["peel"], 0.15),
            (entities["pkg"], 0.50),
            (entities["veg"], 0.90),
        ],
        beyond_pool,
    )
    return query_with({"harnesses": collection}, tmp_path), collection  # pyrefly: ignore[bad-argument-type]


def test_propagated_search_lifts_a_function_in_the_matching_module(tmp_path: Path) -> None:
    """The enclosing module's similarity outweighs a small lead in the function's own similarity."""
    query, _ = propagation_fixture(tmp_path)

    propagated = query.propagated_search("anything", n_results=2).refs
    flat = query.search("anything", n_results=2, levels=["function"])

    assert [result["name"] for result in propagated] == ["peel", "chop"]
    assert [result["name"] for result in flat] == ["chop", "peel"]
    # 0.85 own + 0.1 * 0.9 module + 0.1 * 0.5 package
    assert propagated[0]["score"] == pytest.approx(0.99)
    query.close()


def test_propagated_search_uses_the_eval_tuned_weights() -> None:
    """The default is the weighting the gold-set sweep chose, so changing one without the other is caught."""
    assert query_temporal.PROPAGATION_WEIGHTS == {"package": 0.1, "module": 0.1, "class": 0.0}


def test_propagated_search_embeds_the_query_once(tmp_path: Path) -> None:
    """Pool and container searches share one embedding, so TEI is called once per query."""
    query, collection = propagation_fixture(tmp_path)
    embed_calls: list[list[str]] = []
    query.embedder = SimpleNamespace(  # pyrefly: ignore[bad-assignment]
        embed_query=lambda texts: embed_calls.append(texts) or [[1.0]], settings=SETTINGS
    )

    query.propagated_search("four")

    assert embed_calls == [["four"]]
    assert len(collection.embeddings_seen) == 2
    query.close()


@pytest.mark.parametrize(
    ("entity_type", "levels"), [(None, ["class"]), ("section", None), (None, ["package", "module"])]
)
def test_propagated_search_refuses_levels_without_functions(
    tmp_path: Path, entity_type: str | None, levels: list[str] | None
) -> None:
    """Propagation ranks functions and methods; other levels need --flat, and the error says so."""
    query, _ = propagation_fixture(tmp_path)

    with pytest.raises(ValueError, match="--flat"):
        query.propagated_search("anything", entity_type=entity_type, levels=levels)
    query.close()


def test_propagated_search_keeps_requested_function_levels(tmp_path: Path) -> None:
    """A -l method filter narrows the pool instead of being dropped."""
    query, _ = propagation_fixture(tmp_path)

    assert query.propagated_search("anything", levels=["method", "class"]).refs == []
    query.close()


class RecordingQuery:
    """CodeGraphQuery stand-in for the CLI, recording which search ran."""

    calls: list[tuple[str, tuple, dict]] = []

    def __init__(self, db_dir: Path) -> None:
        """Ignore the index directory.

        Args:
            db_dir: Unused.
        """

    def search(self, *args: object, **kwargs: object) -> list[dict]:
        """Record a flat search.

        Args:
            *args: Recorded.
            **kwargs: Recorded.

        Returns:
            No results.
        """
        RecordingQuery.calls.append(("search", args, kwargs))
        return []

    def propagated_search(self, *args: object, **kwargs: object) -> RankedSearch:
        """Record a propagated search.

        Args:
            *args: Recorded.
            **kwargs: Recorded.

        Returns:
            No results.
        """
        RecordingQuery.calls.append(("propagated_search", args, kwargs))
        return RankedSearch([], [], None)

    def close(self) -> None:
        """Nothing to close."""


@pytest.mark.parametrize(
    ("argv", "method"),
    [(["search", "build container"], "propagated_search"), (["search", "--flat", "build container"], "search")],
)
def test_cli_search_defaults_to_propagation_and_flat_restores_the_old_ranking(
    monkeypatch: pytest.MonkeyPatch, argv: list[str], method: str
) -> None:
    """`search` ranks with the hierarchy unless --flat is given."""
    RecordingQuery.calls = []
    monkeypatch.setattr(query_temporal, "CodeGraphQuery", RecordingQuery)
    monkeypatch.setattr(sys, "argv", ["query_temporal", *argv])

    query_temporal.main()

    assert [name for name, _, _ in RecordingQuery.calls] == [method]


@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        (["search", "peel", "--signature", "def f() -> str"], ("peel", "def f() -> str")),
        (["search", "--flat", "peel", "--signature", "def f() -> str"], ("def f() -> str\npeel", None)),
    ],
)
def test_cli_search_takes_a_draft_signature(
    monkeypatch: pytest.MonkeyPatch, argv: list[str], expected: tuple[str, str | None]
) -> None:
    """Propagated search gets it separately; a flat search only has the dense query to put it in."""
    RecordingQuery.calls = []
    monkeypatch.setattr(query_temporal, "CodeGraphQuery", RecordingQuery)
    monkeypatch.setattr(sys, "argv", ["query_temporal", *argv])

    query_temporal.main()

    [(_, args, kwargs)] = RecordingQuery.calls
    assert (args[0], kwargs.get("signature")) == expected


def test_propagated_search_reports_own_similarity_beside_the_score(tmp_path: Path) -> None:
    """The gate thresholds a function's own similarity; the propagated score can exceed 1."""
    query, _ = propagation_fixture(tmp_path)

    propagated = query.propagated_search("anything", n_results=2).refs

    assert [result["similarity"] for result in propagated] == pytest.approx([0.85, 0.90])
    query.close()


@pytest.mark.parametrize(("threshold", "verdict"), [(0.90, "similar"), (0.91, "no-match")])
def test_gate_is_similar_when_any_ref_reaches_the_threshold(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, threshold: float, verdict: str
) -> None:
    """The threshold is inclusive and comes from embedding.env, so it is tuned in one place."""
    monkeypatch.setattr(query_temporal, "load_settings", lambda: replace(SETTINGS, gate_similarity=threshold))
    query, _ = propagation_fixture(tmp_path)

    gate_verdict, ranked = query.gate("anything")

    assert gate_verdict == verdict
    assert [ref["name"] for ref in ranked.refs] == ["peel", "chop"]
    query.close()


def test_gate_is_unavailable_without_an_index_database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A repo never indexed must not read as no-match, which would wave new code through."""
    monkeypatch.setattr(query_temporal, "load_settings", lambda: SETTINGS)
    query = query_with({"harnesses": FakeCollection([("a", 0.0)])}, tmp_path)

    assert query.gate("anything") == ("unavailable", RankedSearch([], [], None))
    assert not (tmp_path / "code_graph.db").exists()
    query.close()


def test_gate_is_unavailable_for_an_empty_index(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """No collections means nothing was indexed, not that nothing similar exists."""
    monkeypatch.setattr(query_temporal, "load_settings", lambda: SETTINGS)
    two_module_package(tmp_path)
    query = query_with({}, tmp_path)

    assert query.gate("anything") == ("unavailable", RankedSearch([], [], None))
    query.close()


@pytest.mark.parametrize(
    "error",
    [
        ServiceUnavailableError("down"),
        ModelMismatchError("other model"),
        ValueError("Set EMBED_MODEL_ID"),
    ],
)
def test_gate_is_unavailable_when_services_or_settings_fail(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    """The gate reports instead of raising, so a caller can proceed without the index."""
    monkeypatch.setattr(query_temporal, "load_settings", lambda: SETTINGS)
    two_module_package(tmp_path)
    query = CodeGraphQuery(tmp_path)

    def fail(collection_name: str | None = None) -> None:
        """Raise the injected error.

        Args:
            collection_name: Unused.

        Raises:
            Exception: The parametrized error.
        """
        raise error

    monkeypatch.setattr(query, "get_collections", fail)

    assert query.gate("anything") == ("unavailable", RankedSearch([], [], None))
    query.close()


def test_cli_gate_prints_verdict_refs_and_modules(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """One line each for verdict, refs, and modules, so a caller can parse them without the index's API."""
    refs = [
        {"file": "pkg/fruit.py", "qualified_name": "pkg.fruit.peel", "similarity": 0.853, "rerank_score": 0.61},
        {"file": "pkg/veg.py", "qualified_name": "pkg.veg.chop", "similarity": 0.9, "rerank_score": 0.2},
    ]
    modules = [
        {"file": "pkg/fruit.py", "similarity": 0.9, "summary": "Fruit handling."},
        {"file": "pkg/veg.py", "similarity": 0.1, "summary": ""},
    ]
    monkeypatch.setattr(
        query_temporal.CodeGraphQuery,
        "gate",
        lambda self, text, signature=None: ("similar", RankedSearch(refs, modules, None)),
    )
    monkeypatch.setattr(sys, "argv", ["query_temporal", "gate", "peel a fruit"])

    query_temporal.main()

    # Reranked refs show the rerank score, the number the verdict compared
    assert capsys.readouterr().out.splitlines() == [
        "verdict: similar",
        "refs: pkg/fruit.py:pkg.fruit.peel (0.61), pkg/veg.py:pkg.veg.chop (0.20)",
        "modules: pkg/fruit.py (0.90) Fruit handling., pkg/veg.py (0.10)",
    ]


def test_cli_gate_prints_none_when_there_are_no_refs(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """An unavailable index still prints every line."""
    monkeypatch.setattr(
        query_temporal.CodeGraphQuery,
        "gate",
        lambda self, text, signature=None: ("unavailable", RankedSearch([], [], None)),
    )
    monkeypatch.setattr(sys, "argv", ["query_temporal", "gate", "anything"])

    query_temporal.main()

    assert capsys.readouterr().out.splitlines() == ["verdict: unavailable", "refs: none", "modules: none"]


def test_cli_gate_says_when_the_reranker_was_skipped(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A fallback verdict uses another threshold, so the caller is told; refs show own similarity."""
    refs = [{"file": "pkg/fruit.py", "qualified_name": "pkg.fruit.peel", "similarity": 0.853}]
    monkeypatch.setattr(
        query_temporal.CodeGraphQuery,
        "gate",
        lambda self, text, signature=None: ("similar", RankedSearch(refs, [], "Reranker on port 8767: refused")),
    )
    monkeypatch.setattr(sys, "argv", ["query_temporal", "gate", "peel a fruit"])

    query_temporal.main()

    assert capsys.readouterr().out.splitlines() == [
        "verdict: similar",
        "refs: pkg/fruit.py:pkg.fruit.peel (0.85)",
        "modules: none",
        "reranker: unavailable, verdict from similarity (Reranker on port 8767: refused)",
    ]


def test_cli_gate_passes_the_draft_signature(monkeypatch: pytest.MonkeyPatch) -> None:
    """--signature reaches the gate, which folds it into the dense and rerank queries."""
    seen: list[tuple[str, str | None]] = []

    def record(self: object, text: str, signature: str | None = None) -> tuple[str, RankedSearch]:
        """Record the gate's arguments.

        Args:
            self: Unused query object.
            text: Description.
            signature: Draft signature.

        Returns:
            An unavailable verdict.
        """
        seen.append((text, signature))
        return "unavailable", RankedSearch([], [], None)

    monkeypatch.setattr(query_temporal.CodeGraphQuery, "gate", record)
    monkeypatch.setattr(sys, "argv", ["query_temporal", "gate", "peel", "--signature", "def f(x: int) -> str"])

    query_temporal.main()

    assert seen == [("peel", "def f(x: int) -> str")]


def test_cli_search_prints_similarity(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """Search output shows the number the gate compares against its threshold."""
    row = {
        "collection": "harnesses",
        "type": "function",
        "qualified_name": "pkg.fruit.peel",
        "signature": None,
        "distance": 0.15,
        "score": 1.2,
        "similarity": 0.85,
    }
    monkeypatch.setattr(
        query_temporal.CodeGraphQuery,
        "propagated_search",
        lambda self, *args, **kwargs: RankedSearch([row], [], None),
    )
    monkeypatch.setattr(sys, "argv", ["query_temporal", "search", "peel"])

    query_temporal.main()

    assert "(similarity: 0.850)" in capsys.readouterr().out


def test_cli_search_prints_the_rerank_score_and_a_skipped_reranker(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The final order follows the rerank score, so it is shown; a fallback is reported on stderr."""
    row = {
        "collection": "harnesses",
        "type": "function",
        "qualified_name": "pkg.fruit.peel",
        "signature": None,
        "distance": 0.15,
        "score": 1.2,
        "similarity": 0.85,
        "rerank_score": 0.61,
    }
    monkeypatch.setattr(
        query_temporal.CodeGraphQuery,
        "propagated_search",
        lambda self, *args, **kwargs: RankedSearch([row], [], "down"),
    )
    monkeypatch.setattr(sys, "argv", ["query_temporal", "search", "peel"])

    query_temporal.main()

    output = capsys.readouterr()
    assert "(rerank: 0.610)" in output.out
    assert "reranker: unavailable (down)" in output.err


def test_lexical_ranking_matches_split_identifiers_within_levels(tmp_path: Path) -> None:
    """camelCase and `_` parts match docstring and name words; FTS operators in the query are plain words."""
    ids = {name: entity.get_id() for name, entity in two_module_package(tmp_path).items()}

    with contextlib.closing(sqlite3.connect(tmp_path / "code_graph.db")) as conn:
        assert lexical_ranking(conn, "removeSkin", ["function"], 10) == [ids["peel"]]
        assert lexical_ranking(conn, "chop OR NOT", ["function", "method"], 10) == [ids["chop"]]
        assert lexical_ranking(conn, "peel", ["method"], 10) == []
        assert lexical_ranking(conn, "?!", ["function"], 10) == []


def test_lexical_ranking_puts_more_matched_terms_first_and_honours_the_limit(tmp_path: Path) -> None:
    """BM25 ranks peel, matching two terms, above chop, matching one."""
    ids = {name: entity.get_id() for name, entity in two_module_package(tmp_path).items()}

    with contextlib.closing(sqlite3.connect(tmp_path / "code_graph.db")) as conn:
        assert lexical_ranking(conn, "peel skin chop", ["function"], 10) == [ids["peel"], ids["chop"]]
        assert lexical_ranking(conn, "peel skin chop", ["function"], 1) == [ids["peel"]]


def test_lexical_ranking_asks_for_a_rebuild_without_the_identifier_table(tmp_path: Path) -> None:
    """An index built before entity_terms existed cannot rank lexically; say how to fix it."""
    with (
        contextlib.closing(sqlite3.connect(tmp_path / "code_graph.db")) as conn,
        pytest.raises(ValueError, match="rebuild"),
    ):
        lexical_ranking(conn, "peel", ["function"], 10)


def test_fuse_rankings_rewards_agreement_and_keeps_first_seen_order_on_ties() -> None:
    """A key second in both lists beats keys first in only one; equal fused scores keep input order."""
    assert RRF_K == 60
    assert fuse_rankings([["a", "b"], ["c", "b"]])[0] == "b"
    assert fuse_rankings([["a"], ["c"]]) == ["a", "c"]


def test_lexical_hits_join_the_pool(tmp_path: Path) -> None:
    """A function the dense pool misses is fetched and ranked when its identifiers match."""
    query, collection = propagation_fixture(tmp_path, beyond_pool=frozenset({"peel"}))

    dense_only = query.propagated_search("peel", lexical=False).refs
    fused = query.propagated_search("peel").refs

    assert [ref["name"] for ref in dense_only] == ["chop"]
    assert [ref["name"] for ref in fused] == ["peel", "chop"]
    assert fused[0]["similarity"] == pytest.approx(0.85)
    query.close()


def test_lexical_ranking_reorders_the_final_refs(tmp_path: Path) -> None:
    """The lexical ranking votes on the final order, so a name match lifts a function that is a little less similar."""
    query, _ = propagation_fixture(tmp_path)

    dense_only = query.propagated_search("peel", lexical=False, propagation=False, reranking=False).refs
    fused = query.propagated_search("peel", propagation=False, reranking=False).refs

    assert [ref["name"] for ref in dense_only] == ["chop", "peel"]
    assert [ref["name"] for ref in fused] == ["peel", "chop"]
    query.close()


def test_lexical_ranking_matches_the_draft_signature(tmp_path: Path) -> None:
    """Argument and function names in the draft signature count as identifiers to match."""
    query, _ = propagation_fixture(tmp_path)

    refs = query.propagated_search("anything", signature="def peel()", propagation=False, reranking=False).refs

    assert [ref["name"] for ref in refs] == ["peel", "chop"]
    query.close()


def test_propagation_can_be_switched_off(tmp_path: Path) -> None:
    """Without propagation the pool ranks by own similarity, for evaluating each stage alone."""
    query, _ = propagation_fixture(tmp_path)

    refs = query.propagated_search("anything", propagation=False).refs

    assert [ref["name"] for ref in refs] == ["chop", "peel"]
    assert [ref["score"] for ref in refs] == pytest.approx([0.90, 0.85])
    query.close()


class RecordingReranker:
    """Stands in for chroma_server.rerank, recording its inputs and answering canned scores."""

    def __init__(self, scores: list[float]) -> None:
        """Hold the scores.

        Args:
            scores: Returned for the first len(scores) documents.
        """
        self.scores = scores
        self.calls: list[tuple[str, list[str]]] = []

    def __call__(self, query: str, documents: list[str], settings: EmbeddingSettings | None = None) -> list[float]:
        """Record a rerank call.

        Args:
            query: Rerank query.
            documents: Texts to score.
            settings: Ignored.

        Returns:
            The canned scores, one per document.
        """
        self.calls.append((query, documents))
        return self.scores[: len(documents)]


def install_reranker(monkeypatch: pytest.MonkeyPatch, reranker: RecordingReranker) -> None:
    """Stand in for a configured, answering rerank service.

    Args:
        monkeypatch: The test's patcher.
        reranker: Records the calls and returns canned scores.
    """
    monkeypatch.setattr(query_temporal, "rerank", reranker)
    monkeypatch.setattr(query_temporal, "reranker_port", lambda settings: 8767)


def test_reranker_orders_the_pool_by_docstring_or_body_text(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Documented functions are scored on their docstring text, undocumented ones on their body."""
    reranker = RecordingReranker([0.1, 0.9])
    install_reranker(monkeypatch, reranker)
    query, _ = propagation_fixture(tmp_path)

    ranked = query.propagated_search("anything")

    assert reranker.calls == [
        (
            "anything",
            [
                "function: peel\nsignature: None\ndescription: Remove the skin.",
                "function: chop\nsignature: None\ncode: def chop(): ...",
            ],
        )
    ]
    assert [(ref["name"], ref["rerank_score"]) for ref in ranked.refs] == [("chop", 0.9), ("peel", 0.1)]
    assert ranked.rerank_error is None
    query.close()


def test_rerank_ties_keep_the_propagated_order(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Equal scores leave the hierarchy's order in place, so reranking never shuffles at random."""
    install_reranker(monkeypatch, RecordingReranker([0.5, 0.5]))
    query, _ = propagation_fixture(tmp_path)

    assert [ref["name"] for ref in query.propagated_search("anything").refs] == ["peel", "chop"]
    query.close()


def test_reranker_sees_only_the_top_of_the_pool(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Refs past RERANK_POOL follow the reranked ones in propagated order, without a rerank score."""
    reranker = RecordingReranker([0.3])
    install_reranker(monkeypatch, reranker)
    monkeypatch.setattr(query_temporal, "RERANK_POOL", 1)
    query, _ = propagation_fixture(tmp_path)

    refs = query.propagated_search("anything").refs

    assert [len(documents) for _, documents in reranker.calls] == [1]
    assert [(ref["name"], ref.get("rerank_score")) for ref in refs] == [("peel", 0.3), ("chop", None)]
    query.close()


def test_draft_signature_joins_the_dense_and_rerank_queries(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The signature goes first, then the description, in both queries."""
    reranker = RecordingReranker([0.5, 0.5])
    install_reranker(monkeypatch, reranker)
    query, _ = propagation_fixture(tmp_path)
    embedded: list[list[str]] = []
    query.embedder = SimpleNamespace(  # pyrefly: ignore[bad-assignment]
        embed_query=lambda texts: embedded.append(texts) or [[1.0]], settings=SETTINGS
    )

    query.propagated_search("peel a fruit", signature="def f(x: int) -> str")

    assert embedded == [["def f(x: int) -> str\npeel a fruit"]]
    assert [rerank_query for rerank_query, _ in reranker.calls] == ["def f(x: int) -> str\npeel a fruit"]
    query.close()


def test_search_falls_back_to_the_propagated_order_when_the_reranker_is_down(tmp_path: Path) -> None:
    """The fixture's settings name no reranker port; the reason is kept for the caller to report."""
    query, _ = propagation_fixture(tmp_path)

    ranked = query.propagated_search("anything")

    assert [ref["name"] for ref in ranked.refs] == ["peel", "chop"]
    assert all("rerank_score" not in ref for ref in ranked.refs)
    assert ranked.rerank_error is not None
    assert "RERANK_PORT" in ranked.rerank_error
    query.close()


def test_no_reranker_configured_skips_fetching_its_documents(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Without RERANK_PORT the documents would go nowhere, so Chroma is not asked for them."""
    query, _ = propagation_fixture(tmp_path)
    fetches: list[list[str]] = []
    monkeypatch.setattr(query, "rerank_documents", lambda entity_ids, collection_name: fetches.append(entity_ids) or {})

    ranked = query.propagated_search("anything")

    assert fetches == []
    assert ranked.rerank_error is not None and "RERANK_PORT" in ranked.rerank_error
    query.close()


def test_reranking_can_be_switched_off(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Switched off is not a failure, so no error is reported and the reranker is never called."""
    reranker = RecordingReranker([0.9, 0.1])
    install_reranker(monkeypatch, reranker)
    query, _ = propagation_fixture(tmp_path)

    ranked = query.propagated_search("anything", reranking=False)

    assert (reranker.calls, ranked.rerank_error) == ([], None)
    query.close()


def test_module_ranking_adds_pooled_function_scores_to_module_similarity(tmp_path: Path) -> None:
    """A module ranks by its own similarity plus the propagated scores of its pooled functions."""
    ids = {name: entity.get_id() for name, entity in two_module_package(tmp_path).items()}
    tree = load_entity_tree(tmp_path / "code_graph.db", tmp_path)

    ranking = module_ranking(
        [(ids["peel"], 1.2), (ids["chop"], 1.05)], {ids["fruit"]: 0.9, ids["veg"]: 0.1, ids["pkg"]: 0.5}, tree
    )

    assert ranking == [(ids["fruit"], pytest.approx(2.1)), (ids["veg"], pytest.approx(1.15))]


def test_propagated_search_lists_modules_with_their_summary(tmp_path: Path) -> None:
    """Each module carries its path, own similarity, term, and the first line of its docstring."""
    query, _ = propagation_fixture(tmp_path)

    modules = query.propagated_search("anything").modules

    assert [(module["file"], module["similarity"], module["score"], module["summary"]) for module in modules] == [
        # Module similarity plus its function's propagated score: 0.9 + 0.99, and 0.1 + 0.96
        ("pkg/fruit.py", pytest.approx(0.9), pytest.approx(1.89), "Fruit handling."),
        ("pkg/veg.py", pytest.approx(0.1), pytest.approx(1.06), ""),
    ]
    query.close()


@pytest.mark.parametrize(("threshold", "verdict"), [(0.6, "similar"), (0.61, "no-match")])
def test_gate_uses_the_rerank_score_and_its_own_threshold(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, threshold: float, verdict: str
) -> None:
    """Rerank scores are on another scale than cosine similarity, so they have their own threshold."""
    install_reranker(monkeypatch, RecordingReranker([0.6, 0.2]))
    # A similarity threshold every ref passes, so only the rerank threshold can say no-match
    monkeypatch.setattr(
        query_temporal,
        "load_settings",
        lambda: replace(SETTINGS, gate_similarity=0.0, rerank_gate_score=threshold),
    )
    query, _ = propagation_fixture(tmp_path)

    gate_verdict, ranked = query.gate("anything")

    assert gate_verdict == verdict
    assert ranked.rerank_error is None
    assert [module["file"] for module in ranked.modules] == ["pkg/fruit.py", "pkg/veg.py"]
    query.close()


def test_gate_passes_the_signature_to_search(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The draft signature shapes the gate's dense query too."""
    monkeypatch.setattr(query_temporal, "load_settings", lambda: SETTINGS)
    query, _ = propagation_fixture(tmp_path)
    embedded: list[list[str]] = []
    query.embedder = SimpleNamespace(  # pyrefly: ignore[bad-assignment]
        embed_query=lambda texts: embedded.append(texts) or [[1.0]], settings=SETTINGS
    )

    query.gate("peel", signature="def f() -> str")

    assert embedded == [["def f() -> str\npeel"]]
    query.close()
