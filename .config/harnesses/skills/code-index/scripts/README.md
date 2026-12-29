# Bi-Temporal Code Knowledge Graph + Probabilistic Flywheel

Code indexing with bi-temporal tracking, semantic search, and Bayesian skill learning.

- From a bare machine to a queryable index, step by step: [../docs/build-an-index.md](../docs/build-an-index.md)
- Why each model and stage was chosen, with the evidence: [../docs/decisions.md](../docs/decisions.md)
- How to measure a change without fooling yourself, the lessons behind those rules, and the current numbers:
  [../docs/evaluation.md](../docs/evaluation.md)

## Requirements

- The three shared services, run as rootless Podman containers (systemd user units) from the dotfiles repo:
  `make code-index-install`, then `make code-index-up`. Chroma 1.5.9 listens on `127.0.0.1:8765` and keeps one database
  per repo. Text Embeddings Inference (TEI) serves the embedding model on `127.0.0.1:8766` and the reranker on
  `127.0.0.1:8767`; the reranker is optional. All three read `~/.config/harnesses/services/code-index/embedding.env`,
  which pins both models (`Alibaba-NLP/gte-modernbert-base` and `Alibaba-NLP/gte-reranker-modernbert-base`, each at a
  fixed revision) and the ports.
- On a new machine, `make code-index-install` first downloads both models (about 600 MB each) into
  `~/.cache/code-index/tei`, with a progress bar per file. TEI would otherwise download them silently on first start,
  and `make code-index-status` would only report "not answering" until it finished. To fetch them on their own, run
  `make code-index-models`; with the models already cached it checks them and downloads nothing.
- `conda-pypi::chromadb-client` in the conda env. Rust repos also need `tree_sitter` and `tree-sitter-rust`.

Every build and query on the machine talks to the same shared services, so concurrent agent sessions share one loaded
model. There is no local fallback: vectors from another runtime do not compare with TEI's, even for the same model.

## Collections

Each Chroma collection covers one folder. A repo lists them in `pyproject.toml`; without the table, the whole source
directory goes into one `code_entities` collection.

```toml
[tool.code-index.collections]
harnesses = ".config/harnesses"
nvim = ".config/nvim"
```

`.py` and `.rs` files become functions, classes, and methods, which also go into the SQLite graph. Markdown becomes one
entry per heading section, and other text files (`.lua`, `.sh`, `.yaml`, `.json`, ...) one entry per file. Text entries
longer than 400 lines (`MAX_CHUNK_LINES`) are split, and none of them enter the graph, so `callers`, `calls`, and
`impact` cover code only.

Each function or method is embedded twice: its docstring and its whole body (docstring removed), told apart by the
`facet` metadata (`docstring`, `body`; classes and text use `combined`). A function without a docstring has only a body
entry. Search fetches twice the requested results and lists each entity once, at its nearer entry. The layout was chosen
by `eval_embeddings.py` (`split`), which builds its documents with the same `split_documents`.

## Quick Start

Run from the repo root. `Q` is shorthand for the examples below.

```bash
# Build, or rebuild: unchanged entries reuse their stored vectors, so a no-change rebuild of conda takes ~1.5 min
~/.config/harnesses/scripts/crun python .harness/code-index/build_index_temporal.py
# Continue an interrupted build from its staging collection
~/.config/harnesses/scripts/crun python .harness/code-index/build_index_temporal.py --resume

Q="$HOME/.config/harnesses/scripts/crun python .harness/code-index/query_temporal.py"
```

## Examples

The output below is from conda's index (7,013 entities, 12,090 vectors).

**Find existing code for a behaviour.** The default search returns functions and methods, ranked with their module and
package:

```console
$ $Q search "read channel urls from the condarc file" -n 3
[code_entities] method conda.models.channel.Channel.from_url (score: 1.068) (similarity: 0.791) (dist: 0.209)
         def from_url(url: str) -> Channel
[code_entities] function conda.models.channel.parse_conda_channel_url (score: 1.050) (similarity: 0.773) (dist: 0.227)
         def parse_conda_channel_url(url: str) -> Channel
[code_entities] function conda.models.match_spec._parse_channel (score: 1.016) (similarity: 0.765) (dist: 0.235)
         def _parse_channel(channel_val)
```

**Ask whether code already exists** before writing it, with the signature you are about to write. `gate` prints a
verdict, the top five refs with the score the verdict used, and the three modules a new function would most likely
belong in (see "Reuse gate"):

```console
$ $Q gate "compute the sha256 checksum of a downloaded file" --signature "def file_digest(path: str) -> str"
verdict: similar
refs: conda/gateways/disk/read.py:conda.gateways.disk.read.compute_sum (0.74), ..., conda/gateways/connection/download.py:conda.gateways.connection.download.check (0.64), ...
modules: conda/core/path_actions.py (0.47) Atomic actions that make up a package installation or removal transaction., conda/gateways/connection/download.py (0.48) Download logic for conda indices and packages., ...
reranker: unavailable, verdict from similarity (...; start the code-index services with `make code-index-up` ...)
```

**Search every level, plus Markdown and text files.** `--flat` also finds classes, tests and doc sections:

```console
$ $Q search --flat "how to configure proxy servers" -n 3
[code_entities] method conda.gateways.connection.adapters.http._SSLContextAdapterMixin.proxy_manager_for (dist: 0.344)
[code_entities] function tests.base.test_context.test_proxy_servers (dist: 0.359)
[code_entities] class conda.exceptions.ProxyError (dist: 0.368)
```

**See where a result sits.** `ancestors` prints the enclosing class, module and packages with their docstrings;
`(generated)` marks a docstring from `docgen.py`. Give the fully qualified name: a short name picks the first match.

```console
$ $Q ancestors conda.core.solve.Solver.solve_final_state
method conda.core.solve.Solver.solve_final_state
  Gives the final, solved state of the environment.
  class conda.core.solve.Solver (generated)
    Solver that computes a full environment state for conda operations.
    module conda.core.solve
      The classic solver implementation.
      package conda.core
        ...
```

**Before changing a function**, see who calls it and how far a change reaches:

```console
$ $Q callers solve_final_state
Callers of 'solve_final_state':
  conda.api.Solver.solve_final_state:99
  conda.core.solve.BaseSolver.solve_for_diff:291
  ...
$ $Q impact PackageRecord
Impact analysis for 'PackageRecord':
  Total impact: 202 entities
  Direct callers: 174
  Inheritors: 4
  Type users: 24
```

**Before creating a function**, check that the name is free:

```console
$ $Q duplicates | grep -i "parse_channel"
```

**What changed recently**, and what the index holds:

```console
$ $Q changes 7d
$ $Q stats
```

**Explore the graph** with `crun python .harness/code-index/export_graph.py`, which writes `viz/index.html`. It has
module, object, and hypergraph views. Module and object edges point from each source node to its dependency; hyperedges
connect an object to the modules that define or use it. Filter objects in the hypergraph view to see where they are
used.

## Flywheel

```bash
python3 flywheel.py status
python3 flywheel.py skills --bayesian
python3 flywheel.py recommend missing_module
python3 flywheel.py meta
```

## Components

| File                      | Purpose                                                      |
| ------------------------- | ------------------------------------------------------------ |
| `schema.sql`              | SQLite schema (entities, relations, flywheel, meta-learning) |
| `build_index_temporal.py` | AST extraction with bi-temporal tracking                     |
| `chroma_server.py`        | Short-lived `chroma run` server and shared embedding model   |
| `docgen.py`               | Generated docstrings in a side table, for repos never edited |
| `query_temporal.py`       | Semantic + relational + temporal queries                     |
| `flywheel.py`             | Probabilistic skill learning with meta-knowledge             |
| `export_graph.py`         | Directed module, object, and hypergraph exporter             |
| `viz_template.html`       | Browser explorer with dependency arrows and hyperedges       |

## Probabilistic Flywheel

Skills as Beta distributions: `θ ~ Beta(α, β)` → `E[θ] = α/(α+β)`, `σ = √(αβ/((α+β)²(α+β+1)))`. Posterior: `α' = α + x`,
`β' = β + (1-x)`. P(effective): `P(θ > τ) = 1 - I_τ(α, β)`.

### Promotion

`proven`: P(θ>0.7)>0.9. `anti-pattern`: E[θ]<0.3 ∧ n≥5. `correctable`: n≥2. `noise`: otherwise.

### Meta-Learning

Zero-evidence skills inherit from class: `E[θ] = (a₀ + s_CF)/(a₀ + b₀ + n_CF)`.

## CLI Reference

### flywheel.py

| Command                         | Description                                   |
| ------------------------------- | --------------------------------------------- |
| `status`                        | Show flywheel status with Bayesian metrics    |
| `skills`                        | List skills (add `--bayesian` for α, β, μ, σ) |
| `skills --class proven`         | Filter by class                               |
| `recommend <error_type>`        | Get recommendations with confidence intervals |
| `meta`                          | Show class-level meta-knowledge               |
| `meta --error-class dependency` | Filter meta-knowledge                         |
| `classify <value>`              | Classify error type or fix action             |
| `episodes`                      | List recent episodes                          |

### query_temporal.py

| Command                | Description                                                                         |
| ---------------------- | ----------------------------------------------------------------------------------- |
| `search <query>`       | Functions and methods ranked with their module and package (see Search ranking)     |
| `search -c NAME`       | Search one collection instead of all                                                |
| `search -l LEVEL`      | Only `package`, `module`, `class`, `function`, or `method`; repeat to allow several |
| `search --flat`        | Every level and text chunk ranked by its own distance alone (the old ranking)       |
| `search --signature S` | Put the draft signature `S` in front of the query (also on `gate`)                  |
| `gate <query>`         | Verdict, top five refs and top three modules for code about to be written           |
| `ancestors <name>`     | The entity, then its class, module, and package, with docstrings                    |
| `callers <name>`       | Who calls this?                                                                     |
| `calls <name>`         | What does this call?                                                                |
| `changes <since>`      | What changed? (e.g., `7d`, `2026-09-01`)                                            |
| `impact <name>`        | Change impact analysis                                                              |
| `fix-rates`            | Fix success rates by error type                                                     |

## Levels

Packages (`__init__.py`) and modules are entities too. Each entity's `parent_id` points at what encloses it: method →
class → module → package → parent package; a nested function points at its enclosing function. A package or module is
embedded as its docstring alone, since its code is already embedded per definition. Chroma metadata carries `level` and
`parent_id`; text chunks have no level.

## Search ranking

`search` and `gate` rank functions and methods in four stages:

1. **Pool.** The 50 nearest by meaning (dense, sentence-level: the embedding model) are merged with the 50 best by
   identifiers (lexical, word-level: SQLite FTS5 BM25 over names, signatures and docstrings, with `snake_case` and
   `camelCase` split into words). The merge uses reciprocal-rank fusion (`RRF_K` = 60).
2. **Propagation.** Each function's score is its own similarity plus 0.1 × its module's similarity plus 0.1 × its
   package's similarity (`PROPAGATION_WEIGHTS`; class gets 0). Similarity is one minus cosine distance, and an
   undescribed module or package adds nothing.
3. **Lexical vote.** The propagated order is fused again with the lexical ranking, so a name match changes the order and
   not only who gets in.
4. **Rerank.** A cross-encoder (`RERANK_MODEL_ID`, served on `RERANK_PORT`) reads the query beside each of the top 10
   (`RERANK_POOL`) and re-orders them. Without the reranker service, search keeps the order from stage 3 and the gate
   says so.

`--signature "def name(args) -> type"` puts the draft signature in front of the query, for both the dense and the
lexical search. Tests are never embedded (`embed_exclude` in `index_config.json`), but they stay in the graph, so
`callers` and `impact` still show them.

The scores published here before 2026-12-21 are withdrawn: whoever wrote the requests had read the functions they were
scored against. Method and current numbers: [../docs/evaluation.md](../docs/evaluation.md).

### Reuse gate

`gate "<behaviour>"` answers "does code for this already exist?" from the top five results. When the reranker ran, it
reports `similar` if any ref's rerank score reaches `RERANK_GATE_SCORE`. Otherwise it uses each ref's own similarity
(one minus distance, without the module and package bonus) against `EMBED_GATE_SIMILARITY`. Both thresholds were chosen
on a withdrawn gold set, so they are provisional: `RERANK_GATE_SCORE` 0.89, `EMBED_GATE_SIMILARITY` 0.75. They sit next
to their model pins in `embedding.env`, because each holds for one model only; change a model and re-measure its
threshold.

The verdict is only a threshold on a score, so read the refs whatever it says.

The first calibration, below, was done before the gold set existed, on commit-subject queries, with tests still
embedded. It is kept because it is why the gate uses own similarity. Measured on conda (532 queries, half to choose,
half to check):

| Candidate gate statistic                    | Separates right from wrong top result (AUROC) |
| ------------------------------------------- | --------------------------------------------- |
| own similarity                              | 0.62                                          |
| propagated score (raw or divided by 1.5)    | 0.59                                          |
| own similarity as a z-score within the pool | 0.48                                          |
| margin over the runner-up                   | 0.36                                          |

0.5 is chance. The z-score and the margin sit at or below chance: a top result that stands far above the rest is more
often a near-namesake (a wrapper, a test) than the answer.

Threshold sweep on commit-subject queries. Recall is the share of answerable queries whose answer is among the refs.
"False alarm" simulates asking for code that does not exist: the right answers are removed, and the gate still passes.

| Threshold | Recall | False alarm |
| --------- | ------ | ----------- |
| 0.65      | 0.97   | 0.94        |
| **0.70**  | 0.71   | 0.66        |
| 0.72      | 0.53   | 0.48        |
| 0.75      | 0.26   | 0.26        |
| 0.80      | 0.07   | 0.06        |

No threshold separates "exists" from "a neighbour exists" well, so a `similar` verdict means "read these refs before
writing", not "reuse this". This first calibration chose 0.70, leaning towards recall: a false alarm costs reading five
refs, while a miss costs a duplicate function. A gold set since withdrawn replaced it with 0.75. The old 0.8 threshold
was set for a different model, and with this one it misses 93% of the answers. Test-name queries can't calibrate the
gate: the tests themselves are indexed, so their near-identical hits count as wrong.

### Search filters

Because it ranks only functions and methods, `search` refuses `-l` or `-t` filters that leave neither level and says to
use `--flat`. `--flat` restores the old ranking: every level, plus Markdown sections and text files, by distance alone.

## Generated docstrings (docgen.py)

For repos whose sources must not be edited (third-party clones), `docgen.py` keeps model-written docstrings in the
`generated_docstrings` table of `code_graph.db`. Only `.harness/code-index/` is written.

1. `python3 docgen.py prepare [--batch-size N]` writes `docgen/batch-NNN.json` and prints the paths. Each item is an
   entity with no author docstring and none generated for its current source: `entity_id`, `kind`, `qualified_name`,
   `file`, `line`, `source_hash`, `source`, and `skeleton` when `vim-doge-helper` is installed. A batch holds whole
   modules. Packages come in the last batches, and only once all their modules are described, because a package's
   `source` is its modules' names and docstrings. Files whose repo-relative path matches a glob in `docgen_exclude` of
   `index_config.json` (shipped as `["tests/**"]`; `**` spans folders) are skipped and never hold back their package.
2. A model answers each batch in `docgen/batch-NNN.out.json`: `[{"entity_id": ..., "docstring": ...}]`, or
   `{"model": ..., "docstrings": [...]}` to record the model.
3. `python3 docgen.py ingest` stores the answers, rejecting empty ones, ones still holding a skeleton placeholder, and
   IDs the batch never asked about, then deletes the answered batches. `prepare` refuses to run while answers wait.
4. Repeat until `python3 docgen.py status` shows nothing missing that can be described, then rebuild.

The build gives an undocumented entity its generated docstring when the stored `source_hash` matches its current source
(a package's hash covers its `__init__.py`). Generated text is embedded under facet `docstring:generated`; author
docstrings stay under `docstring`, and body entries are unchanged. Pass `--source-dir` to docgen when the build was
given one, so entity IDs match.

## Installation

```bash
# From project root
~/.config/harnesses/skills/code-index/scripts/install.sh .
cd .harness/code-index
python3 build_index_temporal.py
```

## Schema

**Core**: `entities`, `relations`, `fix_attempts`. **Flywheel**: `skills`, `skill_evidence`, `episodes`, `decisions`.
**Meta**: `error_classes`, `fix_classes`, `meta_knowledge`, `*_membership` tables.

## Hyperparameters

| Parameter              | Default | Meaning                                                      |
| ---------------------- | ------- | ------------------------------------------------------------ |
| `PRIOR_ALPHA`          | 1.0     | Beta prior α₀ (uniform)                                      |
| `PRIOR_BETA`           | 1.0     | Beta prior β₀ (uniform)                                      |
| `KAPPA`                | 10.0    | Concentration (how tightly skills cluster around class mean) |
| `TAU`                  | 0.7     | Promotion threshold (P(success) > τ)                         |
| `CONFIDENCE_THRESHOLD` | 0.9     | Require 90% confidence for promotion                         |
