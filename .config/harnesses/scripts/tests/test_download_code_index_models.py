"""Tests for download_code_index_models: which pinned models and files are fetched before the services start."""

import pytest
from download_code_index_models import WEIGHTS_DEFAULT, model_files, pinned_models, present_files


def test_pinned_models_lists_the_embedder_then_the_reranker() -> None:
    """Both services' models are fetched, each at its pinned revision."""
    values = {
        "EMBED_MODEL_ID": "org/embed",
        "EMBED_MODEL_REVISION": "abc",
        "RERANK_MODEL_ID": "org/rerank",
        "RERANK_MODEL_REVISION": "def",
    }

    assert pinned_models(values) == [("org/embed", "abc"), ("org/rerank", "def")]


def test_pinned_models_skips_an_unset_reranker() -> None:
    """The reranker is optional, so a settings file without it fetches the embedder alone."""
    assert pinned_models({"EMBED_MODEL_ID": "org/embed", "EMBED_MODEL_REVISION": "abc"}) == [("org/embed", "abc")]


@pytest.mark.parametrize("prefix", ["EMBED", "RERANK"])
def test_pinned_models_refuses_a_model_without_a_revision(prefix: str) -> None:
    """A branch name could move, so a model id with no pinned revision stops the download."""
    values = {"EMBED_MODEL_ID": "org/embed", "EMBED_MODEL_REVISION": "abc", f"{prefix}_MODEL_ID": "org/model"}
    values.pop(f"{prefix}_MODEL_REVISION", None)

    with pytest.raises(ValueError, match=f"{prefix}_MODEL_REVISION"):
        pinned_models(values)


def test_model_files_uses_the_cpu_weights_unless_told_otherwise() -> None:
    """CPU images load the ONNX export; a GPU image names its weights in MODEL_WEIGHTS."""
    assert WEIGHTS_DEFAULT in model_files({})
    assert "model.safetensors" in model_files({"MODEL_WEIGHTS": "model.safetensors"})
    assert WEIGHTS_DEFAULT not in model_files({"MODEL_WEIGHTS": "model.safetensors"})
    assert "tokenizer.json" in model_files({})


def test_present_files_skips_what_the_repo_lacks() -> None:
    """A reranker has no pooling config, so only files the repo holds are fetched, in the order asked."""
    wanted = ["config.json", "1_Pooling/config.json", "onnx/model.onnx"]
    repo_files = ["onnx/model.onnx", "README.md", "config.json"]

    assert present_files(wanted, repo_files) == ["config.json", "onnx/model.onnx"]
