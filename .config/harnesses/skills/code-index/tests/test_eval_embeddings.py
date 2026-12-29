"""Tests for eval_embeddings: corpus loading, query building, and model evaluation."""

import re
import subprocess
import sys
import zlib
from pathlib import Path

import numpy as np
import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from build_index_temporal import BODY_FACET, DOCSTRING_FACET, split_documents  # noqa: E402
from eval_embeddings import (  # noqa: E402
    VARIANTS,
    ModelSpec,
    Query,
    build_commit_queries,
    build_test_queries,
    evaluate_model,
    extract_functions,
    load_corpus,
    read_commit_changes,
    reciprocal_rank_fusion,
    sample_queries,
    score_rankings,
    strip_docstring,
)

# Wide enough that the few words in the fixture rarely share a hash bucket
FAKE_DIMS = 256
WORD = re.compile(r"[a-z]+")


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


def commit_all(repo: Path, message: str) -> None:
    """Stage everything and commit.

    Args:
        repo: Repository directory.
        message: Commit message.
    """
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", message)


class FakeTokenizer:
    """Counts whitespace-separated words as tokens."""

    def __call__(self, texts: list[str], add_special_tokens: bool, truncation: bool) -> dict[str, list[list[str]]]:
        """Tokenize like a Hugging Face tokenizer, minus the vocabulary.

        Args:
            texts: Texts to split.
            add_special_tokens: Ignored.
            truncation: Ignored.

        Returns:
            `input_ids` holding one word list per text.
        """
        return {"input_ids": [text.split() for text in texts]}


class FakeModel:
    """Hashed bag-of-words embedder, so evaluation runs without downloading a model."""

    max_seq_length = 40

    def __init__(self) -> None:
        """Attach the fake tokenizer where sentence-transformers keeps its own."""
        self.tokenizer = FakeTokenizer()

    def get_sentence_embedding_dimension(self) -> int:
        """Report the vector width.

        Returns:
            FAKE_DIMS.
        """
        return FAKE_DIMS

    def encode(
        self,
        sentences: list[str],
        batch_size: int,
        normalize_embeddings: bool,
        convert_to_numpy: bool,
        show_progress_bar: bool,
    ) -> np.ndarray:
        """Embed each text as normalized hashed word counts.

        Args:
            sentences: Texts to embed.
            batch_size: Ignored.
            normalize_embeddings: Ignored; output is always unit length.
            convert_to_numpy: Ignored.
            show_progress_bar: Ignored.

        Returns:
            (len(sentences), FAKE_DIMS) array.
        """
        vectors = np.zeros((len(sentences), FAKE_DIMS), dtype=np.float32)
        for row, sentence in enumerate(sentences):
            for word in WORD.findall(sentence.lower()):
                vectors[row, zlib.crc32(word.encode()) % FAKE_DIMS] += 1.0
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        return vectors / np.where(norms == 0, 1.0, norms)


@pytest.fixture
def sample_repo(tmp_path: Path) -> Path:
    """Repo with a two-function package, one later commit editing alpha, and a test for beta.

    Args:
        tmp_path: pytest temporary directory.

    Returns:
        Repo root.
    """
    git(tmp_path, "init", "-q")
    package = tmp_path / "pkg"
    package.mkdir()
    (package / "mod.py").write_text(
        "def alpha_round(value: float) -> int:\n"
        '    """Round a measurement to the nearest whole unit."""\n'
        "    return int(value)\n"
        "\n"
        "\n"
        "def beta_total(items: list[int]) -> int:\n"
        "    return sum(items)\n"
    )
    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "test_mod.py").write_text(
        "from pkg.mod import beta_total\n\n\ndef test_beta_total_sums() -> None:\n    assert beta_total([1, 2]) == 3\n"
    )
    commit_all(tmp_path, "add package")
    (package / "mod.py").write_text((package / "mod.py").read_text().replace("int(value)", "round(value)"))
    commit_all(tmp_path, "Fix rounding of halves")
    return tmp_path


def test_strip_docstring_removes_a_multiline_docstring_and_keeps_the_body() -> None:
    """The docstring task is meaningless if any of the answer text survives in the document."""
    code = 'def alpha() -> int:\n    """First line.\n\n    More detail.\n    """\n    return 1'

    assert strip_docstring(code) == "def alpha() -> int:\n    return 1"


def test_strip_docstring_keeps_a_one_line_definition_header() -> None:
    """A docstring on the def line must not take the def with it."""
    assert strip_docstring('def alpha(): """Doc."""') == "def alpha():"


def test_strip_docstring_handles_an_undedentable_method() -> None:
    """A string literal left of the body defeats dedent; the method must still parse."""
    code = '    def alpha(self) -> str:\n        """Doc."""\n        return """\nflush left\n"""'

    stripped = strip_docstring(code)

    assert "Doc." not in stripped
    assert "flush left" in stripped


def test_strip_docstring_leaves_code_without_docstring_unchanged() -> None:
    """Only the leading string literal is a docstring."""
    assert strip_docstring("def alpha():\n    return 1") == "def alpha():\n    return 1"


def test_extract_functions_keys_methods_by_class() -> None:
    """Methods carry their class in the qualified name so same-named methods stay distinct keys."""
    functions, _ = extract_functions("class Box:\n    def open(self):\n        pass\n", "pkg/box.py")

    assert [function.qualified_name for function in functions] == ["pkg.box.Box.open"]
    assert functions[0].source_code == "def open(self):\n    pass"


def test_load_corpus_strips_only_the_stripped_copy(sample_repo: Path) -> None:
    """The full entity keeps its docstring for the commit and test tasks."""
    corpus = load_corpus(sample_repo, sample_repo / "pkg")

    by_key = {record.key: record for record in corpus}
    alpha = by_key["pkg/mod.py::pkg.mod.alpha_round"]
    assert alpha.entity.docstring == "Round a measurement to the nearest whole unit."
    assert alpha.stripped.docstring is None
    assert "Round a measurement" not in alpha.stripped.source_code
    assert set(by_key) == {"pkg/mod.py::pkg.mod.alpha_round", "pkg/mod.py::pkg.mod.beta_total"}


def test_index_body_entry_is_the_evaluated_stripped_body(sample_repo: Path) -> None:
    """The index embeds the same body text the split layout was measured on."""
    alpha = next(
        record for record in load_corpus(sample_repo, sample_repo / "pkg") if record.key.endswith("alpha_round")
    )
    entity = alpha.entity

    documents = split_documents(entity.entity_type, entity.name, entity.signature, entity.docstring, entity.source_code)

    assert documents[BODY_FACET].endswith(f"code: {alpha.stripped.source_code}")
    assert documents[DOCSTRING_FACET].endswith(f"description: {entity.docstring}")


def test_read_commit_changes_reports_new_side_lines(sample_repo: Path) -> None:
    """The edit commit touched line 3 of mod.py; the add commit is excluded by the modify filter."""
    changes = read_commit_changes(sample_repo, sample_repo / "pkg", max_commits=10)

    assert [(change.subject, change.touched_lines) for change in changes] == [
        ("Fix rounding of halves", {"pkg/mod.py": [3]})
    ]


def test_commit_subject_maps_to_the_touched_function(sample_repo: Path) -> None:
    """Ground truth for a commit is the function enclosing its changed lines."""
    corpus = load_corpus(sample_repo, sample_repo / "pkg")

    queries = build_commit_queries(sample_repo, sample_repo / "pkg", {record.key for record in corpus}, 10)

    assert queries == [Query(text="Fix rounding of halves", relevant=frozenset({"pkg/mod.py::pkg.mod.alpha_round"}))]


def test_commit_queries_skip_process_subjects(sample_repo: Path) -> None:
    """Merge and bump subjects say nothing about the function they touch."""
    mod = sample_repo / "pkg" / "mod.py"
    mod.write_text(mod.read_text().replace("sum(items)", "sum(items, 0)"))
    commit_all(sample_repo, "Bump version")
    corpus = load_corpus(sample_repo, sample_repo / "pkg")

    queries = build_commit_queries(sample_repo, sample_repo / "pkg", {record.key for record in corpus}, 10)

    assert [query.text for query in queries] == ["Fix rounding of halves"]


def test_test_query_targets_the_called_and_named_function(sample_repo: Path) -> None:
    """test_beta_total_sums calls beta_total and is named after it."""
    corpus = load_corpus(sample_repo, sample_repo / "pkg")

    queries = build_test_queries(sample_repo, sample_repo / "tests", corpus)

    assert len(queries) == 1
    assert queries[0].relevant == frozenset({"pkg/mod.py::pkg.mod.beta_total"})
    assert queries[0].text.startswith("def test_beta_total_sums")


def test_test_query_skips_ambiguous_names(sample_repo: Path) -> None:
    """A callee name defined twice in the corpus has no single right answer."""
    (sample_repo / "pkg" / "other.py").write_text("def beta_total() -> int:\n    return 0\n")
    corpus = load_corpus(sample_repo, sample_repo / "pkg")

    assert build_test_queries(sample_repo, sample_repo / "tests", corpus) == []


def test_score_rankings_counts_recall_over_all_relevant_keys() -> None:
    """Recall@5 is the share of relevant keys in the top 5; MRR uses the first hit."""
    keys = [f"key{index}" for index in range(7)]
    scores = np.array([[7, 6, 5, 4, 3, 2, 1], [1, 2, 3, 4, 5, 6, 7]], dtype=np.float32)
    queries = [
        Query(text="first", relevant=frozenset({"key1", "key6"})),
        Query(text="second", relevant=frozenset({"key0"})),
    ]

    metrics = score_rankings(scores, keys, queries)

    # Query 1: key1 at rank 2 (in top 5), key6 at rank 7 -> recall 0.5, RR 0.5
    # Query 2: key0 at rank 7 -> recall 0, RR 1/7
    assert metrics["recall_at_5"] == pytest.approx(0.25)
    assert metrics["mrr"] == pytest.approx(round((0.5 + 1 / 7) / 2, 4))
    assert metrics["queries"] == 2


def test_score_rankings_with_no_queries() -> None:
    """A task with no ground truth reports zeros instead of dividing by zero."""
    assert score_rankings(np.zeros((0, 3)), ["a", "b", "c"], []) == {"recall_at_5": 0.0, "mrr": 0.0, "queries": 0}


def test_score_rankings_at_a_chosen_depth() -> None:
    """The cutoff is a parameter and names its own metric key."""
    keys = [f"key{index}" for index in range(7)]
    scores = np.array([[7, 6, 5, 4, 3, 2, 1]], dtype=np.float32)
    queries = [Query(text="first", relevant=frozenset({"key6"}))]

    metrics = score_rankings(scores, keys, queries, top_k=7)

    assert metrics["recall_at_7"] == pytest.approx(1.0)
    assert "recall_at_5" not in metrics


def test_score_rankings_never_count_an_unranked_key() -> None:
    """A key a layout did not return (-inf) is a miss, not a hit at the bottom of the list."""
    keys = ["ranked", "unranked"]
    scores = np.array([[1.0, -np.inf]])
    queries = [Query(text="first", relevant=frozenset({"unranked"}))]

    metrics = score_rankings(scores, keys, queries, top_k=2)

    assert (metrics["recall_at_2"], metrics["mrr"]) == (0.0, 0.0)


def test_reciprocal_rank_fusion_ignores_absent_entries() -> None:
    """A function missing from one ranking (-inf) gains nothing from it."""
    present = np.array([[0.9, 0.1]])
    missing_second = np.array([[0.5, -np.inf]])

    fused = reciprocal_rank_fusion([present, missing_second])

    assert fused[0, 0] == pytest.approx(2 / 61)
    assert fused[0, 1] == pytest.approx(1 / 62)


def test_sample_queries_is_reproducible() -> None:
    """Reruns with the same seed compare the same queries."""
    queries = [Query(text=str(index), relevant=frozenset({str(index)})) for index in range(50)]

    assert sample_queries(queries, 10, seed=3) == sample_queries(queries, 10, seed=3)
    assert len(sample_queries(queries, 10, seed=3)) == 10
    assert sample_queries(queries, 100, seed=3) == queries


def test_evaluate_model_reports_every_variant_and_task(sample_repo: Path) -> None:
    """End to end with a fake embedder: every variant scores every task with metrics in range."""
    corpus = load_corpus(sample_repo, sample_repo / "pkg")
    tasks = {
        "commit": build_commit_queries(sample_repo, sample_repo / "pkg", {record.key for record in corpus}, 10),
        "docstring": [
            Query(text="Round a measurement to the nearest whole unit.", relevant=frozenset({corpus[0].key}))
        ],
        "test": build_test_queries(sample_repo, sample_repo / "tests", corpus),
    }

    report = evaluate_model(
        FakeModel(),  # pyrefly: ignore[bad-argument-type] - duck-typed stand-in for SentenceTransformer
        ModelSpec(model_id="fake", query_prefix="query: "),
        corpus,
        tasks,
    )

    assert report["dims"] == FAKE_DIMS
    assert set(report["variants"]) == set(VARIANTS)
    for variant_report in report["variants"].values():
        assert set(variant_report["tasks"]) == {"commit", "docstring", "test"}
        assert 0 <= variant_report["untruncated_pct"] <= 100
        assert variant_report["build_s"] >= 0
        assert variant_report["warm_query_ms"] >= 0
        for task_metrics in variant_report["tasks"].values():
            assert 0 <= task_metrics["recall_at_5"] <= 1
            assert task_metrics["queries"] == 1
    # The test query names beta_total; a bag-of-words model must find it first
    assert report["variants"]["combined"]["tasks"]["test"]["mrr"] == 1.0
