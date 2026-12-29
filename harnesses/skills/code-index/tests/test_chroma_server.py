"""Tests for chroma_server: TEI embedding client and Chroma indexing against local fakes."""

import hashlib
import json
import socket
import subprocess
import sys
import threading
from collections.abc import Iterator
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import chroma_server  # noqa: E402
import chromadb.errors  # noqa: E402
from chroma_server import (  # noqa: E402
    STAGING_SUFFIX,
    TEI_MAX_CLIENT_BATCH,
    TEI_MAX_REQUEST_CHARS,
    EmbeddingSettings,
    ModelMismatchError,
    ServiceUnavailableError,
    TeiEmbeddingFunction,
    build_lock,
    check_collection_model,
    chroma_client,
    collection_metadata,
    embed_texts,
    embedding_function,
    ensure_database,
    load_settings,
    publish_collection,
    repo_database,
    rerank,
    staging_collection,
)

MODEL_ID = "org/model"
MODEL_REVISION = "0123abcd"
# A stalled fake request outlasts SHORT_READ_TIMEOUT by far, so the client always times out first
STALL_SECONDS = 5.0
SHORT_READ_TIMEOUT = httpx.Timeout(5.0, read=0.2)


def unused_port() -> int:
    """Find a localhost port nothing listens on, so connections to it are refused.

    Returns:
        A port that was free at the time of the call.
    """
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


# Distinct prefixes per role; tests swap in the ports of their fakes with dataclasses.replace
SETTINGS = EmbeddingSettings(
    model_id=MODEL_ID,
    model_revision=MODEL_REVISION,
    query_prefix="query: ",
    document_prefix="passage: ",
    embed_port=0,
    chroma_port=0,
    max_tokens=8192,
)


class FakeTei:
    """TEI stand-in on a real socket: answers /info and /embed and records every /embed payload."""

    def __init__(
        self, model_id: str = MODEL_ID, model_sha: str = MODEL_REVISION, slow_above: int | None = None
    ) -> None:
        """Start serving on a free localhost port in a background thread.

        Args:
            model_id: Model the fake reports on /info.
            model_sha: Revision the fake reports on /info.
            slow_above: Requests with more inputs than this stall past the test's read timeout; None never stalls.
        """
        self.payloads: list[dict] = []
        self.stop_stalling = threading.Event()
        fake = self

        class Handler(BaseHTTPRequestHandler):
            """HTTP handler that serves the fake TEI endpoints."""

            def do_GET(self) -> None:  # noqa: N802 - name fixed by BaseHTTPRequestHandler
                """Answer /info like TEI."""
                self.reply({"model_id": model_id, "model_sha": model_sha})

            def do_POST(self) -> None:  # noqa: N802 - name fixed by BaseHTTPRequestHandler
                """Embed each input as [its length, 1.0]; rerank scores each text by its length, best first like TEI."""
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.payloads.append(payload)
                if self.path == "/rerank":
                    ranked = sorted(enumerate(payload["texts"]), key=lambda pair: len(pair[1]), reverse=True)
                    self.reply([{"index": index, "score": float(len(text))} for index, text in ranked])
                    return
                if slow_above is not None and len(payload["inputs"]) > slow_above:
                    # Like TEI grinding through an oversized batch on CPU; the client gives up first
                    fake.stop_stalling.wait(timeout=STALL_SECONDS)
                    return
                self.reply([[float(len(text)), 1.0] for text in payload["inputs"]])

            def reply(self, body: object) -> None:
                """Send a JSON 200.

                Args:
                    body: JSON-serializable response.
                """
                encoded = json.dumps(body).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(encoded)))
                self.end_headers()
                self.wfile.write(encoded)

            def log_message(self, format: str, *args: object) -> None:  # noqa: A002 - parent's parameter name
                """Keep test output quiet.

                Args:
                    format: Ignored.
                    *args: Ignored.
                """

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        """Stop serving."""
        self.stop_stalling.set()
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def fake_tei() -> Iterator[FakeTei]:
    """Serve a matching fake TEI for one test.

    Yields:
        The running fake.
    """
    fake = FakeTei()
    yield fake
    fake.close()


def test_settings_come_from_the_file_with_environment_overrides(tmp_path: Path) -> None:
    """The env file is the source of truth; a same-named environment variable wins; quotes keep trailing spaces."""
    env_file = tmp_path / "embedding.env"
    env_file.write_text(
        "# comment\n"
        f"EMBED_MODEL_ID={MODEL_ID}\n"
        f"EMBED_MODEL_REVISION={MODEL_REVISION}\n"
        'EMBED_QUERY_PREFIX="query: "\n'
        "EMBED_DOCUMENT_PREFIX=\n"
        "EMBED_MAX_TOKENS=8192\n"
        "EMBED_PORT=8766\n"
        "CHROMA_PORT=8765\n"
        "EMBED_GATE_SIMILARITY=0.65\n"
    )

    settings = load_settings(env_file, {"CHROMA_PORT": "9999"})

    assert settings == EmbeddingSettings(MODEL_ID, MODEL_REVISION, "query: ", "", 8766, 9999, 8192, 0.65)


def test_collections_configured_before_the_gate_threshold_still_load() -> None:
    """Stored collection configs predate gate_similarity, so rebuilding from one must not require it."""
    stored_config = {
        "model_id": MODEL_ID,
        "model_revision": MODEL_REVISION,
        "query_prefix": "",
        "document_prefix": "",
        "embed_port": 8766,
        "chroma_port": 8765,
        "max_tokens": 8192,
    }

    assert TeiEmbeddingFunction.build_from_config(stored_config).settings.gate_similarity == 0.70


def test_reranker_settings_are_optional(tmp_path: Path) -> None:
    """Without RERANK_PORT search runs without the reranker; the gate score has a default until calibrated."""
    env_file = tmp_path / "embedding.env"
    required = "EMBED_MODEL_ID=m\nEMBED_MODEL_REVISION=r\nEMBED_PORT=8766\nCHROMA_PORT=8765\n"
    env_file.write_text(required)
    unset = load_settings(env_file, {})
    env_file.write_text(f"{required}RERANK_PORT=8767\nRERANK_GATE_SCORE=0.4\n")
    configured = load_settings(env_file, {})

    assert (unset.rerank_port, unset.rerank_gate_score) == (None, 0.5)
    assert (configured.rerank_port, configured.rerank_gate_score) == (8767, 0.4)


def test_rerank_returns_scores_in_document_order(fake_tei: FakeTei) -> None:
    """TEI answers best first by index; callers need one score per document as sent."""
    scores = rerank("query", ["aaa", "a", "aa"], replace(SETTINGS, rerank_port=fake_tei.port))

    assert scores == [3.0, 1.0, 2.0]
    assert fake_tei.payloads == [
        {"query": "query", "texts": ["aaa", "a", "aa"], "truncate": True, "raw_scores": False, "return_text": False}
    ]


def test_rerank_sends_batches_tei_accepts(fake_tei: FakeTei) -> None:
    """The reranker enforces the same client batch size; order survives the split."""
    documents: list[str] = ["x" * length for length in range(TEI_MAX_CLIENT_BATCH + 2)]

    scores = rerank("query", documents, replace(SETTINGS, rerank_port=fake_tei.port))

    assert [len(payload["texts"]) for payload in fake_tei.payloads] == [TEI_MAX_CLIENT_BATCH, 2]
    assert scores == [float(length) for length in range(len(documents))]


@pytest.mark.parametrize("configured", [False, True])
def test_rerank_unconfigured_or_down_is_unavailable(configured: bool) -> None:
    """Both cases raise the error search falls back on, naming what to fix."""
    settings = replace(SETTINGS, rerank_port=unused_port()) if configured else SETTINGS

    with pytest.raises(ServiceUnavailableError, match="code-index-up" if configured else "RERANK_PORT"):
        rerank("query", ["a"], settings)


def test_rerank_of_no_documents_makes_no_request() -> None:
    """An empty pool needs no scores, even with the service down."""
    assert rerank("query", [], replace(SETTINGS, rerank_port=unused_port())) == []


def test_missing_model_names_the_settings_file(tmp_path: Path) -> None:
    """An unset model is a setup step the user has not done yet; point them at the file to edit."""
    env_file = tmp_path / "embedding.env"
    env_file.write_text("EMBED_MODEL_ID=\nEMBED_MODEL_REVISION=\nEMBED_PORT=8766\nCHROMA_PORT=8765\n")

    with pytest.raises(ValueError, match=str(env_file)):
        load_settings(env_file, {})


def test_documents_and_queries_get_their_own_prefix(fake_tei: FakeTei) -> None:
    """Instruction-tuned models need the role prefix on every input; TEI normalizes and truncates."""
    embedder = embedding_function(replace(SETTINGS, embed_port=fake_tei.port))

    document_vectors = embedder(["abc"])
    query_vectors = embedder.embed_query(["abc"])

    assert [payload["inputs"] for payload in fake_tei.payloads] == [["passage: abc"], ["query: abc"]]
    assert all(payload["normalize"] and payload["truncate"] for payload in fake_tei.payloads)
    assert [list(vector) for vector in document_vectors] == [[float(len("passage: abc")), 1.0]]
    assert [list(vector) for vector in query_vectors] == [[float(len("query: abc")), 1.0]]


def test_inputs_are_sent_in_batches_tei_accepts(fake_tei: FakeTei) -> None:
    """TEI rejects requests above --max-client-batch-size; order survives the split."""
    embedder = embedding_function(replace(SETTINGS, embed_port=fake_tei.port))
    texts: list[str] = ["x" * length for length in range(2 * TEI_MAX_CLIENT_BATCH + 2)]

    vectors = embedder(texts)

    assert [len(payload["inputs"]) for payload in fake_tei.payloads] == [TEI_MAX_CLIENT_BATCH, TEI_MAX_CLIENT_BATCH, 2]
    assert [vector[0] for vector in vectors] == [float(len("passage: ") + length) for length in range(len(texts))]


def test_requests_are_capped_by_characters_too(fake_tei: FakeTei) -> None:
    """A few dozen long inputs take minutes on CPU, so a request also stops at the character budget."""
    half_budget = "x" * (TEI_MAX_REQUEST_CHARS // 2)
    texts = [half_budget] * 5 + ["y" * (TEI_MAX_REQUEST_CHARS + 1), "z"]

    vectors = embed_texts(replace(SETTINGS, embed_port=fake_tei.port), texts)

    # An input longer than the whole budget still goes out, alone
    assert [len(payload["inputs"]) for payload in fake_tei.payloads] == [2, 2, 1, 1, 1]
    assert [vector[0] for vector in vectors] == [float(len(text)) for text in texts]


def test_timed_out_batch_is_split_and_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    """A batch TEI cannot finish in time is halved until the pieces finish; order survives the split."""
    monkeypatch.setattr(chroma_server, "TEI_TIMEOUT", SHORT_READ_TIMEOUT)
    fake = FakeTei(slow_above=2)
    texts = ["a", "bb", "ccc", "dddd", "eeeee"]
    try:
        vectors = embed_texts(replace(SETTINGS, embed_port=fake.port), texts)
    finally:
        fake.close()

    assert [len(payload["inputs"]) for payload in fake.payloads] == [5, 2, 3, 1, 2]
    assert [vector[0] for vector in vectors] == [float(len(text)) for text in texts]


def test_single_input_that_times_out_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    """One input cannot be split further, so the timeout surfaces instead of looping."""
    monkeypatch.setattr(chroma_server, "TEI_TIMEOUT", SHORT_READ_TIMEOUT)
    fake = FakeTei(slow_above=0)
    try:
        with pytest.raises(ServiceUnavailableError, match="make code-index-up"):
            embed_texts(replace(SETTINGS, embed_port=fake.port), ["a", "b"])
    finally:
        fake.close()

    assert [len(payload["inputs"]) for payload in fake.payloads] == [2, 1]


@pytest.mark.parametrize(("model_id", "model_sha"), [("other/model", MODEL_REVISION), (MODEL_ID, "fedcba98")])
def test_server_running_another_model_is_refused(model_id: str, model_sha: str) -> None:
    """Vectors from another model or revision would not compare with the index; restart the services instead."""
    fake = FakeTei(model_id, model_sha)
    try:
        with pytest.raises(ModelMismatchError, match="make code-index-up"):
            embedding_function(replace(SETTINGS, embed_port=fake.port))
    finally:
        fake.close()


def test_unreachable_embedding_server_names_the_make_targets() -> None:
    """No local fallback: the user must start the services."""
    with pytest.raises(ServiceUnavailableError, match="make code-index-up.*make code-index-status"):
        embedding_function(replace(SETTINGS, embed_port=unused_port()))


def test_unreachable_chroma_names_the_make_targets() -> None:
    """A stopped Chroma fails with the same instructions instead of a bare connection error."""
    with (
        pytest.raises(ServiceUnavailableError, match="make code-index-up.*make code-index-status"),
        chroma_client("any-db", replace(SETTINGS, chroma_port=unused_port())),
    ):
        pass


def test_database_is_named_after_the_repo_root(tmp_path: Path) -> None:
    """Any folder inside a repo maps to one database; a nested repo gets its own."""
    repo = tmp_path / "outer"
    nested = repo / "third-party" / "inner"
    nested.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(repo)], check=True)  # noqa: S603, S607 - fixed argv, git from PATH
    subprocess.run(["git", "init", "-q", str(nested)], check=True)  # noqa: S603, S607 - fixed argv, git from PATH
    (repo / "src").mkdir()

    outer_hash = hashlib.sha256(str(repo.resolve()).encode()).hexdigest()[:8]
    nested_hash = hashlib.sha256(str(nested.resolve()).encode()).hexdigest()[:8]
    assert repo_database(repo / "src") == f"outer-{outer_hash}"
    assert repo_database(nested) == f"inner-{nested_hash}"


class FakeAdmin:
    """Admin client holding a set of database names."""

    def __init__(self, existing: set[str]) -> None:
        """Start with some databases.

        Args:
            existing: Database names that already exist.
        """
        self.databases = set(existing)
        self.created: list[str] = []

    def get_database(self, name: str) -> dict:
        """Look a database up like Chroma does.

        Args:
            name: Database name.

        Returns:
            A minimal database record.

        Raises:
            NotFoundError: The database does not exist.
        """
        if name not in self.databases:
            raise chromadb.errors.NotFoundError(f"Database {name} not found")
        return {"name": name}

    def create_database(self, name: str) -> None:
        """Create a database.

        Args:
            name: Database name.
        """
        self.databases.add(name)
        self.created.append(name)


def test_missing_database_is_created_once() -> None:
    """First use in a repo creates its database; later uses find it."""
    admin = FakeAdmin({"existing"})

    ensure_database(admin, "existing")  # pyrefly: ignore[bad-argument-type]
    ensure_database(admin, "new")  # pyrefly: ignore[bad-argument-type]

    assert admin.created == ["new"]


class FakeCollection:
    """Collection with a name and metadata; rename goes through modify() like Chroma's."""

    def __init__(self, client: "FakeClient", name: str, metadata: dict | None) -> None:
        """Register in the owning client.

        Args:
            client: Client whose name table tracks this collection.
            name: Collection name.
            metadata: Collection metadata.
        """
        self.client = client
        self.name = name
        self.metadata = metadata

    def modify(self, name: str) -> None:
        """Rename, failing like Chroma when the target name is taken.

        Args:
            name: New name.

        Raises:
            UniqueConstraintError: Another collection already has the name.
        """
        if name in self.client.collections:
            raise chromadb.errors.UniqueConstraintError(f"Collection {name} already exists")
        del self.client.collections[self.name]
        self.name = name
        self.client.collections[name] = self


class FakeClient:
    """Chroma client over an in-memory name table."""

    def __init__(self) -> None:
        """Start empty."""
        self.collections: dict[str, FakeCollection] = {}

    def create_collection(
        self, name: str, metadata: dict | None = None, embedding_function: object = None
    ) -> FakeCollection:
        """Create a collection.

        Args:
            name: Collection name.
            metadata: Collection metadata.
            embedding_function: Ignored.

        Returns:
            The new collection.

        Raises:
            UniqueConstraintError: The name is taken.
        """
        if name in self.collections:
            raise chromadb.errors.UniqueConstraintError(f"Collection {name} already exists")
        self.collections[name] = FakeCollection(self, name, metadata)
        return self.collections[name]

    def get_collection(self, name: str, embedding_function: object = None) -> FakeCollection:
        """Look up a collection.

        Args:
            name: Collection name.
            embedding_function: Ignored.

        Returns:
            The collection.

        Raises:
            NotFoundError: No such collection.
        """
        if name not in self.collections:
            raise chromadb.errors.NotFoundError(f"Collection {name} does not exist")
        return self.collections[name]

    def delete_collection(self, name: str) -> None:
        """Delete a collection.

        Args:
            name: Collection name.

        Raises:
            NotFoundError: No such collection.
        """
        if name not in self.collections:
            raise chromadb.errors.NotFoundError(f"Collection {name} does not exist")
        del self.collections[name]


def test_staging_replaces_a_leftover_and_publish_swaps_it_in() -> None:
    """Readers keep the old collection until the new one is complete, then see only the new one."""
    client = FakeClient()
    old = client.create_collection("code")
    client.create_collection(f"code{STAGING_SUFFIX}", {"from": "crashed build"})

    staging = staging_collection(client, "code", {"from": "this build"}, None)  # pyrefly: ignore[bad-argument-type]
    assert client.collections["code"] is old
    assert client.collections[f"code{STAGING_SUFFIX}"].metadata == {"from": "this build"}

    publish_collection(client, staging, "code")  # pyrefly: ignore[bad-argument-type]

    assert client.collections == {"code": staging}


def test_publish_without_an_old_collection_just_renames() -> None:
    """A first build has nothing to delete."""
    client = FakeClient()
    staging = staging_collection(client, "code", {}, None)  # pyrefly: ignore[bad-argument-type]

    publish_collection(client, staging, "code")  # pyrefly: ignore[bad-argument-type]

    assert list(client.collections) == ["code"]


def test_resume_keeps_a_staging_from_the_same_model() -> None:
    """An interrupted build's vectors are still valid when the model is unchanged, so resuming reuses them."""
    client = FakeClient()
    embedder = SimpleNamespace(settings=SETTINGS)
    metadata = collection_metadata(SETTINGS) | {"description": "this build"}
    leftover = client.create_collection(f"code{STAGING_SUFFIX}", metadata | {"description": "crashed build"})

    staging = staging_collection(client, "code", metadata, embedder, resume=True)  # pyrefly: ignore[bad-argument-type]

    assert staging is leftover


@pytest.mark.parametrize("resume", [True, False])
def test_staging_from_another_model_is_replaced(resume: bool) -> None:
    """Vectors from another model cannot be mixed in; without --resume any leftover is discarded."""
    client = FakeClient()
    embedder = SimpleNamespace(settings=SETTINGS)
    metadata = collection_metadata(SETTINGS)
    leftover_metadata = metadata | ({"embed_model_revision": "other"} if resume else {})
    leftover = client.create_collection(f"code{STAGING_SUFFIX}", leftover_metadata)

    staging = staging_collection(client, "code", metadata, embedder, resume=resume)  # pyrefly: ignore[bad-argument-type]

    assert staging is not leftover
    assert client.collections[f"code{STAGING_SUFFIX}"].metadata == metadata


def test_collection_built_with_the_configured_model_passes() -> None:
    """Metadata written at build time matches the same settings at query time."""
    settings = SETTINGS
    collection = FakeCollection(FakeClient(), "code", collection_metadata(settings) | {"description": "x"})

    check_collection_model(collection, settings)  # pyrefly: ignore[bad-argument-type]


@pytest.mark.parametrize(
    "changed", [{"embed_model_id": "other"}, {"embed_model_revision": "other"}, {"query_prefix": "q"}, None]
)
def test_collection_from_another_model_must_be_rebuilt(changed: dict | None) -> None:
    """A model, revision, or prefix change (or an index from before metadata existed) needs a rebuild."""
    settings = SETTINGS
    metadata = None if changed is None else collection_metadata(settings) | changed
    collection = FakeCollection(FakeClient(), "code", metadata)

    with pytest.raises(ModelMismatchError, match="rebuild"):
        check_collection_model(collection, settings)  # pyrefly: ignore[bad-argument-type]


def test_second_build_waits_for_the_first(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Two builds of one repo would race on the staging collections; the second waits, saying why."""
    second_entered = threading.Event()

    def second_build() -> None:
        """Take the lock from another thread, as a second build would."""
        with build_lock(tmp_path):
            second_entered.set()

    with build_lock(tmp_path):
        waiter = threading.Thread(target=second_build)
        waiter.start()
        assert not second_entered.wait(timeout=0.5)
    waiter.join(timeout=5)

    assert second_entered.is_set()
    assert "waiting" in capsys.readouterr().out
