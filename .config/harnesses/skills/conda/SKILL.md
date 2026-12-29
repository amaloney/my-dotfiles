---
name: conda
description:
  The conda concept - Python work whose packages and environments come only from conda, reproducibly. Routes to
  sub-skills that narrow it per task (environments, package building, project scaffolding, vendor tooling)
invocation: auto
keywords:
  [
    "conda",
    "environment.yml",
    "environment.yaml",
    "conda-lock",
    "condarc",
    "direnv",
    "mamba",
    "conda package",
    "conda recipe",
    "meta.yaml",
    "conda-build",
    "pinnings",
    "run_exports",
    "start conda project",
    "new conda project",
    "init conda",
    "create conda project",
    "scaffold conda",
    "anaconda",
    "menuinst",
    "conda constructor",
    "conda-lint",
  ]
---

# Conda

Handoff: `next: done`.

**Concept.** Every package and environment for Python work comes from conda, and every environment can be rebuilt from
committed files. Each node below narrows that space for one task. Only someone editing this skill needs
[[skill-authoring]] ("Hierarchical skills") and its reference case, [[writing]].

## Axioms: bind every node

A node may add constraints, never remove these. Source: U for a user preference, L for a limit of the space, E for
evidence.

<!-- prettier-ignore-start -->
| # | Axiom | Source | Hard cutoff (never) |
| --- | --- | --- | --- |
| CO1 | **Conda only**: no `pip`, `pixi`, `uv`, `venv`, or another environment or dependency manager used directly | U | `pip install requests` into a dev env |
| CO2 | **Provider order**: conda (`defaults`), then conda-forge, then PyPI. Move to the next provider only when the package is missing from the one before; editable self-installs use `conda pypi install --editable .` | U | A package taken from conda-forge or PyPI while `defaults` has it |
| CO3 | **Performance packages always from conda**: numpy, scipy, pandas, sklearn, pytorch, tensorflow, matplotlib, h5py, pyarrow | U | `conda pypi install numpy` |
| CO4 | **Agents run Python tasks through `~/.config/harnesses/scripts/crun <cmd>`**, never `conda run -n` or `conda activate`. `AGENTS.md` owns this rule, and a PreToolUse guard enforces it | U | `conda activate proj && pytest` |
| CO5 | **Full paths outside `crun`**: a command not run through `crun` (CO4) names its interpreter by path, `$(which python)` or `/path/to/env/bin/python` | U | `python script.py` with whatever is on PATH |
| CO6 | **Reproducible**: environments only, lock for production, commit `environment.yaml` and the lockfile | U | A project whose only spec is a live env |
| CO7 | **Proprietary tooling stays out of tracked skills**: [[writing]] W7 binds, and internal build or release details go to a private, untracked location | U | Internal build-farm details in a skill |
| CO8 | **Name the provider per package, never per command**: a package from conda-forge or PyPI is spelled `conda-forge::<pkg>` or `conda-pypi::<pkg>`, in commands and in `environment.yaml`. `-c`/`--channel` and extra entries under `channels:` make the solver pull the package's transitive dependencies from that channel too, replacing ones already installed from `defaults`. A named spec also adds its channel to the whole solve, so an unnamed package missing from `defaults` silently comes from it: name every such package. A brief that hands a subagent a conda command states this rule | U | `conda install -c conda-forge pandas` |
<!-- prettier-ignore-end -->

| Rule | In                                                                       | Out                                               | Source |
| ---- | ------------------------------------------------------------------------ | ------------------------------------------------- | ------ |
| CO1  | `pip install . --no-deps` inside a recipe's build script (conda-build's) | `pip install -e .` in a project's dev env         | U      |
| CO4  | `~/.config/harnesses/scripts/crun pytest`                                | `conda run -n proj pytest`                        | U      |
| CO8  | `conda install conda-forge::<pkg>`, only `<pkg>` from conda-forge        | `conda install -c conda-forge <pkg>` (never)      | U      |
| CO5  | `/path/to/env/bin/python <script>.py` in a Makefile                      | `python <script>.py` in the same Makefile         | U      |
| CO6  | `environment.yaml` and `conda-lock.yaml` committed together              | `environment.yaml` committed, lockfile gitignored | U      |

## Routing

Use every row that applies: the constraints of all the matching nodes intersect.

| Task                                                                             | Node                                                          |
| -------------------------------------------------------------------------------- | ------------------------------------------------------------- |
| Install a package; create, change, lock, export, or auto-activate an environment | [[conda/environments]]                                        |
| Start a new conda project in the current directory                               | [[conda/project-init]]                                        |
| Write or fix a recipe, pin dependencies, build a package                         | [[conda/packaging]]                                           |
| A build fails repeatedly                                                         | [[code/build-watch-fix]] (outside this concept; linked)       |
| Vendor login, upload, audit, `conda-lint`, menuinst, constructor                 | [[conda/anaconda-tools]] (held for review; add nothing to it) |
| Python code itself, not its environment                                          | [[code/python]] (outside this concept; linked)                |

## Regularization

1. A node narrows the space and never widens it. A node that seems to need an exception to an axiom means the axiom
   changes here, with the user.
2. Matching nodes intersect. A new project that adds a PyPI-only dependency follows `project-init` and `environments` at
   once. CO2 decides where the dependency comes from.
3. A conflict between siblings goes to the node more specific to the task, recorded as an example in both nodes.
4. Examples carry their source (U, L, E), and hard cutoffs are marked "never".
5. A rule that binds every node is an axiom (CO). A rule for one node goes in that node's table, with the node's prefix
   (EN, PK) and the next free number.

## Map

```mermaid
flowchart LR
    C[conda] --> EN[environments]
    C --> PI[project-init]
    C --> PK[packaging]
    C --> AT[anaconda-tools]
    PI --> EN
    EN --> PI
    PK --> AT
    AT --> PK
    PK --> EN
    PK --> BWF[build-watch-fix]
```

Every node links back to `conda` (not drawn), so losing any one node strands no other ([[skill-authoring]] A29). Check:
`llm-skills-network build --graph --connectivity conda`.
