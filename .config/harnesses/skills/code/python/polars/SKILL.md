---
name: code/python/polars
description:
  Optimize Polars analysis for speed and memory, and decide when DuckDB wins. Use when writing, reviewing, or debugging
  Polars code, choosing between Polars and DuckDB, or handling larger-than-memory tabular workloads.
invocation: auto
extensions: [".py", ".ipynb"]
keywords: ["polars", "lazyframe", "duckdb", "dataframe", "parquet", "larger than memory", "arrow"]
---

# Polars optimization

Handoff: `next: verify`.

**Concept.** Polars is fast when it can see the whole query before running it: a lazy plan, built from native
expressions, collected once. Each step that drops to Python, or materializes data mid-chain, hides the plan from the
optimizer and costs speed and memory. When the data outgrows memory, the engine choice is decided by evidence, not
preference. This node narrows [[code]] to Polars and DuckDB analysis, under the [[code/python]] router, and every
[[code]] axiom (CD1–CD9) still binds.

## Rules

The PL rules are the concepts; the POL gate codes below are their statically checkable parts.

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| PL1 | **Lazy end to end, collected once**: `scan_*` in, one `collect()` at the end | POL001, POL006 and POL007 pass |
| PL2 | **Native expressions, not Python per row or per column** | POL002, POL003, POL004 and POL008 pass |
| PL3 | **Filter early**: filters come before joins and aggregations | No filter in the chain follows a join or `group_by` it could precede |
| PL4 | **Leave Polars only at a library boundary** (`to_pandas` where another library needs it), and use only Polars APIs | POL005 and POL009 pass |
| PL5 | **Never suppress a Polars warning**: it names the fix. Suppress a gate only for an intentional case, with `# polars-gate: allow POL001` (or `allow-file` on line 1) | POL010 passes; every allow comment covers an intentional case |
| PL6 | **Larger than memory goes through the streaming engine**, and a big working set proves every operator streams with `explain(engine="streaming")`. Polars has no documented memory limit or spill directory like DuckDB's, and some operators fall back to in-memory | A large job's result includes the streaming plan |
| PL7 | **Choose the engine by the ordered procedure** below; a conflict or under 2× margin is measured with `bench_engines.py`, never guessed | Each engine choice names the step that decided it, or the benchmark output |
| PL8 | **A benchmark verdict is evidence, not a rewrite order**: never auto-translate a Polars pipeline to SQL | No pipeline is rewritten in SQL on a benchmark alone |
| PL9 | **Version-sensitive claims are re-checked when Polars or DuckDB change major version**; new sources go in `references/index.md` first, then the topic file | Each version-sensitive claim names the version it was checked against |
<!-- prettier-ignore-end -->

```python
result = (
    pl.scan_parquet("events/*.parquet")
    .filter(pl.col("year") == 2026)
    .join(customers, on="customer_id", how="left")
    .with_columns((pl.col("revenue") - pl.col("cost")).alias("profit"))
    .group_by("region")
    .agg(pl.col("profit").sum().alias("total"))
    .sort("total", descending=True)
    .collect(engine="streaming")  # 1.x; Polars 2.0 may default to streaming
)
```

| Rule | In                                                                        | Out                                                                 | Source |
| ---- | ------------------------------------------------------------------------- | ------------------------------------------------------------------- | ------ |
| PL1  | The chain above: `scan_parquet`, one `collect` at the end                 | `read_parquet`, then `.collect()` after the filter, then more steps | E      |
| PL2  | `(pl.col("revenue") - pl.col("cost")).alias("profit")`                    | `.map_elements(lambda row: row["revenue"] - row["cost"])`           | E      |
| PL3  | `.filter(year == 2026)` before the join                                   | The same filter after the join and `group_by`                       | U      |
| PL4  | `to_pandas()` only on the line that hands the frame to a plotting library | `to_pandas()` mid-analysis to use `iloc`                            | E      |
| PL7  | Working set at 70% of RAM: DuckDB with `memory_limit` (step 1)            | "Polars is faster" with nothing measured, at under 2× margin        | E      |
| PL8  | DuckDB wins the benchmark; the report says so, the code stays             | The pipeline auto-translated to SQL after one benchmark             | U      |

Source E: the gate codes and the decision procedure in `references/` state these cases.

## Gates

`scripts/polars_gates.py` runs on every edit to a Python file that imports Polars (Claude PostToolUse hook, Kilo
`polars-gates.js` plugin). The hook blocks on `error` codes; `hint` codes show in CLI runs.

```bash
polars_gates.py analysis.py --json          # CLI: exit 1 on findings
polars_gates.py --event edit                # hook mode: JSON on stdin, exit 2 on errors
polars_gates.py --explain POL002            # why a rule exists
```

| Code   | Severity | Fix                                                                |
| ------ | -------- | ------------------------------------------------------------------ |
| POL001 | error    | `read_*` -> `scan_*`                                               |
| POL002 | error    | `map_elements`/`apply`/`map_groups` -> native expression           |
| POL003 | hint     | `map_batches` only for compiled ufuncs                             |
| POL004 | error    | `iter_rows` -> expression                                          |
| POL005 | hint     | `to_pandas` only at a library boundary                             |
| POL006 | hint     | pandas reader -> `scan_*`                                          |
| POL007 | error    | `.collect()` mid-chain -> collect once                             |
| POL008 | hint     | comprehension of per-column expressions -> one expanded expression |
| POL009 | error    | `groupby`/`iloc` are not Polars APIs (`iterrows` is POL004)        |
| POL010 | error    | never suppress Polars warnings; they name the fix                  |

Full rationale and confidence tiers: [references/gate-rules.md](references/gate-rules.md).

## Polars or DuckDB (PL7)

The full ordered procedure is in [references/duckdb-vs-polars.md](references/duckdb-vs-polars.md). Short form:

1. Working set (input + largest blocking operator) over ~60% of RAM -> prefer DuckDB (explicit `memory_limit` + spill),
   or prove every operator streams via `explain(engine="streaming")`.
2. Remote data with constrained RAM -> DuckDB.
3. SQL-shaped work or multi-table joins at 100 GB+ -> DuckDB.
4. Data fits in RAM and work is expression-shaped -> Polars.
5. Conflict or under 2x margin -> measure, do not guess:

```bash
bench_engines.py --data events/*.parquet --workload groupby --group-col region --value-col amount --repeat 5
bench_engines.py --data data.parquet --workload sort --value-col ts --duckdb-memory-limit 2GB --json result.json
```

## References

- [references/index.md](references/index.md) - sources, saturation, maintenance
- [references/polars-performance.md](references/polars-performance.md) - lazy API, expressions, cardinality
- [references/polars-memory.md](references/polars-memory.md) - streaming, sinks, memory levers
- [references/duckdb-vs-polars.md](references/duckdb-vs-polars.md) - conditional decision matrix
- [references/benchmark-methodology.md](references/benchmark-methodology.md) - how to measure credibly
- [references/gate-rules.md](references/gate-rules.md) - rule evidence and confidence

Part of [[code]]: its axioms CD1–CD9 bind this node.
