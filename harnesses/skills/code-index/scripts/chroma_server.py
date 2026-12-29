"""Clients for the shared code-index services: Chroma for vectors, Text Embeddings Inference (TEI) for embeddings.

Every build and query on this machine talks to the two Docker services in ~/.config/harnesses/services/code-index, so
concurrent agent sessions share one loaded model and one store. There is no local fallback: vectors from another
runtime do not compare with TEI's, even for the same model.
"""

import contextlib
import fcntl
import hashlib
import os
import subprocess
import sys
from collections.abc import Iterator, Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

try:
    import chromadb
    import chromadb.errors
    import httpx
    from chromadb.api import AdminAPI, ClientAPI
    from chromadb.api.models.Collection import Collection
    from chromadb.api.types import Documents, EmbeddingFunction, Embeddings, Space
    from chromadb.config import Settings
    from chromadb.utils.embedding_functions import register_embedding_function
except ImportError:
    print("chromadb-client not installed. Add conda-pypi::chromadb-client to the conda env.")
    sys.exit(1)

HOST = "127.0.0.1"
SETTINGS_PATH = Path.home() / ".config" / "harnesses" / "services" / "code-index" / "embedding.env"
SERVICES_HINT = (
    "start the code-index services with `make code-index-up` in the dotfiles repo; check them with "
    "`make code-index-status`"
)
# TEI's --max-client-batch-size in services/code-index/code-index-embed.container.in; larger requests are rejected
TEI_MAX_CLIENT_BATCH = 64
# 64 long inputs can outlast the read timeout on CPU; capping characters keeps each request's work bounded too
TEI_MAX_REQUEST_CHARS = 64_000
# A full batch of maximum-length inputs takes minutes on CPU; only the connect step should fail fast
TEI_TIMEOUT = httpx.Timeout(10.0, read=600.0)
# Reranking runs inside the gate, so a stalled server must not hold it for minutes; search falls back instead
RERANK_TIMEOUT = httpx.Timeout(10.0, read=60.0)
# Builds write here first and rename on success, so readers never see a half-built collection
STAGING_SUFFIX = ".staging"
REQUIRED_SETTINGS = ("EMBED_MODEL_ID", "EMBED_MODEL_REVISION", "EMBED_PORT", "CHROMA_PORT")
# The model the index used before TEI; eval_embeddings.py imports it as the baseline it compares candidates against
EMBEDDING_MODEL = "all-MiniLM-L6-v2"


class ServiceUnavailableError(RuntimeError):
    """Chroma or the embedding server does not answer."""


class ModelMismatchError(RuntimeError):
    """The embedding server or an index was built for a different model than the settings name."""


@dataclass(frozen=True)
class EmbeddingSettings:
    """The services' configuration as the client sees it."""

    model_id: str
    model_revision: str
    query_prefix: str
    document_prefix: str
    embed_port: int
    chroma_port: int
    max_tokens: int
    # Defaulted because collection configs stored before the gate existed rebuild settings without it
    gate_similarity: float = 0.70
    # Optional service: without a port, search keeps the propagated order
    rerank_port: int | None = None
    # TEI's default sigmoid puts rerank scores in 0..1; 0.5 stands until the gold set calibrates it
    rerank_gate_score: float = 0.5


def parse_env_file(env_path: Path) -> dict[str, str]:
    """Read KEY=VALUE lines the way docker compose does for the values this file holds.

    Args:
        env_path: The env file.

    Returns:
        Values by key; a value wrapped in matching quotes loses them, so a prefix can keep a trailing space.
    """
    values: dict[str, str] = {}
    for line in env_path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key.strip()] = value
    return values


def load_settings(env_path: Path = SETTINGS_PATH, environ: Mapping[str, str] = os.environ) -> EmbeddingSettings:
    """Load the service settings shared with docker compose.

    Args:
        env_path: embedding.env, the single source of truth for both services.
        environ: Variables of the same name override the file.

    Returns:
        The merged settings.

    Raises:
        ValueError: The file is missing, or it leaves the model, revision, or a port unset.
    """
    if not env_path.is_file():
        raise ValueError(f"Code-index settings not found: {env_path}")
    values = parse_env_file(env_path)
    values.update({key: environ[key] for key in values.keys() | set(REQUIRED_SETTINGS) if key in environ})
    missing = [key for key in REQUIRED_SETTINGS if not values.get(key)]
    if missing:
        raise ValueError(f"Set {', '.join(missing)} in {env_path}")
    return EmbeddingSettings(
        model_id=values["EMBED_MODEL_ID"],
        model_revision=values["EMBED_MODEL_REVISION"],
        query_prefix=values.get("EMBED_QUERY_PREFIX", ""),
        document_prefix=values.get("EMBED_DOCUMENT_PREFIX", ""),
        embed_port=int(values["EMBED_PORT"]),
        chroma_port=int(values["CHROMA_PORT"]),
        max_tokens=int(values.get("EMBED_MAX_TOKENS") or 8192),
        gate_similarity=float(values.get("EMBED_GATE_SIMILARITY") or 0.70),
        rerank_port=int(values["RERANK_PORT"]) if values.get("RERANK_PORT") else None,
        rerank_gate_score=float(values.get("RERANK_GATE_SCORE") or 0.5),
    )


def check_embedding_server(settings: EmbeddingSettings) -> None:
    """Confirm TEI serves the model and revision the settings name.

    Args:
        settings: Expected model.

    Raises:
        ServiceUnavailableError: TEI does not answer.
        ModelMismatchError: TEI serves another model or revision.
    """
    try:
        response = httpx.get(f"http://{HOST}:{settings.embed_port}/info", timeout=TEI_TIMEOUT)
        response.raise_for_status()
    except httpx.HTTPError as error:
        raise ServiceUnavailableError(
            f"Embedding server on port {settings.embed_port}: {error}; {SERVICES_HINT}"
        ) from error
    info = response.json()
    served = (info.get("model_id"), info.get("model_sha"))
    if served != (settings.model_id, settings.model_revision):
        raise ModelMismatchError(
            f"Embedding server runs {served[0]}@{served[1]}, settings name {settings.model_id}@"
            f"{settings.model_revision}; restart the services with `make code-index-up`"
        )


def embed_texts(settings: EmbeddingSettings, texts: list[str]) -> list[list[float]]:
    """Embed texts on TEI, normalized and truncated to the model's window.

    Args:
        settings: Port of the embedding server.
        texts: Inputs with their role prefix already applied.

    Returns:
        One vector per text, in order.

    Raises:
        ServiceUnavailableError: TEI does not answer or rejects the request, or one input alone times out.
    """
    vectors: list[list[float]] = []
    pending = request_batches(texts)
    while pending:
        batch = pending.pop(0)
        try:
            response = httpx.post(
                f"http://{HOST}:{settings.embed_port}/embed",
                json={"inputs": batch, "normalize": True, "truncate": True},
                timeout=TEI_TIMEOUT,
            )
            response.raise_for_status()
        except httpx.ReadTimeout as error:
            if len(batch) == 1:
                raise ServiceUnavailableError(
                    f"Embedding server on port {settings.embed_port} timed out on a single input: {error}; "
                    f"{SERVICES_HINT}"
                ) from error
            # Halves go back to the front so vectors stay in input order
            middle = len(batch) // 2
            pending[0:0] = [batch[:middle], batch[middle:]]
            continue
        except httpx.HTTPError as error:
            raise ServiceUnavailableError(
                f"Embedding server on port {settings.embed_port}: {error}; {SERVICES_HINT}"
            ) from error
        vectors.extend(response.json())
    return vectors


def reranker_port(settings: EmbeddingSettings) -> int:
    """Name the rerank server's port, refusing early when none is configured.

    Args:
        settings: Loaded service settings.

    Returns:
        RERANK_PORT.

    Raises:
        ServiceUnavailableError: No RERANK_PORT is set.
    """
    if settings.rerank_port is None:
        raise ServiceUnavailableError(f"No reranker configured: set RERANK_PORT in {SETTINGS_PATH}")
    return settings.rerank_port


def rerank(query: str, documents: list[str], settings: EmbeddingSettings | None = None) -> list[float]:
    """Score each document's relevance to the query with the cross-encoder on the rerank TEI service.

    Args:
        query: Search query, with the draft signature already joined when there is one.
        documents: Texts to score.
        settings: Port of the rerank server; loaded from embedding.env when None.

    Returns:
        One score per document, in document order; TEI's sigmoid puts them in 0..1.

    Raises:
        ServiceUnavailableError: No RERANK_PORT is set, or the server does not answer or rejects the request.
    """
    if not documents:
        return []
    settings = settings or load_settings()
    port = reranker_port(settings)
    scores: list[float] = []
    for batch in request_batches(documents):
        try:
            response = httpx.post(
                f"http://{HOST}:{port}/rerank",
                json={"query": query, "texts": batch, "truncate": True, "raw_scores": False, "return_text": False},
                timeout=RERANK_TIMEOUT,
            )
            response.raise_for_status()
        except httpx.HTTPError as error:
            raise ServiceUnavailableError(f"Reranker on port {port}: {error}; {SERVICES_HINT}") from error
        # TEI answers best first; callers need the scores in the order the documents were sent
        score_by_index = {ranked["index"]: ranked["score"] for ranked in response.json()}
        scores.extend(score_by_index[index] for index in range(len(batch)))
    return scores


def request_batches(texts: list[str]) -> list[list[str]]:
    """Group texts into consecutive requests within TEI's input count and the character budget.

    Args:
        texts: Inputs in order.

    Returns:
        Consecutive groups; an input longer than the budget travels alone rather than being dropped.
    """
    batches: list[list[str]] = []
    batch_chars = 0
    for text in texts:
        if not batches or len(batches[-1]) == TEI_MAX_CLIENT_BATCH or batch_chars + len(text) > TEI_MAX_REQUEST_CHARS:
            batches.append([])
            batch_chars = 0
        batches[-1].append(text)
        batch_chars += len(text)
    return batches


@register_embedding_function
class TeiEmbeddingFunction(EmbeddingFunction[Documents]):
    """Chroma embedding function backed by the shared TEI server, with a prefix per role."""

    def __init__(self, settings: EmbeddingSettings) -> None:
        """Hold the settings; construction makes no request, so Chroma can rebuild it from a collection's config.

        Args:
            settings: Server port and the role prefixes.
        """
        self.settings = settings

    def __call__(self, input: Documents) -> Embeddings:  # noqa: A002 - Chroma calls this with input=
        """Embed documents for storage.

        Args:
            input: Document texts.

        Returns:
            One vector per document.
        """
        return embed_texts(self.settings, [f"{self.settings.document_prefix}{text}" for text in input])  # pyrefly: ignore[bad-return]

    def embed_query(self, input: Documents) -> Embeddings:  # noqa: A002 - Chroma calls this with input=
        """Embed search queries, which instruction-tuned models expect with their own prefix.

        Args:
            input: Query texts.

        Returns:
            One vector per query.
        """
        return embed_texts(self.settings, [f"{self.settings.query_prefix}{text}" for text in input])  # pyrefly: ignore[bad-return]

    @staticmethod
    def name() -> str:
        """Identify this function in a collection's stored configuration.

        Returns:
            The registry name.
        """
        return "code-index-tei"

    def get_config(self) -> dict[str, Any]:
        """Serialize for Chroma's collection configuration.

        Returns:
            The settings as a plain dict.
        """
        return asdict(self.settings)

    @staticmethod
    def build_from_config(config: dict[str, Any]) -> "TeiEmbeddingFunction":
        """Rebuild from a collection's stored configuration.

        Args:
            config: Output of get_config.

        Returns:
            An embedding function with those settings.
        """
        return TeiEmbeddingFunction(EmbeddingSettings(**config))

    def default_space(self) -> Space:
        """Pick the distance for new collections.

        Returns:
            Cosine: vectors are normalized, and callers read 1 - distance as similarity.
        """
        return "cosine"


def embedding_function(settings: EmbeddingSettings | None = None) -> TeiEmbeddingFunction:
    """Build the embedding function every build and query must share, after checking the server's model.

    Args:
        settings: Service settings; loaded from embedding.env when None.

    Returns:
        A TEI-backed embedding function.
    """
    settings = settings or load_settings()
    check_embedding_server(settings)
    return TeiEmbeddingFunction(settings)


def collection_metadata(settings: EmbeddingSettings) -> dict[str, str]:  # style:allow - shared by builds and query
    """Record what produced a collection's vectors, so a query can refuse an index from another model.

    Args:
        settings: Settings the build embeds with.

    Returns:
        Collection metadata naming the model, revision, and prefixes.
    """
    return {
        "embed_model_id": settings.model_id,
        "embed_model_revision": settings.model_revision,
        "query_prefix": settings.query_prefix,
        "document_prefix": settings.document_prefix,
    }


def check_collection_model(collection: Collection, settings: EmbeddingSettings) -> None:
    """Refuse to query vectors that the configured model did not produce.

    Args:
        collection: Collection about to be queried.
        settings: Settings the query embeds with.

    Raises:
        ModelMismatchError: The collection was built with another model, revision, or prefix.
    """
    stored = collection.metadata or {}
    expected = collection_metadata(settings)
    if any(stored.get(key) != value for key, value in expected.items()):
        built_with = f"{stored.get('embed_model_id')}@{stored.get('embed_model_revision')}"
        raise ModelMismatchError(
            f"Collection {collection.name!r} was built with {built_with}, settings name "
            f"{settings.model_id}@{settings.model_revision}; rebuild the index"
        )


def repo_database(project_root: Path) -> str:
    """Name the Chroma database for the repo containing project_root.

    Args:
        project_root: Any folder in the repo; outside git, the folder itself is the root.

    Returns:
        `<repo dir name>-<first 8 hex of sha256(absolute repo root)>`, so two checkouts with one name stay apart.
    """
    toplevel = subprocess.run(  # noqa: S603 - fixed argv; the folder is our own index location
        ["git", "-C", str(project_root), "rev-parse", "--show-toplevel"],  # noqa: S607 - git from PATH
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    repo_root = Path(toplevel or project_root).resolve()
    return f"{repo_root.name}-{hashlib.sha256(str(repo_root).encode()).hexdigest()[:8]}"


def ensure_database(admin: AdminAPI, name: str) -> None:
    """Create a database on first use; a concurrent creator winning the race is fine.

    Args:
        admin: Admin client for the default tenant.
        name: Database name.
    """
    try:
        admin.get_database(name)
    except chromadb.errors.NotFoundError:
        with contextlib.suppress(chromadb.errors.UniqueConstraintError):
            admin.create_database(name)


@contextlib.contextmanager
def chroma_client(database: str, settings: EmbeddingSettings | None = None) -> Iterator[ClientAPI]:
    """Connect to the shared Chroma server, in this database, for the duration of the with-block.

    Args:
        database: Database to use; created if missing.
        settings: Service settings; loaded from embedding.env when None.

    Returns:
        A context manager yielding an HTTP client.

    Raises:
        ServiceUnavailableError: Chroma does not answer.
    """
    settings = settings or load_settings()
    client_settings = Settings(
        chroma_api_impl="chromadb.api.fastapi.FastAPI",
        chroma_server_host=HOST,
        chroma_server_http_port=settings.chroma_port,
        anonymized_telemetry=False,
    )
    try:
        # The constructor contacts the server, so it doubles as the reachability check
        client = chromadb.HttpClient(host=HOST, port=settings.chroma_port, settings=client_settings)
        ensure_database(chromadb.AdminClient(client_settings), database)
    except (ValueError, httpx.TransportError) as error:
        raise ServiceUnavailableError(f"Chroma on port {settings.chroma_port}: {error}; {SERVICES_HINT}") from error
    client.set_database(database)
    yield client


def staging_collection(
    client: ClientAPI, name: str, metadata: dict[str, str], embedder: TeiEmbeddingFunction, resume: bool = False
) -> Collection:
    """Create the collection a build fills before publish_collection swaps it in.

    Args:
        client: Client in the target database.
        name: Final collection name.
        metadata: Metadata for the new collection.
        embedder: Embeds the documents added to it.
        resume: Keep a leftover staging collection whose model metadata matches embedder's settings.

    Returns:
        The collection named `<name>.staging`: the kept leftover when resuming, otherwise a new empty one that
        replaces any leftover from a crashed build.
    """
    staging_name = f"{name}{STAGING_SUFFIX}"
    if resume:
        # A missing or other-model leftover falls through to a fresh collection; mixed-model vectors would not compare
        with contextlib.suppress(ValueError, chromadb.errors.NotFoundError, ModelMismatchError):
            leftover = client.get_collection(
                name=staging_name,
                embedding_function=embedder,  # pyrefly: ignore[bad-argument-type]
            )
            check_collection_model(leftover, embedder.settings)
            return leftover
    with contextlib.suppress(ValueError, chromadb.errors.NotFoundError):
        client.delete_collection(staging_name)
    return client.create_collection(
        name=staging_name,
        metadata=metadata,
        # chromadb types EmbeddingFunction as invariant, so a Documents-only function is rejected
        embedding_function=embedder,  # pyrefly: ignore[bad-argument-type]
    )


def publish_collection(client: ClientAPI, staging: Collection, name: str) -> None:
    """Replace the live collection with a fully built staging one.

    Args:
        client: Client in the target database.
        staging: Collection from staging_collection, fully populated.
        name: Final collection name.
    """
    with contextlib.suppress(ValueError, chromadb.errors.NotFoundError):
        client.delete_collection(name)
    staging.modify(name=name)


@contextlib.contextmanager
def build_lock(index_dir: Path) -> Iterator[None]:
    """Serialize builds of one repo, which would otherwise race on its staging collections and graph.

    Args:
        index_dir: The repo's .harness/code-index; holds the lock file.

    Returns:
        A context manager holding the lock; a second build waits, saying why.
    """
    index_dir.mkdir(parents=True, exist_ok=True)
    lock_path = index_dir / ".build.lock"
    with lock_path.open("w", encoding="utf-8") as lock_file:
        try:
            fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print(f"Another build of this repo holds {lock_path}; waiting for it to finish...", flush=True)
            fcntl.flock(lock_file, fcntl.LOCK_EX)
        yield
