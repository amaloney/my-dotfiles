"""Tests for the bi-temporal index builder: extraction, entity levels, documents, and storage."""

import contextlib
import hashlib
import shutil
import sqlite3
import subprocess
import sys
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import build_index_temporal  # noqa: E402
import chromadb.errors  # noqa: E402
from build_index_temporal import (  # noqa: E402
    BODY_FACET,
    COMBINED_FACET,
    DEFAULT_COLLECTION,
    DEFAULT_EMBED_EXCLUDE,
    DOCSTRING_FACET,
    GENERATED_DOCSTRING_FACET,
    MAX_CHUNK_LINES,
    CodeEntity,
    TextChunk,
    add_in_batches,
    attach_generated_docstrings,
    best_per_entity,
    extract_folder_code,
    extract_from_file,
    extract_text_chunks,
    find_files,
    get_file_first_commit,
    identifier_terms,
    init_database,
    link_parents,
    load_collections,
    load_config,
    load_first_commits,
    matches_pattern,
    resolve_collections,
    split_documents,
    split_long_chunk,
    split_markdown,
    store_entities,
    store_entity_terms,
    store_in_chromadb,
)
from chroma_server import STAGING_SUFFIX, EmbeddingSettings, collection_metadata  # noqa: E402

UNTRACKED_COMMIT = ("head-sha", "head-time")
TEST_SETTINGS = EmbeddingSettings("org/model", "0123abcd", "query: ", "passage: ", 0, 0, 8192)


def git(repo: Path, *arguments: str) -> str:  # style:allow - one place for the test identity and no-signing flags
    """Run git in a throwaway repo with a fixed identity and no signing.

    Args:
        repo: Repository directory.
        *arguments: git subcommand and its arguments.

    Returns:
        Stripped stdout.
    """
    return subprocess.check_output(  # noqa: S603 - argv is fixed test input
        ["git", "-c", "user.name=test", "-c", "user.email=test@example.com", "-c", "commit.gpgsign=false", *arguments],  # noqa: S607 - git from PATH
        cwd=repo,
        text=True,
    ).strip()


def commit_all(repo: Path, message: str) -> str:
    """Stage everything and commit.

    Args:
        repo: Repository directory.
        message: Commit message.

    Returns:
        The new commit's SHA.
    """
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", message)
    return git(repo, "rev-parse", "HEAD")


@pytest.fixture
def history_repo(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    """Repo where pkg/a.py is added, pkg/b.py is added later, then a.py is renamed to c.py.

    Args:
        tmp_path: pytest temporary directory.

    Returns:
        Repo root and the SHA of each commit by label.
    """
    git(tmp_path, "init", "-q")
    package = tmp_path / "pkg"
    package.mkdir()
    (package / "a.py").write_text("def alpha() -> int:\n    return 1\n")
    first = commit_all(tmp_path, "add a")
    (package / "b.py").write_text("def beta() -> int:\n    return 2\n")
    second = commit_all(tmp_path, "add b")
    git(tmp_path, "mv", "pkg/a.py", "pkg/c.py")
    third = commit_all(tmp_path, "rename a to c")
    return tmp_path, {"add_a": first, "add_b": second, "rename": third}


def test_first_commits_follow_renames_to_the_original_add(history_repo: tuple[Path, dict[str, str]]) -> None:
    """A renamed file keeps its original birth commit, matching the old per-file `--follow` lookup."""
    repo, shas = history_repo

    first_commits = load_first_commits(repo)

    assert first_commits["pkg/c.py"][0] == shas["add_a"]
    assert first_commits["pkg/b.py"][0] == shas["add_b"]
    assert "pkg/a.py" not in first_commits
    assert first_commits["pkg/c.py"][1]  # ISO commit time present


def test_first_commits_are_relative_to_a_subdirectory_repo_path(history_repo: tuple[Path, dict[str, str]]) -> None:
    """repo_path may sit below the git top level; keys stay relative to repo_path."""
    repo, shas = history_repo

    assert load_first_commits(repo / "pkg") == {
        "b.py": load_first_commits(repo)["pkg/b.py"],
        "c.py": load_first_commits(repo)["pkg/c.py"],
    }
    assert load_first_commits(repo / "pkg")["c.py"][0] == shas["add_a"]


def test_deleted_then_readded_path_takes_the_readd_commit(history_repo: tuple[Path, dict[str, str]]) -> None:
    """The file living at a reused path today was born at the re-add, not with its deleted namesake."""
    repo, _ = history_repo
    (repo / "pkg" / "b.py").unlink()
    commit_all(repo, "delete b")
    (repo / "pkg" / "b.py").write_text("def beta_again() -> int:\n    return 3\n")
    readd = commit_all(repo, "re-add b")

    assert load_first_commits(repo)["pkg/b.py"][0] == readd


def test_rename_on_a_merged_branch_keeps_the_original_birth(history_repo: tuple[Path, dict[str, str]]) -> None:
    """The merge re-reports the branch's rename against main; that must not restamp the file."""
    repo, shas = history_repo
    main_branch = git(repo, "branch", "--show-current")
    git(repo, "switch", "-q", "-c", "side")
    git(repo, "mv", "pkg/b.py", "pkg/d.py")
    commit_all(repo, "rename b to d on side")
    git(repo, "switch", "-q", main_branch)
    (repo / "pkg" / "e.py").write_text("def epsilon() -> None:\n    pass\n")
    commit_all(repo, "add e on main")
    git(repo, "merge", "-q", "--no-ff", "--no-edit", "side")

    first_commits = load_first_commits(repo)

    assert first_commits["pkg/d.py"][0] == shas["add_b"]
    assert set(git(repo, "ls-files").split("\n")) <= set(first_commits)


def test_first_commits_empty_outside_git(tmp_path: Path) -> None:
    """No git repo means every file falls back to HEAD info."""
    assert load_first_commits(tmp_path) == {}


def test_file_first_commit_falls_back_for_untracked_and_outside_files(tmp_path: Path) -> None:
    """Untracked files and files outside the repo get the fallback commit."""
    first_commits = {"tracked.py": ("sha1", "time1")}

    assert get_file_first_commit(tmp_path / "tracked.py", tmp_path, first_commits, UNTRACKED_COMMIT) == (
        "sha1",
        "time1",
    )
    assert get_file_first_commit(tmp_path / "new.py", tmp_path, first_commits, UNTRACKED_COMMIT) == UNTRACKED_COMMIT
    assert get_file_first_commit(Path("/elsewhere/x.py"), tmp_path, first_commits, UNTRACKED_COMMIT) == (
        UNTRACKED_COMMIT
    )


def test_folder_extraction_in_worker_processes_stamps_first_commits(
    history_repo: tuple[Path, dict[str, str]],
) -> None:
    """Extraction runs in a process pool and every entity carries its own file's first commit."""
    repo, shas = history_repo
    (repo / "pkg" / "untracked.py").write_text("def gamma() -> None:\n    pass\n")

    with ProcessPoolExecutor(max_workers=2) as executor:
        entities, relations = extract_folder_code(
            repo / "pkg", repo, load_first_commits(repo), UNTRACKED_COMMIT, executor
        )

    stamps = {entity.name: entity.commit_sha_from for entity in entities if entity.entity_type == "function"}
    assert stamps == {"alpha": shas["add_a"], "beta": shas["add_b"], "gamma": UNTRACKED_COMMIT[0]}
    module_stamps = {entity.name: entity.commit_sha_from for entity in entities if entity.entity_type == "module"}
    assert module_stamps == {"c": shas["add_a"], "b": shas["add_b"], "untracked": UNTRACKED_COMMIT[0]}
    assert all(relation.commit_sha_from for relation in relations)


class RecordingCollection:
    """Stand-in for a Chroma collection that records each add call's size."""

    def __init__(self) -> None:
        """Start with no recorded batches."""
        self.name = "recording"
        self.batch_sizes: list[int] = []
        self.ids: list[str] = []
        self.documents: list[str] = []
        self.metadatas: list[dict] = []
        self.embeddings: list[list[float]] = []
        # Documents the collection had to embed itself, the slow step reuse avoids
        self.embedded_documents: list[str] = []

    def add(
        self,
        ids: list[str],
        documents: list[str],
        metadatas: list[dict],
        embeddings: list[list[float]] | None = None,
    ) -> None:
        """Record one batch.

        Args:
            ids: Entry IDs.
            documents: Searchable text.
            metadatas: Per-entry metadata.
            embeddings: Precomputed vectors; when None the double "embeds" with a vector unique to each entry.
        """
        self.batch_sizes.append(len(ids))
        if embeddings is None:
            self.embedded_documents.extend(documents)
            embeddings = [[float(len(self.ids) + offset)] for offset in range(len(ids))]
        self.ids.extend(ids)
        self.documents.extend(documents)
        self.metadatas.extend(metadatas)
        self.embeddings.extend(embeddings)

    def get(
        self, ids: list[str] | None = None, where: dict | None = None, include: list[str] | None = None
    ) -> dict[str, list]:
        """Look up stored entries by ID or by a `{"key": {"$in": values}}` metadata filter, like Chroma's get.

        Args:
            ids: Entry IDs to look up; None matches every ID.
            where: One-key `$in` metadata filter; None matches every entry.
            include: Extra fields to return; "embeddings" and "metadatas" are honored.

        Returns:
            Matching IDs under "ids", plus the requested fields.
        """
        include = include or []
        positions = [
            position
            for position, entry_id in enumerate(self.ids)
            if (ids is None or entry_id in ids)
            and (
                where is None
                or all(self.metadatas[position].get(key) in condition["$in"] for key, condition in where.items())
            )
        ]
        result: dict[str, list] = {"ids": [self.ids[position] for position in positions]}
        for field in ("embeddings", "metadatas"):
            if field in include:
                result[field] = [getattr(self, field)[position] for position in positions]
        return result


def test_add_in_batches_uses_the_given_batch_size(tmp_path: Path) -> None:
    """Callers size batches from the server limit instead of a fixed 100."""
    (tmp_path / "notes.md").write_text("".join(f"# H{number}\ntext\n" for number in range(250)))
    entities = extract_text_chunks(tmp_path / "notes.md", tmp_path, UNTRACKED_COMMIT)
    collection = RecordingCollection()

    add_in_batches(collection, entities, batch_size=200)  # pyrefly: ignore[bad-argument-type]

    assert collection.batch_sizes == [200, 50]


def test_add_in_batches_skips_entries_already_stored(tmp_path: Path) -> None:
    """A resumed build embeds only what the interrupted one did not, without duplicating stored entries."""
    (tmp_path / "notes.md").write_text("".join(f"# H{number}\ntext\n" for number in range(5)))
    entities = extract_text_chunks(tmp_path / "notes.md", tmp_path, UNTRACKED_COMMIT)
    collection = RecordingCollection()
    add_in_batches(collection, entities[:3], batch_size=2)  # pyrefly: ignore[bad-argument-type]

    add_in_batches(collection, entities, batch_size=2)  # pyrefly: ignore[bad-argument-type]

    # Stored entries are looked up per batch, so a batch that is partly stored adds only its remainder
    assert collection.batch_sizes == [2, 1, 1, 1]
    assert sorted(collection.ids) == sorted(f"{entity.get_id()}:{COMBINED_FACET}" for entity in entities)


def test_entries_record_the_sha256_of_their_document(tmp_path: Path) -> None:
    """The hash lets the next build recognize an unchanged document without comparing text."""
    (tmp_path / "notes.md").write_text("# H1\ntext\n# H2\nmore\n")
    collection = RecordingCollection()

    add_in_batches(collection, extract_text_chunks(tmp_path / "notes.md", tmp_path, UNTRACKED_COMMIT), batch_size=10)  # pyrefly: ignore[bad-argument-type]

    assert [metadata["content_hash"] for metadata in collection.metadatas] == [
        hashlib.sha256(document.encode()).hexdigest() for document in collection.documents
    ]


def test_add_in_batches_copies_live_vectors_for_unchanged_documents(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Only changed or new documents reach the embedding server; unchanged ones keep the live vector."""
    notes = tmp_path / "notes.md"
    notes.write_text("# H1\nold\n# H2\nsame\n# H3\nsame too\n")
    live = RecordingCollection()
    add_in_batches(live, extract_text_chunks(notes, tmp_path, UNTRACKED_COMMIT), batch_size=10)  # pyrefly: ignore[bad-argument-type]
    live_vectors = dict(zip(live.documents, live.embeddings, strict=True))
    notes.write_text("# H1\nnew\n# H2\nsame\n# H3\nsame too\n# H4\nadded\n")
    capsys.readouterr()
    staging = RecordingCollection()

    add_in_batches(staging, extract_text_chunks(notes, tmp_path, UNTRACKED_COMMIT), batch_size=10, live=live)  # pyrefly: ignore[bad-argument-type]

    assert staging.embedded_documents == [document for document in staging.documents if document not in live_vectors]
    assert len(staging.embedded_documents) == 2
    for document, embedding in zip(staging.documents, staging.embeddings, strict=True):
        if document in live_vectors:
            assert embedding == live_vectors[document]
    assert "2 reused, 2 embedded" in capsys.readouterr().out


def test_store_reuses_the_live_collection_only_from_the_same_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A rebuild of unchanged files embeds nothing, but vectors from another model are never copied."""
    (tmp_path / "notes.md").write_text("# H1\ntext\n# H2\nmore\n")
    entities = extract_text_chunks(tmp_path / "notes.md", tmp_path, UNTRACKED_COMMIT)
    embedder = SimpleNamespace(settings=TEST_SETTINGS)
    other_model = collection_metadata(TEST_SETTINGS) | {"embed_model_id": "org/other"}
    staged = f"code{STAGING_SUFFIX}"
    for live_metadata, expected_embedded in ((collection_metadata(TEST_SETTINGS), 0), (other_model, len(entities))):
        client = StagingClient([])
        install_client(monkeypatch, client)
        live = client.create_collection("code", live_metadata, None)
        add_in_batches(live, entities, batch_size=10)  # pyrefly: ignore[bad-argument-type]

        store_in_chromadb("repo-0123abcd", {"code": entities}, embedder)  # pyrefly: ignore[bad-argument-type]

        assert len(client.created[staged].embedded_documents) == expected_embedded


def test_code_search_text_keeps_all_of_the_source(tmp_path: Path) -> None:
    """The embedding server truncates by tokens, so nothing is cut by characters before it."""
    body = "\n".join(f"    value_{number} = {number}" for number in range(200))
    (tmp_path / "long.py").write_text(f"def long_function() -> None:\n{body}\n")

    entities, _ = extract_from_file(tmp_path / "long.py", tmp_path, UNTRACKED_COMMIT)
    (function,) = [entity for entity in entities if entity.name == "long_function"]

    assert "value_199 = 199" in function.to_searchable_text()


def test_split_documents_separate_the_docstring_from_the_body() -> None:
    """The docstring and body are embedded apart, and the body no longer repeats the docstring."""
    documents = split_documents(
        "function",
        "alpha",
        "def alpha() -> int",
        "Count apples.",
        'def alpha() -> int:\n    """Count apples."""\n    return 1',
    )

    assert documents == {
        DOCSTRING_FACET: "function: alpha\nsignature: def alpha() -> int\ndescription: Count apples.",
        BODY_FACET: "function: alpha\nsignature: def alpha() -> int\ncode: def alpha() -> int:\n    return 1",
    }


def test_split_documents_without_docstring_is_body_only() -> None:
    """A function with nothing to describe it gets no empty docstring vector."""
    documents = split_documents("method", "beta", "def beta(self)", None, "def beta(self):\n        return 2")

    assert documents == {BODY_FACET: "method: beta\nsignature: def beta(self)\ncode: def beta(self):\n        return 2"}


def test_split_documents_keep_unparseable_source_whole() -> None:
    """Rust bodies cannot be parsed as Python; they are embedded as written."""
    documents = split_documents("function", "gamma", "fn gamma()", "Doc.", "fn gamma() {}")

    assert documents[BODY_FACET].endswith("code: fn gamma() {}")


def test_functions_are_stored_as_docstring_and_body_entries(tmp_path: Path) -> None:
    """Each function yields one entry per facet, tied together by entity_id; other entities stay whole."""
    (tmp_path / "mod.py").write_text(
        'def documented() -> int:\n    """Count apples."""\n    return 1\n\n\ndef bare() -> int:\n    return 2\n'
    )
    (tmp_path / "notes.md").write_text("# H\ntext\n")
    functions, _ = extract_from_file(tmp_path / "mod.py", tmp_path, UNTRACKED_COMMIT)
    chunks = extract_text_chunks(tmp_path / "notes.md", tmp_path, UNTRACKED_COMMIT)
    collection = RecordingCollection()

    add_in_batches(collection, [*functions, *chunks], batch_size=3)  # pyrefly: ignore[bad-argument-type]

    rows = [(metadata["name"], metadata["facet"]) for metadata in collection.metadatas]
    assert rows == [
        ("documented", DOCSTRING_FACET),
        ("documented", BODY_FACET),
        ("bare", BODY_FACET),
        ("H", COMBINED_FACET),
    ]
    assert collection.batch_sizes == [3, 1]
    assert len(set(collection.ids)) == 4
    entity_ids = [metadata["entity_id"] for metadata in collection.metadatas]
    documented = next(entity for entity in functions if entity.name == "documented")
    assert entity_ids[0] == entity_ids[1] == documented.get_id()
    assert "Count apples." not in collection.documents[1]


def test_best_per_entity_keeps_each_entitys_nearest_entry() -> None:
    """A function matched by both facets appears once, ranked by its better distance."""
    rows = [
        {"entity_id": "a", "facet": BODY_FACET, "distance": 0.4},
        {"entity_id": "b", "facet": BODY_FACET, "distance": 0.2},
        {"entity_id": "a", "facet": DOCSTRING_FACET, "distance": 0.1},
        {"entity_id": "c", "facet": BODY_FACET, "distance": 0.3},
    ]

    kept = best_per_entity(rows, limit=2)

    assert [(row["entity_id"], row["distance"]) for row in kept] == [("a", 0.1), ("b", 0.2)]


class StagingClient:
    """Chroma client double recording the order of collection operations a build performs."""

    def __init__(self, existing: list[str]) -> None:
        """Start with collections from an earlier build.

        Args:
            existing: Names already in the database.
        """
        self.names = list(existing)
        self.events: list[str] = []
        self.created: dict[str, StagingCollection] = {}

    def get_max_batch_size(self) -> int:
        """Report a server batch limit.

        Returns:
            A limit above every test batch.
        """
        return 5000

    def list_collections(self) -> list[SimpleNamespace]:
        """List collections the way Chroma does, as objects with a name.

        Returns:
            One object per collection.
        """
        return [SimpleNamespace(name=name) for name in self.names]

    def create_collection(self, name: str, metadata: dict, embedding_function: object) -> "StagingCollection":
        """Create a collection.

        Args:
            name: Collection name.
            metadata: Collection metadata.
            embedding_function: Embedder the collection uses for documents.

        Returns:
            The new collection.
        """
        self.names.append(name)
        self.events.append(f"create {name}")
        self.created[name] = StagingCollection(self, name, metadata)
        return self.created[name]

    def get_collection(self, name: str, embedding_function: object) -> "StagingCollection":
        """Look up a collection this double created.

        Args:
            name: Collection name.
            embedding_function: Embedder the collection uses for documents.

        Returns:
            The collection.

        Raises:
            NotFoundError: No such collection.
        """
        if name not in self.names or name not in self.created:
            raise chromadb.errors.NotFoundError(name)
        return self.created[name]

    def delete_collection(self, name: str) -> None:
        """Delete a collection.

        Args:
            name: Collection name.

        Raises:
            NotFoundError: No such collection.
        """
        if name not in self.names:
            raise chromadb.errors.NotFoundError(name)
        self.names.remove(name)
        self.events.append(f"delete {name}")


class StagingCollection(RecordingCollection):
    """Collection that can be renamed, as publishing a staged build does."""

    def __init__(self, client: StagingClient, name: str, metadata: dict) -> None:
        """Remember the owning client so renames update its name list.

        Args:
            client: Owning client double.
            name: Collection name.
            metadata: Collection metadata.
        """
        super().__init__()
        self.client = client
        self.name = name
        self.metadata = metadata

    def modify(self, name: str) -> None:
        """Rename.

        Args:
            name: New name.
        """
        self.client.names[self.client.names.index(self.name)] = name
        self.client.events.append(f"rename {self.name} -> {name}")
        self.name = name


def test_store_builds_aside_then_swaps_and_drops_stale_collections(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Readers see the old collection until the new one is fully embedded; removed collections do not linger."""
    client = StagingClient(["code", "removed"])
    used_databases = install_client(monkeypatch, client)
    (tmp_path / "notes.md").write_text("# H\ntext\n")
    entities = extract_text_chunks(tmp_path / "notes.md", tmp_path, UNTRACKED_COMMIT)
    embedder = SimpleNamespace(settings=TEST_SETTINGS)

    store_in_chromadb("repo-0123abcd", {"code": entities}, embedder)  # pyrefly: ignore[bad-argument-type]

    staged = f"code{STAGING_SUFFIX}"
    assert used_databases == ["repo-0123abcd"]
    assert client.events == [f"create {staged}", "delete code", f"rename {staged} -> code", "delete removed"]
    assert client.names == ["code"]


def test_resumed_store_finishes_the_interrupted_staging(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """--resume keeps the leftover staging of the same model and embeds only the entries it lacks."""
    staged = f"code{STAGING_SUFFIX}"
    client = StagingClient(["code"])
    install_client(monkeypatch, client)
    (tmp_path / "notes.md").write_text("# H1\ntext\n# H2\ntext\n# H3\ntext\n")
    entities = extract_text_chunks(tmp_path / "notes.md", tmp_path, UNTRACKED_COMMIT)
    leftover = client.create_collection(staged, collection_metadata(TEST_SETTINGS), None)
    add_in_batches(leftover, entities[:1], batch_size=10)  # pyrefly: ignore[bad-argument-type]
    client.events.clear()
    embedder = SimpleNamespace(settings=TEST_SETTINGS)

    store_in_chromadb("repo-0123abcd", {"code": entities}, embedder, resume=True)  # pyrefly: ignore[bad-argument-type]

    assert client.events == ["delete code", f"rename {staged} -> code"]
    assert leftover.batch_sizes == [1, 2]
    assert len(set(leftover.ids)) == len(leftover.ids) == len(entities)


def install_client(monkeypatch: pytest.MonkeyPatch, client: StagingClient) -> list[str]:
    """Make store_in_chromadb talk to a client double.

    Args:
        monkeypatch: Patches build_index_temporal.chroma_client for this test.
        client: Client double to hand out.

    Returns:
        The databases asked for, appended to as the build connects.
    """
    used_databases: list[str] = []

    @contextlib.contextmanager
    def fake_chroma_client(database: str, settings: object) -> Iterator[StagingClient]:
        """Hand out the client double, recording the database asked for.

        Args:
            database: Database the build writes to.
            settings: Ignored.

        Yields:
            The client double.
        """
        used_databases.append(database)
        yield client

    monkeypatch.setattr(build_index_temporal, "chroma_client", fake_chroma_client)
    return used_databases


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
    chunk = TextChunk("Short", 4, ["line"] * 400)

    assert MAX_CHUNK_LINES == 400
    assert split_long_chunk(chunk) == [chunk]


def test_long_chunk_splits_into_numbered_parts_with_real_lines() -> None:
    """Parts keep real line numbers so results point at the right place."""
    lines = [f"line {number}" for number in range(130)]

    parts = split_long_chunk(TextChunk("Long", 10, lines), max_lines=60)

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

    markdown_chunks = extract_text_chunks(docs / "guide.md", tmp_path, UNTRACKED_COMMIT)
    file_chunks = extract_text_chunks(docs / "config.toml", tmp_path, UNTRACKED_COMMIT)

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

    (chunk,) = extract_text_chunks(tmp_path / "notes.md", tmp_path, UNTRACKED_COMMIT)
    searchable = chunk.to_searchable_text()

    assert "notes.md" in searchable
    assert "Wiring" in searchable
    assert "connect the relay" in searchable


def test_oversized_and_binary_files_are_skipped(tmp_path: Path) -> None:
    """Huge or non-UTF-8 files would bloat or break the embedding step."""
    (tmp_path / "big.txt").write_text("x" * 200_001)
    (tmp_path / "blob.json").write_bytes(b"\xff\xfe\x00bad")

    assert extract_text_chunks(tmp_path / "big.txt", tmp_path, UNTRACKED_COMMIT) == []
    assert extract_text_chunks(tmp_path / "blob.json", tmp_path, UNTRACKED_COMMIT) == []


FRUIT_SOURCE = '''"""Count fruit."""


class Basket:
    def count(self) -> int:
        return 1


def outer() -> int:
    def inner() -> int:
        return 2

    return inner()
'''

# The entities table as it was before package levels and generated docstrings
LEGACY_ENTITIES_TABLE = """
CREATE TABLE entities (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    entity_type TEXT NOT NULL CHECK (entity_type IN ('module', 'class', 'method', 'function', 'attribute')),
    qualified_name TEXT NOT NULL,
    file_path TEXT NOT NULL,
    line_start INTEGER NOT NULL,
    line_end INTEGER,
    signature TEXT,
    docstring TEXT,
    parent_id TEXT REFERENCES entities(id),
    valid_from TEXT NOT NULL,
    valid_until TEXT,
    commit_sha_from TEXT,
    commit_sha_until TEXT,
    indexed_at TEXT NOT NULL,
    decorators TEXT,
    is_async INTEGER DEFAULT 0,
    is_property INTEGER DEFAULT 0
);
"""


@pytest.fixture
def package_root(tmp_path: Path) -> Path:
    """Package tree with a documented package and module, an empty subpackage, and paths the index skips.

    Args:
        tmp_path: pytest temporary directory.

    Returns:
        Root directory holding `pkg/`.
    """
    package = tmp_path / "pkg"
    (package / "sub").mkdir(parents=True)
    (package / "__pycache__").mkdir()
    (package / "__init__.py").write_text('"""Fruit tools."""\n')
    (package / "fruit.py").write_text(FRUIT_SOURCE)
    (package / "sub" / "__init__.py").write_text("")
    (package / "sub" / "seeds.py").write_text("def sow() -> None:\n    pass\n")
    (package / "_private.py").write_text("def hidden() -> None:\n    pass\n")
    (package / "__pycache__" / "cached.py").write_text("def stale() -> None:\n    pass\n")
    return tmp_path


def extract_tree(root: Path) -> dict[str, CodeEntity]:
    """Extract every indexed Python file under root and link the levels, as a build does.

    Args:
        root: Repository root.

    Returns:
        Entities by qualified name.
    """
    entities = [
        entity
        for python_file in find_files(root, frozenset({".py"}))
        for entity in extract_from_file(python_file, root, UNTRACKED_COMMIT)[0]
    ]
    link_parents(entities)
    return {entity.qualified_name: entity for entity in entities}


def ancestry(entities: dict[str, CodeEntity], qualified_name: str) -> list[str]:
    """Follow parent_id links from one entity to the top.

    Args:
        entities: Entities by qualified name.
        qualified_name: Where the walk starts.

    Returns:
        Qualified names from the entity up to its outermost ancestor.
    """
    by_id = {entity.get_id(): entity for entity in entities.values()}
    chain = [entities[qualified_name]]
    while chain[-1].parent_id:
        chain.append(by_id[chain[-1].parent_id])
    return [entity.qualified_name for entity in chain]


def index_database(index_dir: Path) -> sqlite3.Connection:
    """Open a fresh index database next to a copy of the real schema.

    Args:
        index_dir: Directory standing in for `.harness/code-index`.

    Returns:
        Connection with the schema applied.
    """
    shutil.copy(SCRIPTS / "schema.sql", index_dir / "schema.sql")
    return init_database(index_dir / "code_graph.db")


def test_find_files_keeps_package_inits_but_skips_private_paths(package_root: Path) -> None:
    """`__init__.py` carries the package docstring; other underscore paths stay out."""
    found = [path.relative_to(package_root).as_posix() for path in find_files(package_root, frozenset({".py"}))]

    assert found == ["pkg/__init__.py", "pkg/fruit.py", "pkg/sub/__init__.py", "pkg/sub/seeds.py"]


def test_find_files_drops_exclude_patterns_matched_from_the_repo_root(tmp_path: Path) -> None:
    """exclude_patterns name repo-relative paths, so a pattern anchored at the repo root works inside a collection."""
    folder = tmp_path / "pkg"
    (folder / "build").mkdir(parents=True)
    for relative_path in ("keep.py", "drop.py", "build/generated.py"):
        (folder / relative_path).write_text("")

    found = find_files(folder, frozenset({".py"}), ["**/build/**", "pkg/drop.py"], tmp_path)

    assert [path.relative_to(folder).as_posix() for path in found] == ["keep.py"]


def test_matches_pattern_tolerates_paths_outside_the_root(tmp_path: Path) -> None:
    """A CLI source_dir may sit outside the repo; its files are matched by their absolute path instead of crashing."""
    outside = tmp_path / "elsewhere" / "test_tool.py"

    assert matches_pattern(outside, ["**/test_*.py"], tmp_path / "repo")
    assert not matches_pattern(outside, ["tests/**"], tmp_path / "repo")


def test_config_moves_test_globs_from_extraction_to_embedding() -> None:
    """Tests stay in the graph for callers and impact; only their vectors are dropped."""
    config = load_config()

    assert set(DEFAULT_EMBED_EXCLUDE) <= set(config["embed_exclude"])
    assert not set(DEFAULT_EMBED_EXCLUDE) & set(config["exclude_patterns"])
    # Matched from the repo root, a dot-folder glob would drop every file of a repo indexed under `.config/`
    assert "**/.*/**" not in config["exclude_patterns"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("compute_sum", "compute_sum compute sum"),
        ("pkg.parseHTTPResponse", "pkg parsehttpresponse parse http response"),
        ("def f(x: int) -> str", "def f x int str"),
        ("Version2Parser", "version2parser version 2 parser"),
    ],
)
def test_identifier_terms_keep_each_identifier_and_its_lowercased_parts(text: str, expected: str) -> None:
    """A query for `sum` must find `compute_sum`, and a query for `compute_sum` must rank it above `sum` alone."""
    assert identifier_terms(text) == expected


def test_entity_terms_are_rebuilt_and_searchable_by_name_signature_and_docstring(tmp_path: Path) -> None:
    """BM25 needs one row per embedded entity; a second build replaces the rows instead of doubling them."""
    conn = index_database(tmp_path)
    entity = CodeEntity(
        name="computeSum",
        entity_type="function",
        qualified_name="pkg.math_tools.computeSum",
        file_path=str(tmp_path / "pkg" / "math_tools.py"),
        line_start=1,
        line_end=2,
        signature="def computeSum(values: list[int]) -> int",
        docstring=None,
        parent_id=None,
        decorators=[],
        generated_docstring="Add the numbers.",
    )

    store_entity_terms(conn, [entity])
    store_entity_terms(conn, [entity])

    for query in ("sum", "math_tools", "values", "numbers"):
        matched = conn.execute(
            "SELECT entity_id FROM entity_terms WHERE entity_terms MATCH ? ORDER BY bm25(entity_terms)", (query,)
        ).fetchall()
        assert matched == [(entity.get_id(),)], query


def test_build_keeps_tests_in_the_graph_but_out_of_chroma_and_the_terms_index(
    package_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`callers` and `impact` still see tests; search does not, and excluded files are not extracted at all."""
    (package_root / "tests").mkdir()
    (package_root / "tests" / "test_fruit.py").write_text('def test_count() -> None:\n    """Count."""\n')
    (package_root / "pkg" / "build").mkdir()
    (package_root / "pkg" / "build" / "generated.py").write_text("def generated() -> None:\n    pass\n")
    index_dir = package_root / ".index"
    index_dir.mkdir()
    shutil.copy(SCRIPTS / "schema.sql", index_dir / "schema.sql")
    embedded: dict[str, list[CodeEntity]] = {}
    monkeypatch.setattr(build_index_temporal, "embedding_function", lambda: SimpleNamespace(settings=TEST_SETTINGS))
    monkeypatch.setattr(
        build_index_temporal,
        "store_in_chromadb",
        lambda database, entities_by_collection, embedder, resume: embedded.update(entities_by_collection),
    )

    for _ in range(2):
        build_index_temporal.build_index(
            {"code": package_root},
            index_dir,
            package_root,
            exclude_patterns=["**/build/**"],
            embed_exclude=["tests/**"],
        )

    with contextlib.closing(sqlite3.connect(index_dir / "code_graph.db")) as conn:
        graph_names = {row[0] for row in conn.execute("SELECT qualified_name FROM entities")}
        term_rows = conn.execute(
            "SELECT entities.qualified_name FROM entity_terms JOIN entities ON entities.id = entity_terms.entity_id"
        ).fetchall()
    embedded_names = {entity.qualified_name for entity in embedded["code"]}
    term_names = [row[0] for row in term_rows]
    assert "tests.test_fruit.test_count" in graph_names
    assert "tests.test_fruit.test_count" not in embedded_names | set(term_names)
    assert not any("generated" in name for name in graph_names)
    assert {"pkg", "pkg.fruit", "pkg.fruit.outer"} <= set(term_names)
    # An undescribed package has no Chroma entry, so it has no terms either
    assert "pkg.sub" in embedded_names
    assert "pkg.sub" not in term_names
    assert len(term_names) == len(set(term_names))


def test_packages_and_modules_are_entities_with_their_docstrings(package_root: Path) -> None:
    """Each `__init__.py` is its package and each other file its module, named without `__init__`."""
    entities = extract_tree(package_root)

    levels = {
        name: entity.entity_type for name, entity in entities.items() if entity.entity_type in {"package", "module"}
    }
    assert levels == {"pkg": "package", "pkg.fruit": "module", "pkg.sub": "package", "pkg.sub.seeds": "module"}
    assert entities["pkg"].docstring == "Fruit tools."
    assert entities["pkg.fruit"].docstring == "Count fruit."
    assert entities["pkg.sub"].docstring is None


def test_parent_chain_runs_method_class_module_package(package_root: Path) -> None:
    """Every entity points at what encloses it, up through nested packages."""
    entities = extract_tree(package_root)

    assert ancestry(entities, "pkg.fruit.Basket.count") == [
        "pkg.fruit.Basket.count",
        "pkg.fruit.Basket",
        "pkg.fruit",
        "pkg",
    ]
    assert ancestry(entities, "pkg.sub.seeds.sow") == ["pkg.sub.seeds.sow", "pkg.sub.seeds", "pkg.sub", "pkg"]
    assert ancestry(entities, "pkg.fruit.inner") == ["pkg.fruit.inner", "pkg.fruit.outer", "pkg.fruit", "pkg"]


def test_methods_without_a_parent_link_to_their_class_by_name() -> None:
    """Rust extraction leaves parent_id empty, so methods are matched to classes by qualified name."""
    common = {"file_path": "lib.rs", "line_end": None, "signature": None, "docstring": None, "decorators": []}
    widget = CodeEntity(
        name="Widget", entity_type="class", qualified_name="crate.Widget", line_start=1, parent_id=None, **common
    )
    draw = CodeEntity(
        name="draw", entity_type="method", qualified_name="crate.Widget.draw", line_start=2, parent_id=None, **common
    )

    link_parents([widget, draw])

    assert draw.parent_id == widget.get_id()


def test_module_and_package_entries_hold_only_their_docstring(package_root: Path) -> None:
    """A module's code is already indexed per definition, so its own entry is its docstring alone."""
    entities = extract_tree(package_root)
    collection = RecordingCollection()

    add_in_batches(collection, list(entities.values()), batch_size=100)  # pyrefly: ignore[bad-argument-type]

    container_rows = [
        (metadata["qualified_name"], metadata["facet"], metadata["level"], document)
        for metadata, document in zip(collection.metadatas, collection.documents, strict=True)
        if metadata["type"] in {"package", "module"}
    ]
    assert container_rows == [
        ("pkg", DOCSTRING_FACET, "package", "package: pkg\ndescription: Fruit tools."),
        ("pkg.fruit", DOCSTRING_FACET, "module", "module: pkg.fruit\ndescription: Count fruit."),
    ]
    count_metadata = next(metadata for metadata in collection.metadatas if metadata["name"] == "count")
    assert count_metadata["parent_id"] == entities["pkg.fruit.Basket"].get_id()
    assert count_metadata["level"] == "method"


def test_text_chunks_have_no_level(tmp_path: Path) -> None:
    """Levels describe code nesting; a markdown section sits outside it."""
    (tmp_path / "notes.md").write_text("# H\ntext\n")
    collection = RecordingCollection()

    add_in_batches(collection, extract_text_chunks(tmp_path / "notes.md", tmp_path, UNTRACKED_COMMIT), batch_size=10)  # pyrefly: ignore[bad-argument-type]

    assert "level" not in collection.metadatas[0]
    assert collection.metadatas[0]["parent_id"] == ""


def test_generated_docstring_gets_its_own_facet_and_leaves_the_body_alone(package_root: Path) -> None:
    """Generated text is marked apart from author text, and the body entry is the same as without it."""
    entities = extract_tree(package_root)
    outer = entities["pkg.fruit.outer"]
    body_before = outer.search_documents()[BODY_FACET]
    outer.generated_docstring = "Return two."
    entities["pkg.sub.seeds"].generated_docstring = "Plant seeds."
    entities["pkg.fruit.Basket"].generated_docstring = "Hold fruit."

    assert outer.search_documents() == {
        GENERATED_DOCSTRING_FACET: "function: outer\nsignature: def outer() -> int\ndescription: Return two.",
        BODY_FACET: body_before,
    }
    assert entities["pkg.sub.seeds"].search_documents() == {
        GENERATED_DOCSTRING_FACET: "module: pkg.sub.seeds\ndescription: Plant seeds."
    }
    basket_documents = entities["pkg.fruit.Basket"].search_documents()
    assert basket_documents[COMBINED_FACET] == entities["pkg.fruit.Basket"].to_searchable_text()
    assert (
        basket_documents[GENERATED_DOCSTRING_FACET]
        == "class: Basket\nsignature: class Basket\ndescription: Hold fruit."
    )


def test_author_docstring_wins_over_a_generated_one(package_root: Path) -> None:
    """A generated docstring only fills a gap; it never shadows what the author wrote."""
    fruit = extract_tree(package_root)["pkg.fruit"]
    fruit.generated_docstring = "Something else."

    assert fruit.search_documents() == {DOCSTRING_FACET: "module: pkg.fruit\ndescription: Count fruit."}


def test_split_documents_take_a_generated_docstring_without_stripping_the_body() -> None:
    """The body holds no generated text to strip, so it is embedded as written."""
    source = "def beta(self):\n        return 2"

    documents = split_documents("method", "beta", "def beta(self)", "Return two.", source, GENERATED_DOCSTRING_FACET)

    assert documents == {
        GENERATED_DOCSTRING_FACET: "method: beta\nsignature: def beta(self)\ndescription: Return two.",
        BODY_FACET: f"method: beta\nsignature: def beta(self)\ncode: {source}",
    }


def test_generated_docstrings_attach_only_to_undocumented_unchanged_sources(package_root: Path, tmp_path: Path) -> None:
    """A docstring generated for older source would describe code that no longer exists."""
    entities = extract_tree(package_root)
    index_dir = tmp_path / "index"
    index_dir.mkdir()
    conn = index_database(index_dir)
    rows = [
        (entities["pkg.fruit.outer"], entities["pkg.fruit.outer"].get_source_hash(), "Return two."),
        (entities["pkg.fruit.Basket"], "stale-hash", "Hold fruit."),
        (entities["pkg.fruit"], entities["pkg.fruit"].get_source_hash(), "Ignored."),
    ]
    conn.executemany(
        "INSERT INTO generated_docstrings (entity_id, kind, source_hash, docstring, model, created_at) "
        "VALUES (?, ?, ?, ?, 'model', 'now')",
        [(entity.get_id(), entity.entity_type, source_hash, docstring) for entity, source_hash, docstring in rows],
    )

    attach_generated_docstrings(conn, list(entities.values()))

    assert entities["pkg.fruit.outer"].generated_docstring == "Return two."
    assert entities["pkg.fruit.Basket"].generated_docstring is None
    assert entities["pkg.fruit"].generated_docstring is None


def test_build_rebuilds_a_legacy_entities_table_and_keeps_fix_history(package_root: Path, tmp_path: Path) -> None:
    """Entities are re-extracted every build, so the old layout is dropped; fix attempts are history and stay."""
    index_dir = tmp_path / "index"
    index_dir.mkdir()
    shutil.copy(SCRIPTS / "schema.sql", index_dir / "schema.sql")
    db_path = index_dir / "code_graph.db"
    with contextlib.closing(sqlite3.connect(db_path)) as legacy:
        legacy.executescript(LEGACY_ENTITIES_TABLE)
    with contextlib.closing(init_database(db_path)) as unchanged:
        unchanged.execute(
            "INSERT INTO fix_attempts (package, error_type, fix_action, attempted_at) VALUES ('p', 'e', 'f', 'now')"
        )
        unchanged.commit()
        with pytest.raises(sqlite3.DatabaseError):  # Missing column or the CHECK, whichever SQLite meets first
            store_entities(unchanged, [extract_tree(package_root)["pkg"]])

    conn = init_database(db_path, rebuild_entities=True)
    store_entities(conn, list(extract_tree(package_root).values()))

    assert conn.execute("SELECT COUNT(*) FROM entities WHERE entity_type = 'package'").fetchone() == (2,)
    assert conn.execute("SELECT COUNT(*) FROM fix_attempts").fetchone() == (1,)


def test_resolve_collections_prefers_cli_then_config_then_layout(tmp_path: Path) -> None:
    """Build and docgen must see the same folders, or their entity IDs would not match."""
    (tmp_path / "src" / "mypkg").mkdir(parents=True)

    assert resolve_collections(tmp_path, None) == {DEFAULT_COLLECTION: tmp_path / "src" / "mypkg"}
    assert resolve_collections(tmp_path, str(tmp_path / "src")) == {DEFAULT_COLLECTION: tmp_path / "src"}
    write_pyproject(tmp_path, '[tool.code-index.collections]\ncode = "src"\n')
    assert resolve_collections(tmp_path, None) == {"code": tmp_path / "src"}
