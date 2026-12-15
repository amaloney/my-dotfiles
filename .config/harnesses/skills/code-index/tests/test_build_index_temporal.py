import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from build_index_temporal import (  # noqa: E402
    DEFAULT_COLLECTION,
    TextChunk,
    extract_text_chunks,
    load_collections,
    split_long_chunk,
    split_markdown,
)


def write_pyproject(project_root: Path, body: str) -> None:
    """Drop a pyproject.toml into a fake repo root.

    Args:
        project_root: Fake repo root.
        body: TOML text.
    """
    (project_root / "pyproject.toml").write_text(body)


def test_collections_resolve_relative_to_project_root(tmp_path: Path) -> None:
    """Folders are repo-relative so the config works from any cwd."""
    write_pyproject(
        tmp_path,
        '[tool.code-index.collections]\nharnesses = ".config/harnesses"\nhome-lab = ".config/home-lab"\n',
    )

    collections = load_collections(tmp_path)

    assert collections == {
        "harnesses": tmp_path / ".config/harnesses",
        "home-lab": tmp_path / ".config/home-lab",
    }


def test_missing_pyproject_yields_no_collections(tmp_path: Path) -> None:
    """No pyproject means single-collection mode."""
    assert load_collections(tmp_path) == {}


def test_pyproject_without_table_yields_no_collections(tmp_path: Path) -> None:
    """A pyproject without the table also means single-collection mode."""
    write_pyproject(tmp_path, '[project]\nname = "demo"\n')

    assert load_collections(tmp_path) == {}


@pytest.mark.parametrize("bad_name", ["ab", "-lead", "trail_", "has space", "a/b"])
def test_invalid_collection_name_fails_naming_it(tmp_path: Path, bad_name: str) -> None:
    """Chroma would reject these later with a vaguer error, so fail early and name the culprit."""
    write_pyproject(tmp_path, f'[tool.code-index.collections]\n"{bad_name}" = "src"\n')

    with pytest.raises(ValueError, match=bad_name):
        load_collections(tmp_path)


def test_default_collection_name_is_kept_for_single_mode() -> None:
    """Single-collection repos keep the historical collection name."""
    assert DEFAULT_COLLECTION == "code_entities"


def test_markdown_preamble_named_after_stem_and_sections_by_heading() -> None:
    """Text before the first heading is named after the file."""
    lines = ["intro text", "", "# Title", "body", "## Sub", "more"]

    chunks = split_markdown(lines, "README")

    assert chunks == [
        TextChunk("README", 1, ["intro text", ""]),
        TextChunk("Title", 3, ["# Title", "body"]),
        TextChunk("Sub", 5, ["## Sub", "more"]),
    ]


def test_markdown_blank_preamble_is_dropped() -> None:
    """Whitespace-only preambles would be noise in search."""
    chunks = split_markdown(["", "# Only", "text"], "notes")

    assert chunks == [TextChunk("Only", 2, ["# Only", "text"])]


def test_markdown_ignores_hash_lines_inside_fences() -> None:
    """Shell comments in code fences are not headings."""
    lines = ["# Setup", "```bash", "# not a heading", "echo hi", "```", "after"]

    chunks = split_markdown(lines, "doc")

    assert chunks == [TextChunk("Setup", 1, lines)]


def test_markdown_seven_hashes_is_not_a_heading() -> None:
    """Markdown headings stop at six levels."""
    lines = ["# Top", "####### deep", "text"]

    assert split_markdown(lines, "doc") == [TextChunk("Top", 1, lines)]


def test_short_chunk_is_not_split() -> None:
    """Exactly the limit stays whole and keeps its name."""
    chunk = TextChunk("Short", 4, ["line"] * 60)

    assert split_long_chunk(chunk) == [chunk]


def test_long_chunk_splits_into_numbered_parts_with_real_lines() -> None:
    """Parts keep real line numbers so results point at the right place."""
    lines = [f"line {number}" for number in range(130)]

    parts = split_long_chunk(TextChunk("Long", 10, lines))

    assert [part.name for part in parts] == ["Long (part 1)", "Long (part 2)", "Long (part 3)"]
    assert [part.line_start for part in parts] == [10, 70, 130]
    assert [len(part.lines) for part in parts] == [60, 60, 10]
    assert parts[2].lines[0] == "line 120"


def test_text_chunks_cover_markdown_and_whole_files(tmp_path: Path) -> None:
    """Repeated headings still get distinct IDs; non-markdown files stay whole."""
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "guide.md").write_text("# A\none\n# A\ntwo\n")
    (docs / "config.toml").write_text("[x]\ny = 1\n")

    markdown_chunks = extract_text_chunks(docs / "guide.md", tmp_path)
    file_chunks = extract_text_chunks(docs / "config.toml", tmp_path)

    assert [chunk.qualified_name for chunk in markdown_chunks] == ["docs/guide.md#A", "docs/guide.md#A"]
    assert {chunk.entity_type for chunk in markdown_chunks} == {"section"}
    assert [(chunk.line_start, chunk.line_end) for chunk in markdown_chunks] == [(1, 2), (3, 4)]
    assert len({chunk.get_id() for chunk in markdown_chunks}) == 2
    assert [(chunk.entity_type, chunk.qualified_name, chunk.line_end) for chunk in file_chunks] == [
        ("file", "docs/config.toml#config.toml", 2)
    ]
    assert file_chunks[0].signature is None
    assert file_chunks[0].docstring is None


def test_text_chunk_search_text_holds_path_name_and_body(tmp_path: Path) -> None:
    """Embedding text carries where the chunk lives as well as what it says."""
    (tmp_path / "notes.md").write_text("# Wiring\nconnect the relay\n")

    (chunk,) = extract_text_chunks(tmp_path / "notes.md", tmp_path)
    searchable = chunk.to_searchable_text()

    assert "notes.md" in searchable
    assert "Wiring" in searchable
    assert "connect the relay" in searchable


def test_oversized_and_binary_files_are_skipped(tmp_path: Path) -> None:
    """Huge or non-UTF-8 files would bloat or break the embedding step."""
    (tmp_path / "big.txt").write_text("x" * 200_001)
    (tmp_path / "blob.json").write_bytes(b"\xff\xfe\x00bad")

    assert extract_text_chunks(tmp_path / "big.txt", tmp_path) == []
    assert extract_text_chunks(tmp_path / "blob.json", tmp_path) == []
