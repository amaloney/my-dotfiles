"""Tests for query: search against a fake Chroma collection."""

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import query  # noqa: E402


class FakeCollection:
    """Chroma collection double answering every query with canned facet entries."""

    def __init__(self, hits: list[tuple[str, str, float]]) -> None:
        """Hold canned hits.

        Args:
            hits: `(entity_id, facet, distance)` triples, nearest first.
        """
        self.hits = hits
        self.n_results_seen = 0

    def query(self, query_embeddings: list[list[float]], n_results: int, where: object, include: list[str]) -> dict:
        """Answer like Chroma does for a single query vector.

        Args:
            query_embeddings: Ignored.
            n_results: Maximum hits; recorded.
            where: Ignored.
            include: Ignored; every field is returned.

        Returns:
            Chroma-shaped payload with one row per hit.
        """
        self.n_results_seen = n_results
        hits = self.hits[:n_results]
        return {
            "ids": [[f"{entity_id}#{facet}" for entity_id, facet, _ in hits]],
            "metadatas": [
                [
                    {
                        "name": entity_id,
                        "type": "function",
                        "file": f"{entity_id}.py",
                        "line": 1,
                        "signature": f"def {entity_id}()",
                        "entity_id": entity_id,
                        "facet": facet,
                    }
                    for entity_id, facet, _ in hits
                ]
            ],
            "documents": [[f"code: {entity_id}" for entity_id, _, _ in hits]],
            "distances": [[distance for _, _, distance in hits]],
        }


def test_search_prints_each_entity_once(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """A function hit through both facets is listed once, at its better relevance."""
    collection = FakeCollection(
        [("alpha", "docstring", 0.1), ("alpha", "body", 0.2), ("beta", "body", 0.3), ("gamma", "body", 0.4)]
    )
    monkeypatch.setattr(query, "get_collection", lambda: collection)
    monkeypatch.setattr(query, "embedding_function", lambda: SimpleNamespace(embed_query=lambda texts: [[0.0]]))

    query.search("anything", n_results=2)

    printed = capsys.readouterr().out
    assert printed.count("] alpha") == 1
    assert "] beta" in printed
    assert "gamma" not in printed
    assert "Relevance: 0.90" in printed
    assert collection.n_results_seen == 4
