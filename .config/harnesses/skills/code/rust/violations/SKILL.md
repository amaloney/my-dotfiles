---
name: code/rust/violations
description: Fan-out detect/fix Rust violations using rustfmt + clippy with Cargo.toml [lints]
invocation: manual
---

# Violations Fixer

Handoff: `next: code/rust/testing`.

**Concept.** A violations pass ends when `cargo fmt --check` and clippy at `-D warnings` are both clean. Formatting is
mechanical and comes first; each lint is then fixed on its own, one at a time, so two fixes never overwrite each other.
This node narrows [[code/rust]] to clearing lint findings, and every [[code]] axiom (CD1–CD9) still binds. The lints
come from `Cargo.toml` `[lints]` / `[workspace.lints]` ([[code/rust/tooling]] RT4).

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| RV1 | **Format first, mechanically**: `cargo fmt`, never delegated | `cargo fmt --check` is clean before any lint fix |
| RV2 | **Detect with clippy's JSON output and group by lint name** (the command below) | Each fix batch names one lint |
| RV3 | **The user's approach decides the mode**: "orchestrate", "fan-out" or "parallel" spawns an agent per lint, with no `clippy --fix` shortcut. "Fix violations" with no approach: fewer than 5 distinct lints → `cargo clippy --fix`; otherwise agents | The mode used matches the request's wording and the lint count |
| RV4 | **Fix one lint at a time, in sequence**; each agent loads [[code/rust/style]], fixes only its lint's findings, and re-reads before editing | No two lint agents run at once |
| RV5 | **A suppression is a fix only with a same-line reason**; prefer `#[expect(...)]` (1.81+) to `#[allow(...)]`, so a stale suppression errors | Every `allow`/`expect` in the diff has a comment saying why the lint is wrong here |
| RV6 | **Done means clean**: `cargo fmt --check && cargo clippy --all-targets --all-features -- -D warnings` | The final run's clean output is in the result |
<!-- prettier-ignore-end -->

```bash
cargo fmt --check                                                     # RV1
cargo clippy --all-targets --all-features --message-format=json 2>/dev/null \
  | jq -r 'select(.reason == "compiler-message") | .message
           | select(.code != null)
           | [.code.code, .level, (.spans[0] | "\(.file_name):\(.line_start)"), .message] | @tsv' \
  | sort -u                                                           # RV2: lint<TAB>level<TAB>file:line<TAB>message
cargo clippy --fix --allow-dirty --all-targets                        # RV3, only when agents weren't requested
```

Agent prompt per lint (RV4):

```
Agent({ prompt: "Load [[code/rust/style]]. Fix ONLY <lint> findings. Re-read before edit. <findings>" })
```

| Rule | In                                                                       | Out                                                                                    | Source |
| ---- | ------------------------------------------------------------------------ | -------------------------------------------------------------------------------------- | ------ |
| RV3  | "Fan out the clippy fixes": one agent per lint, even with 3 lints        | "Fan out the clippy fixes", answered with one `cargo clippy --fix` run                 | U      |
| RV4  | `needless_borrow` fixed and re-checked, then `redundant_clone`           | Two agents editing `lib.rs` at once; one overwrites the other's fix                    | U      |
| RV5  | `#[expect(clippy::too_many_arguments)] // mirrors the C API's signature` | `#[allow(clippy::too_many_arguments)]` with no reason, still there after the fix lands | U      |

Common lints and where their fix rules live:

| Lint                              | Issue                                               |
| --------------------------------- | --------------------------------------------------- |
| `unused_*` / `dead_code`          | rustc: unused imports, vars, items                  |
| `clippy::needless_borrow`         | `&` on something already a reference                |
| `clippy::redundant_clone`         | clone of a value never used again                   |
| `clippy::unwrap_used`             | panic path outside tests ([[code/rust/errors]])     |
| `clippy::too_many_arguments`      | >7 params → params struct ([[code/rust/structure]]) |
| `clippy::needless_pass_by_value`  | owned param only borrowed ([[code/rust/types]])     |
| `clippy::module_name_repetitions` | `config::ConfigError` stutter (pedantic)            |

Related: [[code/rust/style]], [[code/debugging]].

Part of [[code]]: its axioms CD1–CD9 bind this node.
