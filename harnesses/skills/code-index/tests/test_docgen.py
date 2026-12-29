"""Tests for docgen: generated docstrings live in the index's side table and never touch the indexed repo."""

import json
import shutil
import sqlite3
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import docgen  # noqa: E402
from build_index_temporal import DEFAULT_COLLECTION  # noqa: E402
from docgen import docstring_status, ingest, prepare  # noqa: E402

FRUIT_SOURCE = '''def documented() -> int:
    """Count apples."""
    return 1


class Basket:
    def count(self) -> int:
        def tally() -> int:
            return 1

        return tally()
'''
OTHER_SOURCE = '"""Other things."""\n\n\ndef helper() -> None:\n    pass\n'


class Layout:
    """A throwaway repo and its index directory, laid out as install.sh would."""

    def __init__(self, root: Path) -> None:
        """Write the repo's package and copy the schema into its index directory.

        Args:
            root: Empty directory that becomes the repo root.
        """
        self.repo = root
        package = root / "pkg"
        package.mkdir()
        (package / "__init__.py").write_text("")
        (package / "fruit.py").write_text(FRUIT_SOURCE)
        (package / "other.py").write_text(OTHER_SOURCE)
        self.index_dir = root / ".harness" / "code-index"
        self.index_dir.mkdir(parents=True)
        shutil.copy(SCRIPTS / "schema.sql", self.index_dir / "schema.sql")
        self.collections = {DEFAULT_COLLECTION: package}
        self.last_ids: dict[str, str] = {}

    def prepare(
        self, batch_size: int = 2, helper: str | None = None, exclude_patterns: list[str] | None = None
    ) -> list[list[dict]]:
        """Run prepare and read back every batch it wrote.

        Args:
            batch_size: Items per batch before a new one starts.
            helper: vim-doge-helper path, or None when absent.
            exclude_patterns: docgen_exclude globs; None excludes nothing.

        Returns:
            Items of each batch, in batch order; their IDs by qualified name land in last_ids.
        """
        paths = prepare(self.index_dir, self.collections, self.repo, batch_size, helper, exclude_patterns or [])
        batches = [json.loads(path.read_text()) for path in paths]
        self.last_ids = {item["qualified_name"]: item["entity_id"] for batch in batches for item in batch}
        return batches

    def write_out(self, number: int, payload: object) -> None:
        """Write a subagent's answer for one batch.

        Args:
            number: Batch number.
            payload: JSON content of the out file.
        """
        (self.index_dir / "docgen" / f"batch-{number:03d}.out.json").write_text(json.dumps(payload))

    def stored(self) -> dict[str, tuple[str, str, str]]:
        """Read the side table.

        Returns:
            Entity ID mapped to (kind, docstring, model).
        """
        with sqlite3.connect(self.index_dir / "code_graph.db") as conn:
            rows = conn.execute("SELECT entity_id, kind, docstring, model FROM generated_docstrings").fetchall()
        return {entity_id: (kind, docstring, model) for entity_id, kind, docstring, model in rows}


@pytest.fixture
def layout(tmp_path: Path) -> Layout:
    """Fresh repo and index directory.

    Args:
        tmp_path: pytest temporary directory.

    Returns:
        The layout.
    """
    return Layout(tmp_path)


def test_prepare_batches_undocumented_entities_whole_modules_at_a_time(layout: Layout) -> None:
    """A module's items stay in one batch even past the batch size, so a subagent sees the whole file."""
    batches = layout.prepare(batch_size=2)

    assert [[item["qualified_name"] for item in batch] for batch in batches] == [
        ["pkg.fruit", "pkg.fruit.Basket", "pkg.fruit.Basket.count", "pkg.fruit.Basket.tally"],
        ["pkg.other.helper"],
    ]
    module_item = batches[0][0]
    assert module_item["kind"] == "module"
    assert module_item["file"] == str(layout.repo / "pkg" / "fruit.py")
    assert module_item["line"] == 1
    assert module_item["source"] == FRUIT_SOURCE.rstrip("\n")
    assert module_item["source_hash"]
    assert "skeleton" not in module_item
    assert [item["kind"] for item in batches[0][1:]] == ["class", "method", "method"]


def test_prepare_defers_a_package_until_its_modules_are_described(
    layout: Layout, capsys: pytest.CaptureFixture[str]
) -> None:
    """Packages are described from their modules' docstrings, so they wait for them."""
    batches = layout.prepare()

    assert batches
    assert "pkg" not in layout.last_ids
    assert "1 package" in capsys.readouterr().out


def test_ingest_stores_valid_docstrings_and_rejects_the_rest(layout: Layout) -> None:
    """Empty answers, leftover placeholders, and IDs that were never asked for are refused."""
    layout.prepare()
    ids = layout.last_ids
    layout.write_out(
        1,
        {
            "model": "claude-haiku",
            "docstrings": [
                {"entity_id": ids["pkg.fruit"], "docstring": "  Fruit counting.  "},
                {"entity_id": ids["pkg.fruit.Basket"], "docstring": "   "},
                {"entity_id": ids["pkg.fruit.Basket.count"], "docstring": "Count. [TODO: describe]"},
                {"entity_id": "never-asked", "docstring": "Made up."},
            ],
        },
    )
    layout.write_out(2, [{"entity_id": ids["pkg.other.helper"], "docstring": "Help out."}])

    counts = ingest(layout.index_dir)

    assert counts == {"stored": 2, "empty": 1, "placeholder": 1, "unknown": 1}
    assert layout.stored() == {
        ids["pkg.fruit"]: ("module", "Fruit counting.", "claude-haiku"),
        ids["pkg.other.helper"]: ("function", "Help out.", "unknown"),
    }
    assert list((layout.index_dir / "docgen").iterdir()) == []


def test_second_round_asks_only_for_what_is_left_and_packages_last(layout: Layout) -> None:
    """After modules are described their package is ready, and it comes after everything else."""
    layout.prepare()
    ids = layout.last_ids
    layout.write_out(1, {"model": "m", "docstrings": [{"entity_id": ids["pkg.fruit"], "docstring": "Fruit counting."}]})
    layout.write_out(2, {"model": "m", "docstrings": [{"entity_id": ids["pkg.other.helper"], "docstring": "Help."}]})
    ingest(layout.index_dir)

    batches = layout.prepare(batch_size=10)

    assert [[item["qualified_name"] for item in batch] for batch in batches] == [
        ["pkg.fruit.Basket", "pkg.fruit.Basket.count", "pkg.fruit.Basket.tally"],
        ["pkg"],
    ]
    package_item = batches[-1][0]
    assert package_item["kind"] == "package"
    assert package_item["source"] == "pkg.fruit: Fruit counting.\npkg.other: Other things."


def test_changed_source_is_asked_for_again(layout: Layout) -> None:
    """A docstring generated for old code no longer counts once the code changes."""
    layout.prepare()
    ids = layout.last_ids
    layout.write_out(2, {"model": "m", "docstrings": [{"entity_id": ids["pkg.other.helper"], "docstring": "Help."}]})
    ingest(layout.index_dir)
    layout.prepare()
    assert "pkg.other.helper" not in layout.last_ids

    (layout.repo / "pkg" / "other.py").write_text(OTHER_SOURCE.replace("pass", "return None"))

    layout.prepare()
    assert "pkg.other.helper" in layout.last_ids


def test_prepare_skips_paths_matching_docgen_exclude(layout: Layout) -> None:
    """Patterns match the whole repo-relative path, so `tests/**` reaches nested files but not `pkg/tests/`."""
    nested_tests = layout.repo / "tests" / "unit"
    nested_tests.mkdir(parents=True)
    (nested_tests / "check_fruit.py").write_text("def check() -> None:\n    pass\n")
    package_tests = layout.repo / "pkg" / "tests"
    package_tests.mkdir()
    (package_tests / "check_basket.py").write_text("def check() -> None:\n    pass\n")
    layout.collections = {DEFAULT_COLLECTION: layout.repo}

    layout.prepare(batch_size=50, exclude_patterns=["tests/**"])

    assert "tests.unit.check_fruit.check" not in layout.last_ids
    assert "pkg.tests.check_basket.check" in layout.last_ids
    assert "pkg.other.helper" in layout.last_ids


def test_shipped_config_excludes_tests_from_docgen() -> None:
    """Test code gains little from generated docstrings, so the shipped config leaves it out."""
    config = json.loads((SCRIPTS / "index_config.json").read_text())

    assert config["docgen_exclude"] == ["tests/**"]


def test_prepare_refuses_while_answers_wait_to_be_ingested(layout: Layout) -> None:
    """New batches would renumber the old ones and pair answers with the wrong items."""
    layout.prepare()
    layout.write_out(1, [])

    with pytest.raises(FileExistsError, match="ingest"):
        layout.prepare()


def test_prepare_includes_the_helper_skeleton_for_definitions(layout: Layout, monkeypatch: pytest.MonkeyPatch) -> None:
    """The skeleton gives the subagent the Args/Returns layout; modules have no def line to ask about."""
    asked: list[tuple[str, int]] = []

    def fake_request(helper: str, path: Path, line: int) -> list[str]:
        """Answer like vim-doge-helper.

        Args:
            helper: Helper path.
            path: File asked about.
            line: Definition line.

        Returns:
            A one-line skeleton.
        """
        asked.append((path.name, line))
        return ['"""[TODO:summary]"""']

    monkeypatch.setattr(docgen, "request_docblock", fake_request)

    batches = layout.prepare(helper="vim-doge-helper")

    skeletons = {item["qualified_name"]: item.get("skeleton") for batch in batches for item in batch}
    assert skeletons["pkg.fruit.Basket"] == ['"""[TODO:summary]"""']
    assert skeletons["pkg.fruit"] is None
    assert ("fruit.py", 1) not in asked


def test_docgen_never_writes_into_the_indexed_repo(layout: Layout) -> None:
    """Third-party sources stay byte-for-byte as they were; only the index directory changes."""

    def snapshot() -> dict[str, bytes]:  # style:allow - one definition so the before and after reads match exactly
        """Read every repo file outside `.harness`.

        Returns:
            Relative path mapped to content.
        """
        return {
            path.relative_to(layout.repo).as_posix(): path.read_bytes()
            for path in layout.repo.rglob("*")
            if path.is_file() and ".harness" not in path.parts
        }

    before = snapshot()
    layout.prepare()
    ids = layout.last_ids
    layout.write_out(1, {"model": "m", "docstrings": [{"entity_id": ids["pkg.fruit"], "docstring": "Fruit."}]})
    ingest(layout.index_dir)

    assert snapshot() == before


def test_status_counts_author_generated_and_missing_by_kind(layout: Layout) -> None:
    """One table shows how far generation has got."""
    layout.prepare()
    ids = layout.last_ids
    layout.write_out(1, {"model": "m", "docstrings": [{"entity_id": ids["pkg.fruit"], "docstring": "Fruit."}]})
    layout.write_out(2, {"model": "m", "docstrings": [{"entity_id": ids["pkg.other.helper"], "docstring": "Help."}]})
    ingest(layout.index_dir)

    counts = docstring_status(layout.index_dir, layout.collections, layout.repo)

    assert counts == {
        "package": {"author": 0, "generated": 0, "missing": 1},
        "module": {"author": 1, "generated": 1, "missing": 0},
        "class": {"author": 0, "generated": 0, "missing": 1},
        "function": {"author": 1, "generated": 1, "missing": 0},
        "method": {"author": 0, "generated": 0, "missing": 2},
    }
