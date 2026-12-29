---
name: conda/environments
description:
  Conda environments - create, install, export, lock, update, and auto-activate project-local environments with direnv
invocation: auto
---

# Conda Environments

Handoff: `next: done`.

**Concept.** An environment is reproducible when its spec and lockfile are committed and the project-local prefix can be
rebuilt from them at any time. This node narrows [[conda]] to creating, changing, and activating environments, and every
[[conda]] axiom (CO1–CO8) still binds.

## Rules

<!-- prettier-ignore-start -->
| # | Rule | Source |
| --- | --- | --- |
| EN1 | In a project with `.conda/dev`, add a dependency by editing `environment.yaml`, then run `make sync`. A bare `conda install` changes the live environment but not the spec or the lock, which breaks CO6 | U |
| EN2 | The `conda create -n` and `conda install` commands below are for named environments outside a project | U |
<!-- prettier-ignore-end -->

| Rule | In                                                                        | Out                                                        | Source |
| ---- | ------------------------------------------------------------------------- | ---------------------------------------------------------- | ------ |
| EN1  | Add `httpx` under `dependencies:` in `environment.yaml`, then `make sync` | `conda install httpx` with `.conda/dev` active (never)     | U      |
| EN2  | `conda create -n scratch python=3.11` for a throwaway test                | `conda create -n proj` for a project that has `.conda/dev` | U      |

## Project-local environments with direnv

Projects use `.envrc` and direnv for automatic environment activation and sync. [[conda/project-init]] scaffolds this
layout.

| Condition                                       | Action                                           |
| ----------------------------------------------- | ------------------------------------------------ |
| `conda-lock.yaml` missing                       | `make lock` generates it from `environment.yaml` |
| `environment.yaml` newer than `conda-lock.yaml` | `make lock` regenerates the lockfile             |
| `conda-lock.yaml` newer than `.conda/dev/`      | `make env` rebuilds the environment              |
| Everything fresh                                | Instant activation, no rebuilds                  |

Run make targets from the project's top directory, where the Makefile lives:

| Target        | Effect                                 |
| ------------- | -------------------------------------- |
| `make update` | Force: regenerate lock and rebuild env |
| `make sync`   | Update lock and env only if stale      |
| `make lock`   | Always regenerate the lockfile         |
| `make env`    | Always rebuild the environment         |

| Path               | Holds                                  |
| ------------------ | -------------------------------------- |
| `.conda/dev/`      | Project-local environment (gitignored) |
| `.condarc`         | Project-local conda config             |
| `environment.yaml` | Environment definition (committed)     |
| `conda-lock.yaml`  | Locked dependencies (committed)        |
| `Makefile`         | env, lock, sync, update, clean targets |

XDG isolation is optional, for kilo: uncomment the `XDG_CONFIG_HOME` lines in `.envrc` to keep kilo's config inside the
project.

## Commands

For named environments outside a project (EN2).

| Task                     | Command                                                                                             |
| ------------------------ | --------------------------------------------------------------------------------------------------- |
| Create                   | `conda create -n proj python=3.11`                                                                  |
| Install                  | `conda install pkg` (from `defaults`)                                                               |
| Install, not in defaults | `conda install conda-forge::pkg`, never `-c conda-forge pkg` (CO8)                                  |
| PyPI install             | `conda install conda-pypi::pkg`, only when conda-forge lacks it too (CO2)                           |
| Editable                 | `conda pypi install --editable .`                                                                   |
| Export                   | `conda env export --from-history > environment.yaml`                                                |
| Lock                     | `conda-lock -f environment.yaml -p linux-64 -p osx-64`                                              |
| Update                   | `conda env update -f environment.yaml --prune`                                                      |
| Show system constraints  | `conda info`: virtual packages (`__glibc`, `__cuda`, `__osx`, `__archspec`) the solver detects      |
| Activate in PowerShell   | `. (Join-Path $env:CONDA_PREFIX "shell\condabin\conda-hook.ps1"); conda activate $env:CONDA_PREFIX` |

The PowerShell line is for a person at the prompt. An agent runs commands through `crun` (CO4).

```yaml
name: proj
channels:
  - defaults # the only channel listed (CO8)
dependencies:
  - python=3.11
  - numpy=1.26.*
  - pandas>=2.0
  - conda-forge::<pkg> # missing from defaults; only <pkg> comes from conda-forge
  - conda-pypi::<pkg> # missing from defaults and conda-forge
```

## Troubleshooting

| Problem           | Fix                                                                         |
| ----------------- | --------------------------------------------------------------------------- |
| Command not found | Use full path: `$(which cmd)` (CO5)                                         |
| Slow solver       | libmamba is the default solver (conda 23.10+); try `mamba`, a faster solver |
| Dep conflicts     | Fresh env, install one-by-one                                               |
| Package missing   | Try `conda-forge::pkg`, then `conda-pypi::pkg` (CO2, CO8)                   |

[[conda]]
