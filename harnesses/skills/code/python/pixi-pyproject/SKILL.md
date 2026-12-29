---
name: code/python/pixi-pyproject
description: Reference for migrating Pixi-based Python projects to Conda
invocation: auto
keywords: ["pixi", "pyproject.toml", "pixi.toml"]
---

# Pixi Project Migration Reference

Handoff: `next: code/python/structure`.

**Concept.** A Pixi project is migrated by reading its declarations and writing their Conda equivalents, never by
running Pixi. The migration is done when Conda alone can rebuild every environment and run every task. This node narrows
[[code/python]] to that legacy migration, and every [[code]] axiom (CD1–CD9) still binds. [[conda]] owns the target: CO1
(Conda only), CO2 (package sources) and CO6 (`environment.yaml` plus a lockfile).

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| PX1 | **Migration only**: never use this node for new work | No new project gains a `[tool.pixi.*]` section |
| PX2 | **Read, don't run**: inspect `pyproject.toml` or `pixi.toml`; never invoke a Pixi command | No `pixi` command appears in the session |
| PX3 | **Every dependency block becomes a Conda environment file**: `[tool.pixi.dependencies]` and each `[tool.pixi.feature.<name>.dependencies]` | Each Pixi dependency appears in an environment file, or is listed as dropped with a reason |
| PX4 | **`[tool.pixi.pypi-dependencies]` is never installed from PyPI as written**: an editable self-install becomes `conda pypi install --editable .`, and every other entry is looked up in the order [[conda]] CO2 sets | Each PyPI entry's new source is named |
| PX5 | **Every task is translated or listed as dropped** | Each `[tool.pixi.tasks]` entry maps to a command, or appears in the dropped list |
| PX6 | **`"*"` specifiers become ranged pins** ([[code/python/modern-tooling]] MT3) | No translated dependency is `"*"` |
| PX7 | **Pixi isn't kept as the environment manager**: when the migration is done, no `[tool.pixi.*]` section or `pixi.lock` is left in use | `rg 'tool\.pixi' pyproject.toml` returns nothing after the migration |
<!-- prettier-ignore-end -->

| Rule | In                                                                                 | Out                                                                       | Source |
| ---- | ---------------------------------------------------------------------------------- | ------------------------------------------------------------------------- | ------ |
| PX2  | Read `[tool.pixi.environments]` to list the environments                           | `pixi install` run "to see what it resolves to"                           | U      |
| PX3  | `feature.dev` (pytest, ruff) becomes the dev environment file                      | Only `[tool.pixi.dependencies]` translated; the dev feature silently lost | U      |
| PX4  | `my-project = { path = ".", editable = true }` → `conda pypi install --editable .` | The same entry kept as a pip editable install                             | U      |
| PX6  | `numpy = "*"` becomes `numpy>=1.26,<3`                                             | `numpy = "*"` copied into `environment.yaml` as `numpy`                   | U      |

## What a Pixi project looks like

```toml
[project]
name = "my-project"
version = "0.1.0"
requires-python = ">= 3.12"

[tool.pixi.workspace]               # [tool.pixi.project] is the deprecated name
channels = ["https://repo.anaconda.com/pkgs/main"]
platforms = ["osx-arm64", "osx-64", "linux-64", "win-64"]

[tool.pixi.dependencies]            # PX3
python = ">=3.12"
numpy = ">=1.26"

[tool.pixi.pypi-dependencies]       # PX4
my-project = { path = ".", editable = true }

[tool.pixi.feature.dev.dependencies] # PX3
pytest = ">=8.0"
ruff = ">=0.4"

[tool.pixi.environments]
default = { solve-group = "default" }
dev = { features = ["dev"], solve-group = "default" }

[tool.pixi.tasks]                   # PX5
test = "pytest tests/"
check = { depends-on = ["lint", "test"] }

[build-system]                      # unchanged by the migration
requires = ["hatchling"]
build-backend = "hatchling.build"
```

Specifiers seen in Pixi files: `">=1.0"`, `">=1.0,<2"`, `"*"` (PX6), `"==1.2.3"`.

[[code/python/modern-tooling]] [[code/python/structure]]

Part of [[code]]: its axioms CD1–CD9 bind this node.
