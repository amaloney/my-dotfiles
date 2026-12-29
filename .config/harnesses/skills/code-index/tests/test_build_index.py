"""Tests for build_index: entities become Chroma entries, and config globs pick the files scanned."""

import contextlib
import sys
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import build_index  # noqa: E402
from build_index_temporal import BODY_FACET, COMBINED_FACET, DOCSTRING_FACET  # noqa: E402
from chroma_server import EmbeddingSettings  # noqa: E402

TEST_SETTINGS = EmbeddingSettings("org/model", "0123abcd", "query: ", "passage: ", 0, 0, 8192)


class RecordingCollection:
    """Stand-in for a Chroma collection that keeps every added entry."""

    def __init__(self) -> None:
        """Start empty."""
        self.ids: list[str] = []
        self.documents: list[str] = []
        self.metadatas: list[dict] = []

    def add(self, ids: list[str], documents: list[str], metadatas: list[dict]) -> None:
        """Record one batch.

        Args:
            ids: Entry IDs.
            documents: Searchable text.
            metadatas: Per-entry metadata.
        """
        self.ids.extend(ids)
        self.documents.extend(documents)
        self.metadatas.extend(metadatas)


def test_functions_are_indexed_as_docstring_and_body_entries(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The flat index uses the same split layout as the temporal one."""
    (tmp_path / "mod.py").write_text(
        'class Box:\n    """Holds things."""\n\n    def open(self) -> None:\n        """Lift the lid."""\n'
        "        self.lid = 1\n\n\ndef bare() -> int:\n    return 2\n"
    )
    collection = RecordingCollection()

    @contextlib.contextmanager
    def fake_chroma_client(database: str, settings: object) -> Iterator[SimpleNamespace]:
        """Hand out a client placeholder; staging is faked separately.

        Args:
            database: Ignored.
            settings: Ignored.

        Yields:
            An empty client placeholder.
        """
        yield SimpleNamespace()

    monkeypatch.setattr(build_index, "embedding_function", lambda: SimpleNamespace(settings=TEST_SETTINGS))
    monkeypatch.setattr(build_index, "chroma_client", fake_chroma_client)
    monkeypatch.setattr(build_index, "staging_collection", lambda *_: collection)
    monkeypatch.setattr(build_index, "publish_collection", lambda *_: None)
    config = {"source_patterns": ["**/*.py"], "exclude_patterns": [], "collection_name": "code_entities"}

    build_index.build_index(tmp_path, tmp_path / "stats.json", config)

    rows = [(metadata["name"], metadata["facet"]) for metadata in collection.metadatas]
    assert rows == [
        ("Box", COMBINED_FACET),
        ("open", DOCSTRING_FACET),
        ("open", BODY_FACET),
        ("bare", BODY_FACET),
    ]
    assert len(set(collection.ids)) == 4
    assert collection.metadatas[1]["entity_id"] == collection.metadatas[2]["entity_id"]
    assert "Lift the lid." not in collection.documents[2]


@pytest.mark.parametrize(
    ("relative_path", "pattern", "expected"),
    [
        ("tests/check.py", "tests/**", True),
        ("tests/unit/check.py", "tests/**", True),
        ("pkg/tests/check.py", "tests/**", False),
        ("test_root.py", "**/test_*.py", True),
        ("pkg/sub/test_deep.py", "**/test_*.py", True),
        ("pkg/sub/deep_test.py", "**/test_*.py", False),
        ("pkg/.venv/lib/site.py", "**/.*/**", True),
        ("pkg/module.py", "pkg/?odule.py", True),
        ("pkg/sub/module.py", "pkg/*.py", False),
    ],
)
def test_matches_pattern_globs_the_whole_relative_path(
    tmp_path: Path, relative_path: str, pattern: str, expected: bool
) -> None:
    """`**` spans folders and a pattern anchors at the root, on every supported Python."""
    assert build_index.matches_pattern(tmp_path / relative_path, [pattern], tmp_path) is expected
