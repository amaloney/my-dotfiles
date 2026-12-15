---
name: conda/anaconda-tools
description: Anaconda enterprise tooling - auth, client, audit, linter, menuinst, constructor, aggregate, PBP
invocation: auto
---

# Anaconda Enterprise Tools

Handoff: `next: done`.

> **Held for review** (todo.md, "Company names: held decisions"). Moved unchanged from `conda-anaconda-tools`. Each
> section carries a flag for the user to decide on. Flags: **[N]** names a company (axiom CO7), **[I]** may describe
> non-public infrastructure, **[P]** a public open-source tool, likely safe to keep under a neutral name. Until decided,
> no new content goes in this node.

## anaconda-auth (Login/Tokens)

**Flag: [N] [P]**

| Variable                                | Description                      |
| --------------------------------------- | -------------------------------- |
| `ANACONDA_AUTH_API_KEY`                 | API key (overrides all auth)     |
| `ANACONDA_AUTH_DOMAIN`                  | Domain (default: anaconda.com)   |
| `ANACONDA_AUTH_PREFERRED_TOKEN_STORAGE` | `system` or `anaconda-keyring`   |
| `ANACONDA_AUTH_SSL_VERIFY`              | `true`/`false` or CA bundle path |
| `ANACONDA_AUTH_USE_DEVICE_FLOW`         | Device flow login (no browser)   |

```bash
anaconda login                    # Browser login
anaconda logout
anaconda whoami --at anaconda.com # REQUIRED --at flag in scripts (no --json flag!)
```

## anaconda-client (Upload/Packages)

**Flag: [N] [P]**

| Variable             | Description         |
| -------------------- | ------------------- |
| `ANACONDA_API_TOKEN` | API token for auth  |
| `BINSTAR_API_TOKEN`  | Legacy (deprecated) |

```bash
anaconda upload pkg.tar.bz2
anaconda search pandas
```

## anaconda-anon-usage (Telemetry)

**Flag: [N] [P]**

| Variable                    | Values             | Description         |
| --------------------------- | ------------------ | ------------------- |
| `CONDA_ANACONDA_HEARTBEAT`  | `true`/`false`/URL | Heartbeat telemetry |
| `CONDA_ANACONDA_ANON_USAGE` | `true`/`false`     | Anonymous usage     |
| `ANACONDA_ANON_USAGE_DEBUG` | (presence)         | Debug output        |

**Suppress heartbeat during activation (before login):**

```batch
SET "CONDA_ANACONDA_HEARTBEAT=false"
```

## anaconda-audit (CVE Scanning)

**Flag: [N] [I]** (verify the tool is public; the PSM site variable points at a self-hosted product)

```bash
anaconda audit scan                    # Current env
anaconda audit scan --name myenv       # Specific env
anaconda audit scan --json             # JSON output
ANACONDA_AUDIT_API_SITE='site' anaconda audit scan  # Use PSM
```

## conda-repo-cli (PSM)

**Flag: [N] [I]** (self-hosted product; the domain below is a placeholder)

```bash
conda repo login / logout / whoami
conda repo channel list
conda repo search <pkg>
conda repo upload <file>
conda repo cves
```

Config: `~/.anaconda/config.toml`:

```toml
default_site = "self-hosted"
[sites."self-hosted"]
domain = "psm.company.com"
```

## anaconda-linter (Recipe Validation)

**Flag: [N] [P]** (the `AGGREGATE_ROOT` path assumes the aggregate checkout below)

```bash
cd ${AGGREGATE_ROOT:-~/recipes/aggregate} # Need conda_build_config.yaml
conda-lint -v ../feedstock-name        # Lint recipe
conda-lint --severity ERROR path/      # Only errors
conda-lint -f path/                    # Auto-fix
```

Skip lints in meta.yaml:

```yaml
extra:
  skip-lints: [unknown_selector, invalid_url]
```

## menuinst (Shortcuts)

**Flag: [P]**

```python
import menuinst
menuinst.install(r'C:\path\menu.json', prefix=r'C:\Anaconda')
menuinst.install(r'C:\path\menu.json', prefix=r'C:\Anaconda', remove=True)
```

Template vars: `{{ PREFIX }}` `{{ MENU_DIR }}` `{{ PYTHON }}` `{{ BIN_DIR }}`

## constructor (Installer Building)

**Flag: [P]**

**extra_files gotcha:** copy to PREFIX root (not final location), then move in post-install.bat (after packages).

## Environment Logging

**Flag: [N] [I]** (verify the env-log plugin is public)

| Variable                  | Values                                      | Description     |
| ------------------------- | ------------------------------------------- | --------------- |
| `ANACONDA_ENV_LOG_ACTION` | `none`/`print`/`local-dir`/`anaconda.cloud` | Log destination |
| `ANACONDA_ENV_LOG_DIR`    | path                                        | Local log dir   |

```bash
conda env-log compliance --name myenv --json  # Check policy
```

## Cloud Storage (FSSpec)

**Flag: [N] [I]** (verify the `anaconda://` fsspec backend is public)

```python
import pandas as pd
df = pd.read_csv('anaconda://owner/project/data.csv')
```

URI: `anaconda://<owner>/<project>[#checkpoint]/path[#revision]`

## Aggregate Repository

**Flag: [N] [I]** (the repo may be public; how the company uses it is internal practice)

Anaconda maintains `aggregate` repo:

- Global `conda_build_config.yaml` with standard pins
- Submodules for all feedstocks
- Run `conda build` from aggregate root to use global cbc

## Feedstock Structure

**Flag: [P]** (generic conda layout; could move to [[conda/packaging]])

```
<package>-feedstock/
├── recipe/
│   ├── meta.yaml
│   ├── build.sh
│   ├── bld.bat
│   └── conda_build_config.yaml  # optional local overrides
├── ci_support/
└── README.md
```

## Package Build Platform (PBP)

**Flag: [N] [I]** (internal CI/CD: workers, release API, staging; strongest candidate to remove)

Internal CI/CD:

- Taskcluster workers for linux-64, linux-aarch64, osx-arm64, win-64
- Release API for build management
- Channel staging before release
- Supports CUDA builds

## AnacondaRecipes

**Flag: [N] [I]** (the GitHub org is public; the fork-and-repin practice is internal)

GitHub org hosting feedstocks. Often forked from conda-forge with:

- Different pinnings
- Build number alignment
- Recipe modifications for defaults channel

[[conda]]
