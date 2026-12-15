"""Short-lived Chroma server for the code index.

The `chroma` CLI (Rust, installed with cargo) owns the on-disk index; Python only needs the pure-wheel
`chromadb-client`. Each build or query starts its own server and stops it on exit, so no daemon holds the
directory between runs and a full `chromadb` (`PersistentClient`) can open the same folder when the scripts are idle.
"""

import contextlib
import shutil
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

try:
    import chromadb
    from chromadb.config import Settings
    from chromadb.utils.embedding_functions import SentenceTransformerEmbeddingFunction
except ImportError:
    print("chromadb-client not installed. Add chromadb-client and sentence-transformers to the conda env.")
    sys.exit(1)

# The server and client must speak the same API; tag 1.5.9 builds chroma-cli 1.4.4 from the client's commit
CHROMA_GIT_TAG = "1.5.9"
INSTALL_HINT = (
    "chroma CLI not found on PATH. Install with: cargo install --locked "
    f"--git https://github.com/chroma-core/chroma --tag {CHROMA_GIT_TAG} chroma-cli"
)
EMBEDDING_MODEL = "all-MiniLM-L6-v2"
STARTUP_TIMEOUT_SECONDS = 30
SHUTDOWN_TIMEOUT_SECONDS = 10
HOST = "127.0.0.1"


def embedding_function() -> SentenceTransformerEmbeddingFunction:
    """Build the embedding function every build and query must share.

    Returns:
        all-MiniLM-L6-v2 via sentence-transformers: Chroma's default model without the onnxruntime dependency.
    """
    return SentenceTransformerEmbeddingFunction(model_name=EMBEDDING_MODEL)


def free_port() -> int:
    """Ask the OS for an unused localhost port.

    Returns:
        A port number that was free at the time of the call.
    """
    with socket.socket() as probe:
        probe.bind((HOST, 0))
        return probe.getsockname()[1]


def connect_when_ready(server: subprocess.Popen, port: int, log_path: Path) -> chromadb.api.ClientAPI:
    """Connect once the server accepts requests.

    HttpClient contacts the server in its constructor, so the client itself is what gets retried.

    Args:
        server: The running `chroma run` process.
        port: Port the server listens on.
        log_path: Server log, named in errors.

    Returns:
        An HTTP client connected to the server.

    Raises:
        RuntimeError: The server exited or did not answer within STARTUP_TIMEOUT_SECONDS.
    """
    deadline = time.monotonic() + STARTUP_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        if server.poll() is not None:
            raise RuntimeError(f"chroma server exited with {server.returncode}; see {log_path}")
        try:
            return chromadb.HttpClient(host=HOST, port=port, settings=Settings(anonymized_telemetry=False))
        except Exception:  # noqa: BLE001 - startup refusals vary (ValueError, httpx errors); retry until deadline
            time.sleep(0.1)
    raise RuntimeError(f"chroma server not ready after {STARTUP_TIMEOUT_SECONDS}s; see {log_path}")


@contextlib.contextmanager
def chroma_client(persist_dir: Path) -> Iterator[chromadb.api.ClientAPI]:
    """Run a private `chroma run` over persist_dir for the duration of the with-block.

    Args:
        persist_dir: Chroma data directory; created if missing. The server log goes next to it as chroma.log.

    Returns:
        A context manager yielding an HTTP client; the server stops when the block exits.

    Raises:
        RuntimeError: The `chroma` CLI is missing or the server failed to start.
    """
    chroma = shutil.which("chroma")
    if chroma is None:
        raise RuntimeError(INSTALL_HINT)

    persist_dir.mkdir(parents=True, exist_ok=True)
    log_path = persist_dir.parent / "chroma.log"
    port = free_port()
    with log_path.open("w") as log:
        server = subprocess.Popen(  # noqa: S603 - argv is the resolved chroma binary plus our own path and port
            [chroma, "run", "--path", str(persist_dir), "--host", HOST, "--port", str(port)],
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        try:
            yield connect_when_ready(server, port, log_path)
        finally:
            server.terminate()
            try:
                server.wait(timeout=SHUTDOWN_TIMEOUT_SECONDS)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()
