---
name: code/rust/tooling
description: Rust tooling - rustup toolchain, cargo, rustfmt, clippy lints, nextest, audit/deny
invocation: auto
keywords: ["cargo", "clippy", "rustfmt", "nextest", "Cargo.toml"]
---

# Rust Tooling

Handoff: `next: code/rust/style`.

**Concept.** A Rust project is reproducible and checkable when its toolchain is pinned, its lints are configured in one
place, and its dependencies have real floors and a committed lockfile. Then every gate gives the same answer on every
machine. This node narrows [[code/rust]] to configuring those tools, and every [[code]] axiom (CD1–CD9) still binds.

| Concern          | Tool                                        | Python analogue   |
| ---------------- | ------------------------------------------- | ----------------- |
| Toolchain pin    | `rust-toolchain.toml` (rustup)              | `requires-python` |
| Deps + build     | `cargo add` / `cargo build`                 | conda (CO1)       |
| Format           | `cargo fmt` (rustfmt)                       | ruff format       |
| Lint             | `cargo clippy`                              | ruff check        |
| Types            | the compiler                                | pyrefly           |
| Test runner      | `cargo nextest run` (fallback `cargo test`) | pytest            |
| Vuln advisories  | `cargo audit`                               | pip-audit         |
| License/ban/dupe | `cargo deny check`                          | —                 |
| Unused deps      | `cargo machete`                             | deptry            |
| Task runner      | `just` or `cargo xtask`                     | conda tasks       |

```bash
cargo fmt --check                                          # CI format gate
cargo clippy --all-targets --all-features -- -D warnings   # lint gate (warnings fail)
cargo clippy --fix --allow-dirty --all-targets             # auto-fix machine-applicable lints
cargo nextest run                                          # tests (doctests: cargo test --doc)
cargo audit && cargo deny check                            # supply chain
cargo machete                                              # unused dependencies
```

## Toolchain

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| RT1 | **Pin the toolchain** in `rust-toolchain.toml` with `rustfmt` and `clippy` components; `"stable"` only for apps that track the latest | `rust-toolchain.toml` names a version or a stated reason for `stable` |
| RT2 | **A library sets `rust-version` (MSRV)** in `Cargo.toml`; it bounds which std APIs are allowed | Every library crate's `Cargo.toml` has `rust-version` |
| RT3 | **rustfmt uses `max_width = 120`** (the harness column rule) and the crate's edition. Import grouping is nightly-only, so it is enforced in review ([[code/rust/structure]]) | `rustfmt.toml` sets `max_width = 120` |
<!-- prettier-ignore-end -->

```toml
# rust-toolchain.toml
[toolchain]
channel = "1.90"
components = ["rustfmt", "clippy"]

# rustfmt.toml
max_width = 120
edition = "2024"
```

| Rule | In                                                | Out                                                                       | Source |
| ---- | ------------------------------------------------- | ------------------------------------------------------------------------- | ------ |
| RT1  | `channel = "1.90"` in a library                   | `channel = "stable"` in a library, so CI and laptops drift apart          | U      |
| RT2  | `rust-version = "1.75"`, and no `LazyLock` (1.80) | No `rust-version`, so a 1.80 API ships to 1.75 users unnoticed            | U      |
| RT3  | `group_imports` checked in review                 | `group_imports = "StdExternalCrate"` in `rustfmt.toml` on stable: ignored | U      |

## Lints

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| RT4 | **Lints are configured in `Cargo.toml`**, not `#![warn(...)]` attributes scattered across crate roots. A workspace declares them once in `[workspace.lints]` and members opt in with `[lints] workspace = true` | No crate root carries lint-level attributes |
| RT5 | **Lint groups get `priority = -1`** so individual overrides win | Every group entry in `[lints.clippy]` has `priority = -1` |
<!-- prettier-ignore-end -->

```toml
[lints.rust]
unsafe_code = "forbid"
missing_docs = "warn"           # libraries only

[lints.clippy]
pedantic = { level = "warn", priority = -1 }
unwrap_used = "warn"
expect_used = "warn"
module_name_repetitions = "allow"
must_use_candidate = "allow"
```

Lint selection matching the ast-check groups: [[code/ast-check]] (`references/rust-clippy.md`).

| Rule | In                                                             | Out                                                                             | Source |
| ---- | -------------------------------------------------------------- | ------------------------------------------------------------------------------- | ------ |
| RT4  | `[workspace.lints]` once, `[lints] workspace = true` per crate | `#![warn(clippy::pedantic)]` at the top of three crates' `lib.rs`               | U      |
| RT5  | `pedantic = { level = "warn", priority = -1 }`                 | `pedantic = "warn"`: the group can override `module_name_repetitions = "allow"` | U      |

## Dependencies

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| RT6 | **Caret requirements with a real floor**, never `"*"` | No dependency version is `"*"` or a bare major |
| RT7 | **Commit `Cargo.lock`** for binaries and workspaces; it is the reproducibility layer | `Cargo.lock` is tracked in a binary or workspace repo |
| RT8 | **Optional heavy dependencies are feature-gated**: `default-features = false` plus explicit features | Each heavy optional dependency sits behind a feature |
| RT9 | **A missing crate stops the work**: report its name; never `cargo add` unprompted | No `cargo add` in the session without the user's OK |
<!-- prettier-ignore-end -->

| Rule | In                                                       | Out                                          | Source |
| ---- | -------------------------------------------------------- | -------------------------------------------- | ------ |
| RT6  | `serde = "1.0.200"`                                      | `serde = "*"`                                | U      |
| RT9  | "This needs the `regex` crate, which isn't a dependency" | `cargo add regex` run to make the build pass | U      |

Related: [[code/rust/style]], [[code/rust/security]].

Part of [[code]]: its axioms CD1–CD9 bind this node.
