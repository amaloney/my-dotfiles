---
name: conda/packaging
description: Conda package building - recipes, dependencies, pinnings, troubleshooting
invocation: auto
---

# Conda Package Building

Handoff: `next: done`.

**Concept.** A conda package is correct when its recipe declares exactly what it links and imports. Its pins come from
the ecosystem's run_exports, not from hand-tuning. This node narrows [[conda]] to building packages with conda-build,
and every [[conda]] axiom (CO1–CO7) still binds. Build failures in a loop go to [[code/build-watch-fix]].

## Recipe Skeleton

<!-- prettier-ignore-start -->
```yaml
package:
  name: mypackage
  version: "1.0"

source:
  url: https://...
  sha256: ...

build:
  number: 0
  script: pip install . --no-deps --no-build-isolation -vv

requirements:
  build:
    - {{ compiler('c') }} # if compiled
    - {{ stdlib('c') }} # if compiled
  host:
    - python
    # linked C libraries go here, pinned per PK1
  run:
    - python

test:
  imports:
    - mypackage
  requires:
    - pip
  commands:
    - pip check

about:
  home: https://...
  license: MIT
  license_family: MIT
  summary: ...
```
<!-- prettier-ignore-end -->

**pip install flags** (mandatory): `--no-deps` (conda manages deps), `--no-build-isolation` (PEP 518 deps already in
host). Inside a recipe's build script, `pip` is conda-build's installer, not the direct dependency manager CO1 forbids
(the CO1 example in [[conda]]).

## Pin-Policy Invariants

| #   | Rule                                                                                                        |
| --- | ----------------------------------------------------------------------------------------------------------- |
| PK1 | Host pinnings: exact versions, no comparison operators, except keys in `conda_build_config.yaml` (implicit) |
| PK2 | `run_exports` on host deps auto-populates `run:`; never hand-pin what a host dep already covers             |
| PK3 | A C/C++ library you package sets its own `run_exports` pin to major or `x.x`                                |
| PK4 | NumPy (C API): `numpy {{ numpy }}` in host, `pin_compatible` in run                                         |
| PK5 | `run_constrained` for conflicts (`pkg <0`) and optional features (`opt >=2.0`), never to force installs     |
| PK6 | Never suppress overlinking: add the missing dep. Overdepending may be suppressed with justification         |

## Top-5 Common Errors

| Error               | One-line fix                                                |
| ------------------- | ----------------------------------------------------------- |
| Hunk FAILED         | Regenerate patch against current source version             |
| Checksum mismatch   | Verify sha256 matches the downloaded tarball                |
| UnsatisfiableError  | `conda create -n test --dry-run pkg=ver` to debug conflict  |
| Overlinking         | Add the linked library to `run:` (or upstream run_exports)  |
| ModuleNotFoundError | Dep in wrong section (host vs run vs test/requires) or typo |

## References

| Topic                                                           | File                                                           |
| --------------------------------------------------------------- | -------------------------------------------------------------- |
| Recipe structure, noarch, multi-output, requirements, compilers | [references/recipe.md](references/recipe.md)                   |
| Pinnings, run_exports, cbc.yaml, platform selectors             | [references/pinnings.md](references/pinnings.md)               |
| Testing, patches                                                | [references/testing-patches.md](references/testing-patches.md) |
| GPU (CUDA/Metal), OpenMP                                        | [references/platforms.md](references/platforms.md)             |
| Common errors, linter rules                                     | [references/errors-lint.md](references/errors-lint.md)         |
| conda-build CLI, crm, verification                              | [references/tools.md](references/tools.md)                     |

Recipe linting with `conda-lint` and feedstock layout: [[conda/anaconda-tools]]. Fresh environments for testing a built
package: [[conda/environments]].

[[conda]]
