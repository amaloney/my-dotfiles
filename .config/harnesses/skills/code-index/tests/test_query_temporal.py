import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from query_temporal import CodeGraphQuery  # noqa: E402


class FakeCollection:
    """Stands in for a Chroma collection so merging is testable without a server."""

    def __init__(self, hits: list[tuple[str, float]]) -> None:
        """Hold canned hits.

        Args:
            hits: `(name, distance)` pairs, nearest first.
        """
        self.hits = hits
        self.where_seen: object = None

    def query(self, query_texts: list[str], n_results: int, where: object, include: list[str]) -> dict:
        """Answer like Chroma does for a single query text.

        Args:
            query_texts: Ignored; the hits are canned.
            n_results: Maximum hits.
            where: Recorded so tests can check the filter.
            include: Ignored; every field is returned.

        Returns:
            Chroma-shaped payload with one row per hit.
        """
        self.where_seen = where
        hits = self.hits[:n_results]
        return {
            "documents": [[name for name, _ in hits]],
            "metadatas": [[{"name": name, "type": "function", "qualified_name": name} for name, _ in hits]],
            "distances": [[distance for _, distance in hits]],
        }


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
