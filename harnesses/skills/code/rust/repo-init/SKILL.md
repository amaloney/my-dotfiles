---
name: code/rust/repo-init
description: Bootstrap repo-level AGENTS.md + .harness profile for a Rust project
---

# Rust Repo Init

Handoff: `next: done`.

**Concept.** A Rust repo is ready for harness work when an agent can learn the project from files instead of rescanning
it: repo instructions in `AGENTS.md` and a project profile from [[code/rust/recon]]. Setup adds those files without
destroying anything already there. This node narrows [[code/rust]] to bootstrapping a repo, and every [[code]] axiom
(CD1–CD9) still binds.

Use it when the user asks to set up, onboard or initialize a Rust project, or when a Rust repo lacks `AGENTS.md` or
`.harness/code-index/profile.json`.

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| RR1 | **Repo instructions go in `<repo>/AGENTS.md`**, from the template below. An existing file is merged, never silently overwritten | `git diff AGENTS.md` keeps every line that was there before |
| RR2 | **Build the profile with [[code/rust/recon]]** as part of setup (RC1–RC3) | `.harness/code-index/profile.json` exists after setup |
| RR3 | **`.harness/` is gitignored**: it holds generated state and is never committed | `git check-ignore .harness` prints the path |
| RR4 | **Offer the code index**, don't install it unasked: `~/.config/harnesses/scripts/crun code-index init --repo <repo>` then `code-index build --repo <repo>`; it indexes `.rs` through tree-sitter when the `code-index[rust]` extra is installed ([[code-index]]) | The result asks the user before `init` runs |
<!-- prettier-ignore-end -->

| Rule | In                                                                     | Out                                                                   | Source |
| ---- | ---------------------------------------------------------------------- | --------------------------------------------------------------------- | ------ |
| RR1  | The template's sections appended below the repo's existing `AGENTS.md` | The template written over it, losing the team's existing instructions | U      |
| RR3  | `.harness/` added to `.gitignore` in the same change                   | `profile.json` committed, then stale on every other machine           | U      |
| RR4  | "Want the code index? It runs `install.sh` on this repo."              | `install.sh` run during setup without asking                          | U      |

## Repo instructions (write to AGENTS.md)

````markdown
# Project Instructions

## Session Start

1. Check `.harness/code-index/profile.json` exists and is fresh (<7 days)
2. If missing or stale → run code/rust/recon to rebuild the profile
3. Load the `code` skill; it routes to code/rust
4. Read `README.md` and `TODO.md` (if it exists) for context

```bash
test -f .harness/code-index/profile.json && \
  find .harness/code-index/profile.json -mtime -7 | grep -q . && \
  echo "CURRENT" || echo "NEEDS UPDATE"
```

## Profile (code-index/profile.json)

All skills read this instead of scanning. Contains:

- `project.type`: cli | library | webapp | proc-macro | workspace
- `project.rust_version`: MSRV; bounds allowed std APIs
- `project.workspace_members`: crates in the workspace
- `patterns.config_rs_path`: where shared constants go
- `patterns.error_crate`: thiserror | anyhow | both

```bash
jq '.project.type, .project.rust_version' .harness/code-index/profile.json
```

## Rust Workflow

| Task            | Load                                                    |
| --------------- | ------------------------------------------------------- |
| New code        | code/rust/style → code/rust/violations → code/debugging |
| Tests           | code/rust/testing                                       |
| Property tests  | code/rust/property-testing                              |
| Bug fix         | code/debugging → code/test-driven-development           |
| Security        | code/security, then code/rust/security                  |
| Refresh profile | code/rust/recon                                         |

## Rules (from profile)

- Constants used 2+ times → `profile.patterns.config_rs_path`; a value used once stays inline
- Integration tests → `tests/`; unit tests → `#[cfg(test)] mod tests` beside the code
- No `unwrap()`/`expect()` outside tests

## Testing

```bash
# Targeted while iterating; the full suite once at green
cargo nextest run -p <crate> -E 'test(<name>)'
cargo test -p <crate> <name>              # if nextest is not installed
```

## Tools

```bash
cargo fmt --check                                          # Format check
cargo clippy --all-targets --all-features -- -D warnings   # Lint
cargo audit                                                # Advisory DB
```
````

Part of [[code]]: its axioms CD1–CD9 bind this node.
