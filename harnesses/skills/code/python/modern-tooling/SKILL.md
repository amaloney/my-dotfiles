---
name: code/python/modern-tooling
description: Conda-managed Ruff and pyrefly Python tooling
invocation: auto
---

# Python Tooling

Handoff: `next: code/python/structure`.

**Concept.** One fast tool for each job, configured once in `pyproject.toml`, so every machine and every hook gives the
same verdict: Ruff for lint and format, pyrefly for types, prek for pre-commit hooks. This node narrows [[code/python]]
to choosing and configuring those tools, and every [[code]] axiom (CD1–CD9) still binds. How tools are installed and run
belongs to [[conda]]: CO1 (no `pip` or `uv`), CO2 (where a package comes from) and CO4 (run through `crun`). This node
doesn't repeat them.

## Tools

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| MT1 | **Ruff replaces flake8, black, isort and pyupgrade; pyrefly replaces mypy and pyright; prek replaces pre-commit** | No config section or dependency for a replaced tool |
| MT2 | **Security scans use the tools below**: `pip-audit` for dependencies, `detect-secrets` for secrets, Ruff's `S` rules for bandit's lints, `zizmor` for GitHub Actions | A security pass shows output from each tool that applies |
<!-- prettier-ignore-end -->

```bash
crun ruff check .                    # lint
crun ruff check --fix .              # lint + auto-fix
crun ruff format .                   # format
crun ruff check --select I --fix .   # fix imports only
crun pyrefly check .                 # type check
```

`crun` is `~/.config/harnesses/scripts/crun` ([[conda]] CO4).

| Tool             | Purpose                    | Command                      |
| ---------------- | -------------------------- | ---------------------------- |
| `pip-audit`      | Dependency vulnerabilities | `crun pip-audit`             |
| `detect-secrets` | Secrets in code            | `crun detect-secrets scan`   |
| `bandit`         | Security lints             | `crun ruff check --select S` |
| `zizmor`         | GitHub Actions audit       | `zizmor .github/`            |

| Rule | In                                               | Out                                                                  | Source |
| ---- | ------------------------------------------------ | -------------------------------------------------------------------- | ------ |
| MT1  | `[tool.ruff.lint.isort]` for import order        | `[tool.isort]` beside `[tool.ruff]`: two tools disagree on order     | U      |
| MT1  | `crun pyrefly check .` in CI                     | `mypy` in CI and pyrefly in the edit hook, giving different verdicts | U      |
| MT2  | Ruff `S` rules on source, `zizmor` on `.github/` | `bandit` installed as a separate tool next to Ruff's `S` rules       | U      |

## Configuration

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| MT3 | **Dependencies use ranged pins** such as `>=2.32,<3`; never `"*"` | No dependency in `pyproject.toml` is `"*"` or unpinned |
| MT4 | **Ruff selects `["E", "F", "I", "UP", "B", "SIM", "ANN", "ASYNC", "S"]`** | `[tool.ruff.lint] select` is exactly this list |
| MT5 | **Tests relax only what tests need**: Ruff ignores `S101` and `S310` (assert, urlopen) under `tests/**`, and pyrefly ignores errors there | Per-file ignores for `tests/**` list nothing else |
<!-- prettier-ignore-end -->

```toml
[tool.ruff]
target-version = "py312"
line-length = 88

[tool.ruff.format]
quote-style = "double"
indent-style = "space"
line-ending = "auto"

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B", "SIM", "ANN", "ASYNC", "S"]
fixable = ["E", "F", "I"]
unfixable = []

[tool.ruff.lint.isort]
known-first-party = ["<package_name>"]

[tool.ruff.lint.flake8-quotes]
docstring-quotes = "double"

[tool.ruff.lint.pydocstyle]
convention = "google"

[tool.ruff.lint.per-file-ignores]
"tests/**" = ["S101", "S310"]  # assert + urlopen in tests

[tool.pyrefly]
python-version = "3.12"

[tool.pyrefly.overrides]
"tests/**" = { ignore_errors = ["*"] }
```

A full `pyproject.toml`: [references/pyproject.md](references/pyproject.md).

| Rule | In                              | Out                                                       | Source |
| ---- | ------------------------------- | --------------------------------------------------------- | ------ |
| MT3  | `requests>=2.32,<3`             | `requests = "*"`: the next major release breaks the build | U      |
| MT5  | `"tests/**" = ["S101", "S310"]` | `"tests/**" = ["S", "ANN", "B"]`: tests stop being linted | U      |

[[code/python/structure]]

Part of [[code]]: its axioms CD1–CD9 bind this node.
