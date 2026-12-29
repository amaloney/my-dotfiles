---
name: code/rust
description: Rust orchestrator - routes to specialized skills
invocation: auto
extensions: [".rs"]
keywords: ["rust", "cargo"]
---

# Rust Router

Handoff: `next: done`.

**Concept.** Rust code here is generated from a project profile and the existing code, then pushed through a fixed
pipeline of audits, lint fixes and test generation, with clippy as the checker. Plain, explicit code beats clever code,
because the compiler and reviewers can check it. This router narrows [[code]] to Rust: every [[code]] axiom (CD1–CD9)
binds every Rust node, and the axioms below add to them. It holds no node's rules; each node below owns its own.

## Axioms: bind every Rust node

<!-- prettier-ignore-start -->
| # | Axiom | Source | Hard cutoff (never) |
| --- | --- | --- | --- |
| RS1 | **Profile before work**: at session start, `.harness/code-index/profile.json` exists and is under 7 days old; otherwise run [[code/rust/recon]] | U | Generating code with no profile, or one older than 7 days |
| RS2 | **Search before generating** (narrows CD2): read `patterns.config_rs_path` and `project.workspace_members` from the profile, search the code index, and extend what is similar | U | A new module beside an existing one that does the same job |
| RS3 | **After generating, run the pipeline**: [[code/bug]] → [[code/rust/violations]] → [[code/rust/test-gen]], with at most 2 fix cycles | U | A third fix cycle without reporting |
| RS4 | **Flat and explicit over clever**: no macro magic where plain code works | U | A `macro_rules!` that saves three lines and hides control flow |
| RS5 | **Three similar lines before a trait or generic**: abstract at the third repetition, as in [[code/python/structure]] ST7 | U | A generic trait introduced for its first implementor |
| RS6 | **Borrow (`&T`) before `.clone()`**; never clone only to satisfy the borrow checker | U | `.clone()` added to silence a borrow error with no ownership reason |
| RS7 | **No new dependency unasked**: a missing crate stops the work, and its name is reported | U | `cargo add` run without the user's OK |
| RS8 | **Unfinished code panics visibly**: `todo!()` or `unimplemented!()`, never a `TODO` comment | U | `// TODO: handle error` above a silent `Ok(())` |
| RS9 | **Orchestrate when asked or when the plan has 3+ tasks**: one subagent per task, with reviewers. Fewer than 3 tasks or trivial ones run natively, with the reason stated | U | A 5-task plan run natively with no reason given |
| RS10 | **Plans carry pipeline stage annotations** ([[planning]]); a plan without them is annotated or returned | U | Starting a plan whose tasks name no stage |
| RS11 | **Reviewers try to disprove**: "Assume wrong. Hunt [[code/rust/structure]], [[code/rust/naming]], [[code/rust/types]], [[code/rust/errors]]. Report file:line." A review with no findings shows why | U | "LGTM" with no file:line and no reasoning |
| RS12 | **`cargo fmt --check && cargo clippy -- -D warnings` is clean before test generation** | U | Test generation started on code with clippy warnings |
| RS13 | **Uncovered areas are flagged, not improvised**: mocking (`mockall`), async testing (`#[tokio::test]`) and BDD (`cucumber`) have no Rust node yet. Say so, apply [[code/rust/testing]] conventions, and tell the user | U | Invented `mockall` rules presented as the skill's |
<!-- prettier-ignore-end -->

| Rule | In                                                                     | Out                                                           | Source |
| ---- | ---------------------------------------------------------------------- | ------------------------------------------------------------- | ------ |
| RS2  | A new variant added to the existing `ConfigError` enum                 | A second `ConfigErr` enum in a new module                     | U      |
| RS5  | Three near-identical `parse_*` functions, then one generic `parse<T>`  | A `Parser` trait with one implementor                         | U      |
| RS6  | `fn summarize(items: &[Item])`                                         | `fn summarize(items: Vec<Item>)`, called with `items.clone()` | U      |
| RS7  | "Needs `serde_yaml`, which isn't a dependency. Stopping."              | `cargo add serde_yaml`, then carrying on                      | U      |
| RS8  | `fn retry() -> Result<()> { todo!("backoff") }`                        | `fn retry() -> Result<()> { Ok(()) } // TODO backoff`         | U      |
| RS9  | A 2-task change run natively: "two small edits in one file"            | The same change fanned out to four subagents                  | U      |
| RS13 | "No Rust mocking node exists; using testing conventions. Flagging it." | Made-up `mockall` rules applied as if a node owned them       | U      |

## Routing

Use every row that applies.

| Skill                          | Type    | Purpose               | Triggers                                                         |
| ------------------------------ | ------- | --------------------- | ---------------------------------------------------------------- |
| [[code/rust/recon]]            | leaf    | Profile project       | session start, profile, scan                                     |
| [[code/rust/repo-init]]        | leaf    | Repo bootstrap        | bootstrap, onboard, repo init, AGENTS.md                         |
| [[code/rust/tooling]]          | leaf    | cargo/clippy/nextest  | init, Cargo.toml, toolchain, clippy config, audit                |
| [[code/rust/style]]            | router  | Style router          | create, write, implement, style violations                       |
| [[code/rust/types]]            | leaf    | Signatures, ownership | `&str`, `impl Trait`, newtype, clone, lifetimes                  |
| [[code/rust/naming]]           | leaf    | Naming conventions    | variables, constants, `as_`/`to_`/`into_`                        |
| [[code/rust/structure]]        | leaf    | File/module layout    | `mod`, `use`, `pub`, line length                                 |
| [[code/rust/errors]]           | leaf    | Error handling        | `Result`, `?`, unwrap, thiserror, anyhow                         |
| [[code/rust/org]]              | leaf    | File organization     | config.rs, lib.rs/main.rs, consts                                |
| [[code/rust/security]]         | leaf    | Security patterns     | unsafe, audit, overflow, injection, secrets                      |
| [[code/debugging]]             | leaf    | Bug check/fix         | fix, debug, panic, backtrace                                     |
| [[code/rust/testing]]          | leaf    | Test core + rstest    | test, assert, nextest, fixture, doctest                          |
| [[code/rust/property-testing]] | leaf    | proptest              | property, proptest, fuzz                                         |
| [[code/rust/violations]]       | fan-out | Lint/fix (fan-out)    | fix violations, clippy, clean up, orchestrate, fan-out, parallel |
| [[code/rust/test-gen]]         | fan-out | Gen tests (fan-out)   | generate tests, add coverage                                     |
| [[code/build-watch-fix]]       | leaf    | Auto-fix loop         | build failure, auto-fix, watch                                   |

| Task           | Pipeline                                                    |
| -------------- | ----------------------------------------------------------- |
| New project    | tooling (bootstrap) → style → bug → violations → test-gen   |
| New module     | style → bug → violations → test-gen                         |
| Bug fix        | debugging → test-driven-development → violations → test-gen |
| Refactor       | style → bug → violations                                    |
| Fix violations | violations                                                  |
| Generate tests | test-gen                                                    |
| Add tests      | testing                                                     |
| Property tests | property-testing                                            |

Each task runs as `Agent({ prompt: "[[code/rust/<skill>]] + <artifact>" })`, passing artifacts on and returning after
the last stage.

## Commands

- Profile check:
  `test -f .harness/code-index/profile.json && find .harness/code-index/profile.json -mtime -7 | grep -q .`
- Profile query: `jq '.patterns.config_rs_path, .project.workspace_members' .harness/code-index/profile.json`
- Code search: `~/.config/harnesses/scripts/crun code-index search "<pattern>"`
- Bug finding (clippy is the checker; mapping in [[code/ast-check]] `references/rust-clippy.md`):
  `cargo clippy --all-targets --all-features -- -W clippy::correctness -W clippy::suspicious`. Fallback:
  `rg -n '\.unwrap\(\)|\.expect\(' --type rust src/`

Part of [[code]]: its axioms CD1–CD9 bind this node.
