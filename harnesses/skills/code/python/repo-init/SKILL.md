---
name: code/python/repo-init
description: Bootstrap Python repo instructions - AGENTS.md, gitignored harness state, optional code index
---

# Python Repo Init

Handoff: `next: done`.

**Concept.** A Python repo is ready for harness work when an agent can learn the project from files instead of
rescanning it: repo instructions in `AGENTS.md`, and, when the user wants it, a code index. Setup adds those files
without destroying anything already there. This node narrows [[code/python]] to bootstrapping a repo, and every [[code]]
axiom (CD1–CD9) still binds. Environments and tasks belong to [[conda]] (CO1–CO6), which this node links to and never
repeats.

Use it when the user asks to set up, onboard or initialize a Python project, or when a Python repo lacks `AGENTS.md`.

Python has no project profile (`profile.json`): the recon script and its profile were retired in favor of the
`style_gates.py` hooks and the code index, and constants follow [[code/python/structure]] ST11. Only Rust keeps one
([[code/rust/recon]]).

## Setup

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| RI1 | **Repo instructions go in `<repo>/AGENTS.md`**, from the template below. An existing file is merged, never silently overwritten | `git diff AGENTS.md` keeps every line that was there before |
| RI2 | **`.harness/` is gitignored**: it holds generated state and is never committed | `git check-ignore .harness` prints the path |
| RI3 | **Offer the code index**, don't install it unasked: `~/.config/harnesses/scripts/crun code-index init --repo <repo>` then `code-index build --repo <repo>` ([[code-index]]) | The result asks the user before `init` runs |
<!-- prettier-ignore-end -->

| Rule | In                                                                     | Out                                                                   | Source |
| ---- | ---------------------------------------------------------------------- | --------------------------------------------------------------------- | ------ |
| RI1  | The template's sections appended below the repo's existing `AGENTS.md` | The template written over it, losing the team's existing instructions | U      |
| RI2  | `.harness/` added to `.gitignore` in the same change                   | The code index committed, then stale on every other machine           | U      |
| RI3  | "Want the code index? It runs `install.sh` on this repo."              | `install.sh` run during setup without asking                          | U      |

## Repo instructions (write to AGENTS.md)

````markdown
# Project Instructions

## Session Start

1. Load the `code` skill; it routes to code/python
2. Read `README.md` and `TODO.md` (if it exists) for context

## Python Workflow

| Task           | Load                                                             |
| -------------- | ---------------------------------------------------------------- |
| New code       | code/python/structure, code/python/naming                        |
| Tests          | code/python/testing + code/python/conftest + code/python/mocking |
| Property tests | code/python/property-testing                                     |
| Bug fix        | code/debugging → code/test-driven-development                    |
| Security       | code/security, then code/python/security                         |

## Tools

```bash
~/.config/harnesses/scripts/crun pytest tests/path/test_specific.py -x
~/.config/harnesses/scripts/crun ruff check .
~/.config/harnesses/scripts/crun ruff format .
```
````

Part of [[code]]: its axioms CD1–CD9 bind this node.
