#!/usr/bin/env python3
"""Compare embedding models and document layouts on retrieval tasks mined from a repository.

Ground truth needs no hand labels: commit subjects point at the functions their diffs touched, docstrings point at
their own function (with every docstring stripped from the corpus so the answer is not copied), and tests point at
the function they call and are named after. Search is brute-force cosine over in-memory arrays, so results measure
the embeddings alone and not a vector store. Run one model per process when RSS matters: freed torch memory is not
always returned to the OS.
"""

import argparse
import ast
import dataclasses
import gc
import json
import random
import re
import statistics
import subprocess
import sys
import textwrap
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import psutil
import torch
from build_index_temporal import (
    BODY_FACET,
    COMMIT_LINE_MARKER,
    DOCSTRING_FACET,
    FUNCTION_TYPES,
    CodeEntity,
    CodeExtractor,
    CodeRelation,
    find_files,
    get_git_info,
    split_documents,
    strip_docstring,
)
from chroma_server import EMBEDDING_MODEL
from query_temporal import RRF_K
from sentence_transformers import SentenceTransformer

TOP_K = 5
# Commits touching more functions are refactors whose subject describes none of them in particular
MAX_TOUCHED_FUNCTIONS = 3
MIN_DOCSTRING_CHARS = 20
# Shorter callee names (get, run, add) match inside almost any test name
MIN_CALLEE_NAME_CHARS = 4
WARM_QUERY_SAMPLES = 20
ENCODE_BATCH_SIZE = 32
VARIANTS = ("combined", "split", "fused")
HUNK_HEADER = re.compile(r"@@ -\S+ \+(\d+)(?:,(\d+))? @@")
# Subjects that name a process, not a change to any function
NOISE_SUBJECT = re.compile(r"^(merge|bump|revert|release|\[pre-commit|pre-commit|update changelog)", re.IGNORECASE)
BYTES_PER_MB = 1024 * 1024


@dataclass(frozen=True)
class ModelSpec:
    """Embedding model plus the instruction prefixes some models expect on queries and documents."""

    model_id: str
    revision: str | None = None
    query_prefix: str = ""
    document_prefix: str = ""
    trust_remote_code: bool = False
    # Long-context models read 8K–32K tokens; a cap keeps CPU memory bounded and gives every model the same budget
    max_seq_length: int | None = None


@dataclass
class FunctionRecord:
    """Corpus row: one function at HEAD, kept with and without its docstring."""

    key: str
    entity: CodeEntity
    stripped: CodeEntity


@dataclass(frozen=True)
class Query:
    """Search text and the corpus keys that count as correct answers."""

    text: str
    relevant: frozenset[str]


@dataclass
class CommitChange:
    """Non-merge commit and the new-side line numbers it touched per file."""

    sha: str
    subject: str
    touched_lines: dict[str, list[int]]


@dataclass
class CorpusEmbeddings:
    """Per-function vectors for every layout; docstring rows are zero where has_docstring is False."""

    combined: np.ndarray
    docstrings: np.ndarray
    has_docstring: np.ndarray
    code: np.ndarray


def extract_functions(source: str, relative_path: str) -> tuple[list[CodeEntity], list[CodeRelation]]:
    """Extract functions and methods with whole dedented definitions as source_code.

    CodeExtractor's own source segment leaves continuation lines indented, which breaks re-parsing.

    Args:
        source: Python module text.
        relative_path: Repo-relative POSIX path; also the module name and the key prefix.

    Returns:
        Function and method entities in file order, and every relation found in the module.

    Raises:
        SyntaxError: The source does not parse.
    """
    module_name = relative_path.removesuffix(".py").replace("/", ".")
    source_lines = source.splitlines()
    extractor = CodeExtractor(relative_path, source_lines, module_name)
    extractor.visit(ast.parse(source))
    functions = [entity for entity in extractor.entities if entity.entity_type in FUNCTION_TYPES]
    for function in functions:
        function.source_code = textwrap.dedent("\n".join(source_lines[function.line_start - 1 : function.line_end]))
    return functions, extractor.relations


def load_corpus(repo: Path, source_folder: Path) -> list[FunctionRecord]:
    """Collect every function under source_folder at HEAD, keyed by path and qualified name.

    Args:
        repo: Repository root; keys are relative to it.
        source_folder: Directory whose `.py` files form the corpus.

    Returns:
        One record per distinct key; files that fail to parse or decode are skipped.
    """
    records: list[FunctionRecord] = []
    seen_keys: set[str] = set()
    for source_file in find_files(source_folder, frozenset({".py"})):
        relative_path = source_file.relative_to(repo).as_posix()
        try:
            functions, _ = extract_functions(source_file.read_text(encoding="utf-8"), relative_path)
        except (SyntaxError, UnicodeDecodeError, ValueError):
            continue
        for function in functions:
            key = f"{relative_path}::{function.qualified_name}"
            # Property setters and overloads reuse a name; a second row would split one answer across two keys
            if key in seen_keys:
                continue
            seen_keys.add(key)
            stripped = dataclasses.replace(function, docstring=None, source_code=strip_docstring(function.source_code))
            records.append(FunctionRecord(key=key, entity=function, stripped=stripped))
    return records


def read_commit_changes(repo: Path, source_folder: Path, max_commits: int) -> list[CommitChange]:
    """Read recent non-merge commits under source_folder with the lines each one modified.

    Args:
        repo: Repository root.
        source_folder: Only commits and files below this directory are read.
        max_commits: Newest commits to read.

    Returns:
        Commits newest first; a pure deletion counts as touching the line it was cut from.
    """
    log_output = subprocess.check_output(  # noqa: S603 argv is fixed apart from our own paths
        [  # noqa: S607 git is resolved from PATH like any developer tool
            "git",
            "-c",
            "core.quotePath=false",
            "log",
            "--no-merges",
            "--no-color",
            "--no-ext-diff",
            f"--max-count={max_commits}",
            "--diff-filter=M",
            "-U0",
            f"--format={COMMIT_LINE_MARKER}%H\x1f%s",
            "--",
            source_folder.relative_to(repo).as_posix(),
        ],
        cwd=repo,
        text=True,
        errors="replace",
    )
    changes: list[CommitChange] = []
    current_path: str | None = None
    previous_line = ""
    for line in log_output.splitlines():
        if line.startswith(COMMIT_LINE_MARKER):
            sha, _, subject = line.removeprefix(COMMIT_LINE_MARKER).partition("\x1f")
            changes.append(CommitChange(sha=sha, subject=subject, touched_lines={}))
            current_path = None
        # A `+++` header only counts right after `---`; an added line can also start with `++`
        elif line.startswith("+++ ") and previous_line.startswith("--- "):
            current_path = line.removeprefix("+++ b/") if line.startswith("+++ b/") else None
        elif (hunk := HUNK_HEADER.match(line)) and current_path and changes:
            start = int(hunk.group(1))
            count = int(hunk.group(2) or 1)
            changes[-1].touched_lines.setdefault(current_path, []).extend(range(start, start + max(count, 1)))
        previous_line = line
    return changes


def touched_function_keys(repo: Path, change: CommitChange) -> set[str]:
    """Map a commit's touched lines to the innermost function containing each, as of that commit.

    Args:
        repo: Repository root.
        change: Commit from read_commit_changes.

    Returns:
        Keys of touched functions; lines outside any function and unparseable files contribute nothing.
    """
    keys: set[str] = set()
    for relative_path, line_numbers in change.touched_lines.items():
        if not relative_path.endswith(".py"):
            continue
        try:
            source = subprocess.check_output(  # noqa: S603 argv is a fixed git command plus a SHA and path from git
                ["git", "show", f"{change.sha}:{relative_path}"],  # noqa: S607 git is resolved from PATH
                cwd=repo,
                text=True,
                errors="replace",
                stderr=subprocess.DEVNULL,
            )
            functions, _ = extract_functions(source, relative_path)
        except (subprocess.CalledProcessError, SyntaxError, ValueError):
            continue
        for line_number in line_numbers:
            enclosing = [
                function
                for function in functions
                if function.line_end is not None and function.line_start <= line_number <= function.line_end
            ]
            if enclosing:
                # enclosing holds only functions with a line_end; the fallback only satisfies its Optional type
                innermost = min(
                    enclosing, key=lambda function: (function.line_end or function.line_start) - function.line_start
                )
                keys.add(f"{relative_path}::{innermost.qualified_name}")
    return keys


def build_commit_queries(repo: Path, source_folder: Path, corpus_keys: set[str], max_commits: int) -> list[Query]:
    """Pair commit subjects with the HEAD functions their diffs touched.

    Args:
        repo: Repository root.
        source_folder: Directory the corpus was built from.
        corpus_keys: Keys of the HEAD corpus; functions since deleted or renamed are dropped.
        max_commits: Newest commits to consider.

    Returns:
        One query per commit touching between 1 and MAX_TOUCHED_FUNCTIONS corpus functions.
    """
    queries: list[Query] = []
    for change in read_commit_changes(repo, source_folder, max_commits):
        if not change.subject.strip() or NOISE_SUBJECT.match(change.subject):
            continue
        touched = touched_function_keys(repo, change) & corpus_keys
        if 1 <= len(touched) <= MAX_TOUCHED_FUNCTIONS:
            queries.append(Query(text=change.subject, relevant=frozenset(touched)))
    return queries


def build_test_queries(repo: Path, tests_folder: Path, corpus: list[FunctionRecord]) -> list[Query]:
    """Use each test's source as a query for the corpus function it both calls and is named after.

    Args:
        repo: Repository root.
        tests_folder: Directory holding the test files.
        corpus: Output of load_corpus.

    Returns:
        One query per test whose target is unambiguous: its bare name occurs once in the corpus.
    """
    keys_by_name: dict[str, list[str]] = {}
    for record in corpus:
        keys_by_name.setdefault(record.entity.name, []).append(record.key)

    queries: list[Query] = []
    for test_file in find_files(tests_folder, frozenset({".py"})):
        try:
            functions, relations = extract_functions(
                test_file.read_text(encoding="utf-8"), test_file.relative_to(repo).as_posix()
            )
        except (SyntaxError, UnicodeDecodeError, ValueError):
            continue
        callees_by_caller: dict[str, set[str]] = {}
        for relation in relations:
            if relation.rel_type == "calls":
                callees_by_caller.setdefault(relation.source_id, set()).add(relation.target_name.rsplit(".", 1)[-1])
        for function in functions:
            if not function.name.startswith("test"):
                continue
            candidates = [
                callee
                for callee in callees_by_caller.get(function.get_id(), set())
                if len(callee) >= MIN_CALLEE_NAME_CHARS
                and callee in function.name
                and len(keys_by_name.get(callee, [])) == 1
            ]
            if candidates:
                target = max(candidates, key=len)
                queries.append(Query(text=function.source_code, relevant=frozenset(keys_by_name[target])))
    return queries


def sample_queries(queries: list[Query], limit: int, seed: int) -> list[Query]:
    """Cap a task's queries with a seeded sample so reruns compare the same queries.

    Args:
        queries: All queries for one task.
        limit: Maximum to keep.
        seed: Random seed.

    Returns:
        The queries unchanged when within limit, otherwise a reproducible sample.
    """
    if len(queries) <= limit:
        return queries
    return random.Random(seed).sample(queries, limit)  # noqa: S311 sampling, not security


def encode(model: SentenceTransformer, texts: list[str], prefix: str) -> np.ndarray:
    """Embed texts as unit vectors so a dot product is cosine similarity.

    Args:
        model: Loaded sentence-transformers model.
        texts: Texts to embed.
        prefix: Instruction prefix the model expects for this text role.

    Returns:
        float32 array of shape (len(texts), dims).
    """
    if not texts:
        return np.zeros((0, model.get_sentence_embedding_dimension() or 0), dtype=np.float32)
    embeddings = model.encode(
        [prefix + text for text in texts],
        batch_size=ENCODE_BATCH_SIZE,
        normalize_embeddings=True,
        convert_to_numpy=True,
        show_progress_bar=False,
    )
    return np.asarray(embeddings, dtype=np.float32)


def untruncated_fraction(model: SentenceTransformer, texts: list[str], prefix: str) -> float:
    """Measure how many documents fit in the model's window; the rest lose their tail silently.

    Args:
        model: Loaded sentence-transformers model.
        texts: Documents as they will be embedded, without prefix.
        prefix: Prefix prepended at embedding time; it consumes window too.

    Returns:
        Fraction in [0, 1]; 1.0 for no texts.
    """
    window = model.max_seq_length
    # No declared window means sentence-transformers truncates nothing
    if not texts or window is None:
        return 1.0
    token_ids = model.tokenizer([prefix + text for text in texts], add_special_tokens=True, truncation=False)
    fitting = sum(len(ids) <= window for ids in token_ids["input_ids"])
    return fitting / len(texts)


def reciprocal_rank_fusion(score_matrices: list[np.ndarray]) -> np.ndarray:
    """Fuse rankings by rank rather than raw score, since the layouts' cosine scales differ.

    Args:
        score_matrices: (queries, functions) scores; -inf marks a function absent from that ranking.

    Returns:
        (queries, functions) fused scores, higher is better.
    """
    fused = np.zeros_like(score_matrices[0], dtype=np.float64)
    for scores in score_matrices:
        ranks = np.argsort(np.argsort(-scores, axis=1, kind="stable"), axis=1, kind="stable")
        fused += np.where(np.isfinite(scores), 1.0 / (RRF_K + ranks + 1), 0.0)
    return fused


def variant_scores(query_embeddings: np.ndarray, corpus: CorpusEmbeddings, variant: str) -> np.ndarray:
    """Score every function for every query under one document layout.

    Args:
        query_embeddings: (queries, dims) unit vectors.
        corpus: Function vectors for every layout.
        variant: One of VARIANTS.

    Returns:
        (queries, functions) scores, higher is better.

    Raises:
        ValueError: Unknown variant.
    """
    combined = query_embeddings @ corpus.combined.T
    if variant == "combined":
        return combined
    docstring = np.where(corpus.has_docstring, query_embeddings @ corpus.docstrings.T, -np.inf)
    code = query_embeddings @ corpus.code.T
    if variant == "split":
        # A function is as relevant as its best-matching document
        return np.maximum(docstring, code)
    if variant == "fused":
        return reciprocal_rank_fusion([combined, docstring, code])
    raise ValueError(f"Unknown variant {variant!r}; expected one of {VARIANTS}")


def score_rankings(
    scores: np.ndarray, keys: list[str], queries: list[Query], top_k: int = TOP_K
) -> dict[str, float | int]:
    """Compute Recall@top_k and MRR.

    Args:
        scores: (queries, functions) scores aligned with keys; -inf marks a key the ranking did not return.
        keys: Corpus key per column.
        queries: Queries aligned with rows.
        top_k: Rank cutoff for recall.

    Returns:
        `recall_at_<top_k>` (share of relevant keys in the top top_k, averaged), `mrr`, and `queries`.
    """
    recall_name = f"recall_at_{top_k}"
    if not queries:
        return {recall_name: 0.0, "mrr": 0.0, "queries": 0}
    index_by_key = {key: index for index, key in enumerate(keys)}
    rankings = np.argsort(-scores, axis=1, kind="stable")
    recalls: list[float] = []
    reciprocal_ranks: list[float] = []
    for ranking, row_scores, query in zip(rankings, scores, queries, strict=True):
        relevant_indices = [index_by_key[key] for key in query.relevant if key in index_by_key]
        # Unreturned keys sort last but still hold positions; counting them would credit a miss
        is_hit = np.isin(ranking, relevant_indices) & np.isfinite(row_scores[ranking])
        hit_positions = np.nonzero(is_hit)[0]
        recalls.append(float(np.sum(hit_positions < top_k)) / len(query.relevant))
        reciprocal_ranks.append(1.0 / (hit_positions[0] + 1) if hit_positions.size else 0.0)
    return {
        recall_name: round(statistics.fmean(recalls), 4),
        "mrr": round(statistics.fmean(reciprocal_ranks), 4),
        "queries": len(queries),
    }


def load_model(spec: ModelSpec) -> tuple[SentenceTransformer, float]:
    """Load a model and time it, since cold start is part of every short-lived index build.

    Args:
        spec: Model to load.

    Returns:
        The model and load time in seconds.
    """
    start = time.perf_counter()
    # Some checkpoints (gte-modernbert) default to float16, which most CPUs emulate: 3 h without finishing one model
    model = SentenceTransformer(
        spec.model_id,
        revision=spec.revision,
        trust_remote_code=spec.trust_remote_code,
        model_kwargs={"dtype": torch.float32},
    )
    if spec.max_seq_length is not None:
        model.max_seq_length = spec.max_seq_length
    return model, time.perf_counter() - start


def timed_encode(model: SentenceTransformer, texts: list[str], prefix: str) -> tuple[np.ndarray, float]:
    """Embed texts and report the wall time, which is the build cost of that layout.

    Args:
        model: Loaded model.
        texts: Texts to embed.
        prefix: Instruction prefix for this text role.

    Returns:
        Embeddings and elapsed seconds.
    """
    start = time.perf_counter()
    embeddings = encode(model, texts, prefix)
    return embeddings, time.perf_counter() - start


def median_query_ms(
    model: SentenceTransformer, spec: ModelSpec, corpus: CorpusEmbeddings, variant: str, query_texts: list[str]
) -> float:
    """Time single-query search the way an agent issues it: one query, encode plus score, after a warm-up.

    Args:
        model: Loaded model.
        spec: Supplies the query prefix.
        corpus: Function vectors.
        variant: Layout to score.
        query_texts: Sample queries.

    Returns:
        Median milliseconds per query; 0.0 for no queries.
    """
    if not query_texts:
        return 0.0
    variant_scores(encode(model, query_texts[:1], spec.query_prefix), corpus, variant)
    durations: list[float] = []
    for query_text in query_texts:
        start = time.perf_counter()
        variant_scores(encode(model, [query_text], spec.query_prefix), corpus, variant)
        durations.append((time.perf_counter() - start) * 1000)
    return round(statistics.median(durations), 2)


def evaluate_model(
    model: SentenceTransformer, spec: ModelSpec, corpus: list[FunctionRecord], tasks: dict[str, list[Query]]
) -> dict:
    """Embed the corpus in every layout and score every task.

    The docstring task searches a corpus with all docstrings stripped; the other tasks search the full corpus.

    Args:
        model: Loaded model.
        spec: Supplies the prefixes.
        corpus: Output of load_corpus.
        tasks: Task name mapped to its queries.

    Returns:
        Per-variant build seconds, untruncated share, warm query ms, and per-task metrics, plus dims.
    """
    keys = [record.key for record in corpus]
    combined_texts = [record.entity.to_searchable_text() for record in corpus]
    # The index builds its split documents the same way, so these scores describe the shipped index
    split = [
        split_documents(
            record.entity.entity_type,
            record.entity.name,
            record.entity.signature,
            record.entity.docstring,
            record.entity.source_code,
        )
        for record in corpus
    ]
    docstring_texts = [documents.get(DOCSTRING_FACET) for documents in split]
    present_docstrings = [text for text in docstring_texts if text is not None]
    # Whole stripped body, unlike the combined layout's 500 characters, so any truncation is the model's own
    code_texts = [documents[BODY_FACET] for documents in split]

    combined, combined_seconds = timed_encode(model, combined_texts, spec.document_prefix)
    present_embeddings, docstring_seconds = timed_encode(model, present_docstrings, spec.document_prefix)
    code, code_seconds = timed_encode(model, code_texts, spec.document_prefix)
    has_docstring = np.array([text is not None for text in docstring_texts], dtype=bool)
    docstrings = np.zeros_like(code)
    docstrings[has_docstring] = present_embeddings
    full_corpus = CorpusEmbeddings(combined=combined, docstrings=docstrings, has_docstring=has_docstring, code=code)
    stripped_corpus = CorpusEmbeddings(
        combined=encode(model, [record.stripped.to_searchable_text() for record in corpus], spec.document_prefix),
        docstrings=docstrings,
        has_docstring=np.zeros_like(has_docstring),
        code=code,
    )

    build_seconds = {
        "combined": combined_seconds,
        "split": docstring_seconds + code_seconds,
        "fused": combined_seconds + docstring_seconds + code_seconds,
    }
    documents = {
        "combined": combined_texts,
        "split": [*present_docstrings, *code_texts],
        "fused": [*combined_texts, *present_docstrings, *code_texts],
    }
    query_embeddings = {
        name: encode(model, [query.text for query in queries], spec.query_prefix) for name, queries in tasks.items()
    }
    warm_samples = [query.text for queries in tasks.values() for query in queries][:WARM_QUERY_SAMPLES]

    variants: dict[str, dict] = {}
    for variant in VARIANTS:
        task_metrics = {
            name: score_rankings(
                variant_scores(
                    query_embeddings[name], stripped_corpus if name == "docstring" else full_corpus, variant
                ),
                keys,
                queries,
            )
            for name, queries in tasks.items()
        }
        variants[variant] = {
            "build_s": round(build_seconds[variant], 3),
            "untruncated_pct": round(100 * untruncated_fraction(model, documents[variant], spec.document_prefix), 2),
            "warm_query_ms": median_query_ms(model, spec, full_corpus, variant, warm_samples),
            "tasks": task_metrics,
        }
    return {"dims": int(combined.shape[1]), "max_seq_length": model.max_seq_length, "variants": variants}


def default_source_folder(repo: Path) -> Path:
    """Guess the package directory: a folder named after the repo, else src/, else the repo itself.

    Args:
        repo: Repository root.

    Returns:
        The first candidate that exists.
    """
    for candidate in (repo / repo.name, repo / repo.name.replace("-", "_"), repo / "src"):
        if candidate.is_dir():
            return candidate
    return repo


def main() -> None:
    """Build ground truth from a repo, evaluate each model, and write the JSON report."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("repo", type=Path, help="Repository to mine ground truth from")
    parser.add_argument("--source", type=Path, help="Package folder relative to repo (default: guessed)")
    parser.add_argument("--tests", type=Path, default=Path("tests"), help="Tests folder relative to repo")
    parser.add_argument("--model", action="append", default=[], help="MODEL_ID[@REVISION]; repeatable")
    parser.add_argument(
        "--models-file",
        type=Path,
        help="JSON list of objects with model_id, revision, query_prefix, document_prefix, trust_remote_code",
    )
    parser.add_argument("--max-commits", type=int, default=400, help="Newest commits mined for subject queries")
    parser.add_argument("--max-queries", type=int, default=300, help="Per-task query cap, sampled with --seed")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--output", type=Path, help="Write the report here instead of stdout")
    args = parser.parse_args()

    repo = args.repo.resolve()
    source_folder = (repo / args.source).resolve() if args.source else default_source_folder(repo)
    tests_folder = (repo / args.tests).resolve()

    specs: list[ModelSpec] = []
    for model_argument in args.model:
        model_id, _, revision = model_argument.partition("@")
        specs.append(ModelSpec(model_id=model_id, revision=revision or None))
    if args.models_file:
        specs.extend(ModelSpec(**entry) for entry in json.loads(args.models_file.read_text()))
    if not specs:
        specs.append(ModelSpec(model_id=EMBEDDING_MODEL))

    print(f"Extracting corpus from {source_folder}", file=sys.stderr)
    corpus = load_corpus(repo, source_folder)
    all_tasks = {
        "commit": build_commit_queries(repo, source_folder, {record.key for record in corpus}, args.max_commits),
        # Searched against a corpus with every docstring stripped, so a query cannot match its own text
        "docstring": [
            Query(text=record.entity.docstring, relevant=frozenset({record.key}))
            for record in corpus
            if record.entity.docstring and len(record.entity.docstring.strip()) >= MIN_DOCSTRING_CHARS
        ],
        "test": build_test_queries(repo, tests_folder, corpus) if tests_folder.is_dir() else [],
    }
    tasks = {name: sample_queries(queries, args.max_queries, args.seed) for name, queries in all_tasks.items()}
    print(
        f"{len(corpus)} functions; queries: { ({name: len(queries) for name, queries in tasks.items()}) }",
        file=sys.stderr,
    )

    process = psutil.Process()
    baseline_rss = process.memory_info().rss
    model_reports: list[dict] = []
    for spec in specs:
        print(f"Evaluating {spec.model_id}", file=sys.stderr)
        model, load_seconds = load_model(spec)
        report = evaluate_model(model, spec, corpus, tasks)
        model_reports.append(
            {
                **dataclasses.asdict(spec),
                "load_s": round(load_seconds, 3),
                "rss_mb": round(process.memory_info().rss / BYTES_PER_MB, 1),
                "rss_delta_mb": round((process.memory_info().rss - baseline_rss) / BYTES_PER_MB, 1),
                **report,
            }
        )
        del model
        gc.collect()

    head_sha, _ = get_git_info(repo)
    result = {
        "repo": str(repo),
        "head": head_sha,
        "source": str(source_folder),
        "tests": str(tests_folder),
        "corpus": {
            "functions": len(corpus),
            "with_docstring": sum(record.entity.docstring is not None for record in corpus),
        },
        "queries": {name: len(queries) for name, queries in tasks.items()},
        "queries_before_sampling": {name: len(queries) for name, queries in all_tasks.items()},
        "baseline_rss_mb": round(baseline_rss / BYTES_PER_MB, 1),
        "models": model_reports,
    }
    report_text = json.dumps(result, indent=2)
    if args.output:
        args.output.write_text(report_text + "\n")
    else:
        print(report_text)


if __name__ == "__main__":
    main()
