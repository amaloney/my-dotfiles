---
name: code
description:
  The code concept - source that a person can read, that extends what already exists, and that is proven by evidence
  rather than claimed. Routes to sub-skills that narrow it per language (Python, Rust, C++, Windows, shell) and per
  activity (debug, test, review, security, build, CLI flags)
invocation: auto
extensions:
  [
    ".py",
    ".ipynb",
    ".rs",
    ".cpp",
    ".cc",
    ".cxx",
    ".c++",
    ".hpp",
    ".h",
    ".hxx",
    ".sh",
    ".bash",
    ".ps1",
    ".psm1",
    ".bat",
    ".cmd",
    ".cs",
  ]
keywords:
  [
    "python",
    "pytest",
    "rust",
    "cargo",
    "clippy",
    "c++",
    "cpp",
    "cmake",
    "bash",
    "shell script",
    "posix",
    "windows",
    "powershell",
    "batch",
    "dotnet",
    "polars",
    "lazyframe",
    "duckdb",
    "dataframe",
    "parquet",
    "debug",
    "bug",
    "failing test",
    "tdd",
    "code review",
    "hygiene",
    "slop",
    "anti-pattern",
    "smell",
    "ast",
    "security",
    "vulnerability",
    "build failure",
    "ci failure",
    "cli",
    "flags",
    "command line",
  ]
---

# Code

Handoff: `next: verify`.

**Concept.** Code is source a person can read, that extends what already exists before adding to it, and that is shown
to work by evidence rather than claimed to work. Each node below narrows that space for one language or one activity.
Only someone editing this skill needs [[skill-authoring]] ("Hierarchical skills") and its reference case, [[writing]].

## Axioms: bind every node

A node may add constraints, never remove these. Source: U for a user preference, L for a limit of the space, E for
evidence.

<!-- prettier-ignore-start -->
| # | Axiom | Source | Hard cutoff (never) |
| --- | --- | --- | --- |
| CD1 | **Debug first, fix second**: one print statement or log line that shows the failure before any fix ([[code/debugging]]) | U | A third blind fix attempt with nothing observed |
| CD2 | **Extend before adding**: search the code index and the codebase for code that already does it; a new function only when nothing similar exists ([[code-index]]) | U | A second helper that duplicates an existing one |
| CD3 | **Code for humans**: meaningful names, descriptive loop variables, intentional structure | U | `for c in cs:` |
| CD4 | **Comments say why, briefly**; no comment is the default, and a comment that no longer matches the code is updated or removed in the same change | U | `# increment i` above `i += 1` |
| CD5 | **Ad-hoc code is a file**: write it to `.harness/scripts/<task>.py` with the Write tool, then run the file | U | `python -c "..."` or an inline heredoc script |
| CD6 | **Scripts handed to the user are complete files**, never fragments or diffs | U | "Replace lines 10–12 with:" |
| CD7 | **Same action, different entry points, same result**: test every entry point × every state | U | A fix verified from the CLI only, while the hook path still fails |
| CD8 | **A failing test before new behavior** ([[code/test-driven-development]]) | U | Production code written first, the test fitted to it afterwards |
| CD9 | **Evidence before claims**: run the check and show its output before saying done ([[verify]]) | U | "Should work now" with nothing run |
<!-- prettier-ignore-end -->

Python environments and task execution go through `crun`: [[conda]] CO4 owns that rule, and this concept doesn't repeat
it.

| Rule | In                                                                    | Out                                                     | Source |
| ---- | --------------------------------------------------------------------- | ------------------------------------------------------- | ------ |
| CD1  | Print the parsed value, see it's `None`, then fix the parser          | Change three call sites hoping one of them is the cause | U      |
| CD2  | A new parameter on the existing `load_collections()`                  | `load_collections_v2()` beside it                       | U      |
| CD3  | `for contact in contacts:`                                            | `for c in contacts:`                                    | U      |
| CD4  | `# Copied: each machine adds its own channels` above a copy step      | A comment restating the function name                   | U      |
| CD5  | `.harness/scripts/check_md_links.py`, then `python3 <that file>`      | `python3 -c "import re; ..."` in a Bash call            | U      |
| CD7  | The migration checked from the script and from the hook that calls it | Checked from one entry point only                       | U      |
| CD9  | "0 broken links" pasted from the run                                  | "Links should all resolve"                              | U      |

## Routing

Use every row that applies: the constraints of all the matching nodes intersect. Language first, then activity.

| Task                                                          | Node                                                 |
| ------------------------------------------------------------- | ---------------------------------------------------- |
| Python: write, test, structure, name, set up a repo           | [[code/python]] (router)                             |
| Polars or DuckDB analysis: speed, memory, which engine        | [[code/python/polars]]                               |
| Rust: write, test, structure, tooling                         | [[code/rust]] (router)                               |
| C++                                                           | [[code/cpp]]                                         |
| PowerShell, Batch, .NET tests                                 | [[code/windows]] (router)                            |
| POSIX/bash shell scripts                                      | [[code/bash-shell]]                                  |
| A bug: reproduce, find the cause, fix                         | [[code/debugging]]                                   |
| New behavior: test first                                      | [[code/test-driven-development]]                     |
| A build or CI keeps failing                                   | [[code/build-watch-fix]]                             |
| A change adds CLI flags or options                            | [[code/cli-verification]]                            |
| Audit a change for logic and IO/security defects              | [[code/bug]]                                         |
| Security: insecure defaults, injection, secrets, supply chain | [[code/security]], then the language's security node |
| Hygiene pass: naming, types, structure, focused cleanups      | [[code/hygiene]]                                     |
| Review for AI code smells                                     | [[code/discouraged-patterns]]                        |
| Static checks on Python source (Rust via clippy)              | [[code/ast-check]]                                   |
| Find existing code before writing new code                    | [[code-index]] (outside this concept; linked)        |
| Python environments, dependencies, packaging                  | [[conda]] (outside this concept; linked)             |
| A secret or device could cross an isolation boundary          | [[trust-boundaries]] (outside this concept; linked)  |
| Multi-step change: plan before code                           | [[planning]] (outside this concept; linked)          |
| Commit the result                                             | [[git-commit]] (outside this concept; linked)        |
| Text for people (README, error messages, docs)                | [[writing]] (outside this concept; linked)           |

## Regularization

1. A node narrows the space and never widens it. A node that seems to need an exception to an axiom means the axiom
   changes here, with the user.
2. Matching nodes intersect. A Python bug fix follows `python`, `debugging` and `test-driven-development` at once.
3. A conflict between siblings goes to the node more specific to the task, recorded as an example in both nodes. A
   language node is more specific than an activity node: `rust/security` wins over `security` for Rust code.
4. Examples carry their source (U, L, E), and hard cutoffs are marked "never".
5. A rule that binds every node is an axiom (CD). A rule for one node goes in that node's table, with the node's prefix
   (SE for `security`) and the next free number.

## Map

```mermaid
flowchart LR
    C[code] --> PY[python]
    C --> RS[rust]
    C --> CPP[cpp]
    C --> WIN[windows]
    C --> SH[bash-shell]
    C --> DBG[debugging]
    C --> TDD[test-driven-development]
    C --> BWF[build-watch-fix]
    C --> CLI[cli-verification]
    C --> BUG[bug]
    C --> SEC[security]
    C --> HY[hygiene]
    C --> DP[discouraged-patterns]
    C --> AST[ast-check]
    PY --> PL[polars]
    DBG --> TDD
    BUG --> DBG
    BUG --> AST
    BUG --> SEC
    BWF --> DBG
    SEC --> PY
    SEC --> RS
    C -.-> CI[code-index]
    C -.-> CONDA[conda]
```

Nested nodes, linked here directly so each stays reachable if its router is lost: Python [[code/python/testing]],
[[code/python/test-gen]], [[code/python/conftest]], [[code/python/mocking]], [[code/python/async-testing]],
[[code/python/property-testing]], [[code/python/naming]], [[code/python/structure]], [[code/python/security]],
[[code/python/repo-init]], [[code/python/modern-tooling]], [[code/python/pixi-pyproject]]; Rust [[code/rust/recon]],
[[code/rust/repo-init]], [[code/rust/tooling]], [[code/rust/style]], [[code/rust/types]], [[code/rust/naming]],
[[code/rust/structure]], [[code/rust/errors]], [[code/rust/org]], [[code/rust/security]], [[code/rust/violations]],
[[code/rust/testing]], [[code/rust/test-gen]], [[code/rust/property-testing]]; Windows [[code/windows/powershell]],
[[code/windows/batch]], [[code/windows/dotnet-testing]].

Every node links back to `code` (not drawn), so losing any one node strands no other ([[skill-authoring]] A29). Check:
`llm-skills-network build --graph --connectivity code`.
