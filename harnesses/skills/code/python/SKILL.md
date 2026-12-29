---
name: code/python
description: Routes Python tasks to focused skills
invocation: auto
extensions: [".py"]
keywords: ["python"]
---

# Python Router

Handoff: `next: verify`.

**Concept.** Python code here is written by a delegated implementer that extends what exists, and is held to style by
hooks rather than by review. This router narrows [[code]] to Python: every [[code]] axiom (CD1–CD9) binds every Python
node, and the axioms below add to them. Environments, dependencies and execution follow [[conda]]. It holds no node's
rules; each node below owns its own.

## Axioms: bind every Python node

<!-- prettier-ignore-start -->
| # | Axiom | Source | Hard cutoff (never) |
| --- | --- | --- | --- |
| PY1 | **The main agent routes and doesn't edit `.py` files**; implementation is delegated to the `python-implementer` agent. Stage subagents load only their assigned skill | U | The main agent writing a new module itself |
| PY2 | **The delegation brief carries existing code**: search `code_index.json` for functions with similar names or purposes, list the relevant ones (name and path), and ask for them to be extended rather than replaced (narrows CD2) | U | A brief that asks for a new function with no search done |
| PY3 | **Hook findings are fixed as they appear**; a suppression uses `# style:allow`, `# naming:allow`, `# noqa: CODE` or `# pyrefly: ignore`, with a reason | U | A finding silenced with a bare suppression and no reason |
| PY4 | **The code index is used only when it is already populated**; a gate never builds or refreshes it, and missing or empty means unavailable ([[code-index]]) | U | A gate that runs the indexer to answer one query |
<!-- prettier-ignore-end -->

| Rule | In                                                                       | Out                                                       | Source |
| ---- | ------------------------------------------------------------------------ | --------------------------------------------------------- | ------ |
| PY1  | Main sends `python-implementer` a brief, then reviews its result         | Main opens `cli.py` and adds the subcommand itself        | U      |
| PY2  | "Extend `load_collections()` in `index.py`; it already reads the config" | "Write a function that loads the collections"             | U      |
| PY3  | `# style:allow  public parser shared by brief, concept_map, and tests`   | `# noqa` with no code and no reason                       | E      |
| PY4  | Index missing: the gate reports `unavailable` and carries on             | Index missing: the gate runs a full rebuild, then answers | U      |

Hooks run `style_gates.py` automatically:

- **edit tier**: ruff format/check, naming, private, wrapper, comment, docstring
- **stop tier**: adds the reuse check against code_index, and pyrefly

## Routing

Use every row that applies; follow the user's workflow and the handoff contract.

| Work                                     | Route                                                         |
| ---------------------------------------- | ------------------------------------------------------------- |
| Focused no-behavior, 1-file fix          | [[code/hygiene]], `scope: focused`; targeted check, then done |
| Bug fix                                  | [[code/debugging]] → [[code/test-driven-development]]         |
| Feature/refactor                         | create → [[code/bug]] → [[code/hygiene]] → test → [[verify]]  |
| Tests                                    | [[code/python/testing]] or [[code/python/test-gen]]           |
| Fixtures, `conftest.py`                  | [[code/python/conftest]]                                      |
| Mocks and patches                        | [[code/python/mocking]]                                       |
| Async tests                              | [[code/python/async-testing]]                                 |
| Property-based tests                     | [[code/python/property-testing]]                              |
| Repo/tooling setup                       | [[code/python/repo-init]] or [[code/python/modern-tooling]]   |
| Migrating a Pixi project                 | [[code/python/pixi-pyproject]]                                |
| Polars or DuckDB analysis                | [[code/python/polars]]                                        |
| Security review                          | [[code/security]], then [[code/python/security]]              |
| Naming: variables, constants, underscore | [[code/python/naming]]                                        |
| Structure: imports, layout, exceptions   | [[code/python/structure]]                                     |
| Types: annotations, `->`, Optional       | (hook: pyrefly)                                               |
| Lint                                     | (hook: ruff)                                                  |
