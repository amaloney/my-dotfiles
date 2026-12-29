---
name: conda/project-init
description: Scaffold a conda project in-place with src-layout, direnv, and pyproject.toml
invocation: manual
allowed-tools:
  - Bash
  - Read
  - Write
---

# Conda Project Init

Handoff: `next: done`.

**Concept.** Scaffolding turns the current directory into a project whose environment rebuilds itself on `cd`. This node
narrows [[conda]] to creating that layout; how the layout behaves afterward is [[conda/environments]].

## When

User asks to:

- "create a new conda project" (in current directory)
- "init conda project"
- "scaffold conda project"

## Quick Path

```bash
~/.config/harnesses/skills/conda/project-init/conda-project-init.sh [name] [--kilo-isolated] [--full-xdg]
```

Run it from inside the project directory (for example `~/projects/my-project`). It runs on macOS, Linux, and Windows
from Git Bash, MSYS2, or Cygwin; it stops with "unsupported OS" anywhere else, including plain PowerShell.

| Argument          | Effect                                                                            |
| ----------------- | --------------------------------------------------------------------------------- |
| `[name]`          | Package name. Optional: defaults to the directory name with hyphens → underscores |
| `--kilo-isolated` | Isolate kilo config to the project                                                |
| `--full-xdg`      | Full XDG isolation (all apps)                                                     |

In directory `my-project/`, running with no arguments creates package `my_project`.

## Result (in current directory)

```
./                          # current directory (e.g., my-project/)
├── .envrc                  # direnv config (auto-activates .conda/dev)
├── .condarc                # project-local conda config
├── .gitignore              # standard ignores
├── Makefile                # make env, make lock, make clean
├── environment.yaml        # conda environment spec (edit this)
├── pyproject.toml          # project metadata, ruff, pytest config (edit this)
├── README.md               # project readme
├── src/
│   └── my_project/         # package name (hyphens → underscores)
│       └── __init__.py     # package with __version__
└── tests/
    ├── __init__.py
    └── test_version.py     # starter test
```

After the scaffold, tell the user these steps:

1. Run `direnv allow`, which auto-activates `.conda/dev` on `cd`.
2. Add dependencies to `environment.yaml`. The lock regenerates on the next `cd`.
3. Fill in the TODO placeholders in `pyproject.toml` (description, authors, license).
4. To refresh without a `cd`, run `make update`, which regenerates the lock and rebuilds the env.

## Templates

Templates live at `~/.config/harnesses/conda/` (part of the harnesses symlink):

| File                  | Purpose                                   |
| --------------------- | ----------------------------------------- |
| `.envrc`              | direnv config with XDG isolation options  |
| `.condarc`            | project-local conda channels and settings |
| `Makefile`            | env, lock, clean targets                  |
| `environment.yaml`    | conda deps with common packages commented |
| `pyproject.toml`      | full config: ruff, pytest, hatch          |
| `.gitignore.template` | comprehensive Python/conda ignores        |

[[conda]]
