#!/usr/bin/env python3
"""Download the code-index models into the TEI cache, with a progress bar per file, before the services start.

TEI downloads a missing model itself on first start, but silently: `make code-index-status` only says "not answering"
until a ~600 MB download finishes. Fetching the same pinned files first, into the same Hugging Face cache layout the
containers mount at /data, shows the progress and lets TEI start from the cache.

Usage: download_code_index_models.py [--cache-dir DIR] [--env FILE]
"""

import argparse
import sys
from collections.abc import Mapping
from pathlib import Path

# chroma_server lives with the code-index skill; import it from there rather than copying it
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "skills" / "code-index" / "scripts"))

from chroma_server import SETTINGS_PATH, parse_env_file  # noqa: E402 - resolved via the sys.path entry above

# TEI's CPU images load the ONNX export; GPU images load model.safetensors (set MODEL_WEIGHTS in embedding.env)
WEIGHTS_DEFAULT = "onnx/model.onnx"
# What TEI reads besides the weights: model and tokenizer config, and the pooling choice of sentence-transformers models
SHARED_FILES = (
    "config.json",
    "config_sentence_transformers.json",
    "tokenizer.json",
    "tokenizer_config.json",
    "special_tokens_map.json",
    "1_Pooling/config.json",
)
DEFAULT_CACHE = Path.home() / ".cache" / "code-index" / "tei"


def pinned_models(values: Mapping[str, str]) -> list[tuple[str, str]]:
    """List the embedder and (when configured) the reranker with their pinned revisions.

    Args:
        values: embedding.env as parsed.

    Returns:
        `(model id, revision)` for each model to fetch, embedder first.

    Raises:
        ValueError: A model id is set without a revision; a branch could move under it.
    """
    models = []
    for prefix in ("EMBED", "RERANK"):
        model_id = values.get(f"{prefix}_MODEL_ID")
        if not model_id:
            continue
        revision = values.get(f"{prefix}_MODEL_REVISION")
        if not revision:
            raise ValueError(f"Set {prefix}_MODEL_REVISION to a commit SHA for {model_id}")
        models.append((model_id, revision))
    return models


def model_files(values: Mapping[str, str]) -> list[str]:  # style:allow  tested on its own: weights choice
    """Name the files TEI loads from a model repo.

    Args:
        values: embedding.env as parsed; MODEL_WEIGHTS overrides the weights file.

    Returns:
        Repo paths to fetch; a path the repo lacks is skipped by the download.
    """
    return [*SHARED_FILES, values.get("MODEL_WEIGHTS") or WEIGHTS_DEFAULT]


def present_files(wanted: list[str], repo_files: list[str]) -> list[str]:
    """Keep the wanted files the repo holds; a reranker, for one, has no pooling config.

    Args:
        wanted: Repo paths TEI may load, in fetch order.
        repo_files: Every path in the repo at the pinned revision.

    Returns:
        The wanted paths present in the repo, in the order asked.
    """
    available = set(repo_files)
    return [path for path in wanted if path in available]


def main() -> int:
    """Fetch every pinned model into the cache, printing a byte progress bar per file.

    Returns:
        0 when every model is in the cache.
    """
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE, help="Mounted at /data in the TEI units")
    parser.add_argument("--env", type=Path, default=SETTINGS_PATH, help="Settings file with the model pins")
    args = parser.parse_args()

    # Imported here so the helpers above stay importable without the hub client
    from huggingface_hub import hf_hub_download, list_repo_files
    from tqdm import tqdm

    values = parse_env_file(args.env)
    for model_id, revision in pinned_models(values):
        print(f"{model_id} @ {revision[:12]}", flush=True)
        for filename in present_files(model_files(values), list_repo_files(model_id, revision=revision)):
            # Plain tqdm, not the hub's own bar class, which hides itself off a terminal or when hub bars are off
            hf_hub_download(model_id, filename, revision=revision, cache_dir=args.cache_dir, tqdm_class=tqdm)
        print(f"  ready in {args.cache_dir}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
