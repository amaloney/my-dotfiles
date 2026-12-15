# Bi-Temporal Code Knowledge Graph + Probabilistic Flywheel

Code indexing with bi-temporal tracking, semantic search, and Bayesian skill learning.

## Requirements

- `chroma` on PATH: the Rust server, built with cargo (`make chroma-install` in the dotfiles repo). It must match the
  client version; both are pinned to Chroma tag `1.5.9` (`CHROMA_GIT_TAG` in `chroma_server.py`).
- `chromadb-client` and `sentence-transformers` in the conda env. Both are pure Python or already present, so no
  compiled `chromadb` wheel is needed.

Each build or query starts a private `chroma run` on a free localhost port over `chroma_db/` and stops it on exit; the
server log is `chroma.log`. Nothing holds `chroma_db/` between runs, so a full `chromadb` (for example from conda-forge,
same version) can open it with `PersistentClient(path=".harness/code-index/chroma_db")`. Never do that while a build or
query is running: two writers corrupt the index.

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
longer than 60 lines are split, and none of them enter the graph, so `callers`, `calls`, and `impact` cover code only.

## Quick Start

```bash
cd .harness/code-index

# Build the index
python3 build_index_temporal.py

# Query
python3 query_temporal.py search "build container"
python3 query_temporal.py callers my_function
python3 query_temporal.py changes 7d
python3 export_graph.py
```

The graph explorer is written to `viz/index.html`. It has module, object, and hypergraph views. Module and object edges
point from each source node to its dependency; hyperedges connect an object to the modules that define or use it. Filter
objects in the hypergraph view to see where they are used.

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

| Command           | Description                                                       |
| ----------------- | ----------------------------------------------------------------- |
| `search <query>`  | Semantic search over every collection; `-c NAME` limits it to one |
| `callers <name>`  | Who calls this?                                                   |
| `calls <name>`    | What does this call?                                              |
| `changes <since>` | What changed? (e.g., `7d`, `2026-09-01`)                          |
| `impact <name>`   | Change impact analysis                                            |
| `fix-rates`       | Fix success rates by error type                                   |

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
