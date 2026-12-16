---
name: code/ast-check
description: AST analysis - bug, security, quality, structure checks on Python source; Rust via clippy lint mapping
invocation: auto
---

# AST Check

Handoff: `next: done`.

**Concept.** A static check reads the source's syntax tree without running it, so it finds a class of defects on every
path at once and costs nothing to repeat. It flags candidates; a person or the next stage decides what each one means.
This node narrows [[code]] to running those checks, and every [[code]] axiom (CD1–CD9) still binds: its output is the
evidence CD9 asks for.

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| AK1 | **Python source is checked with `scripts/ast_checker.py`**, which parses and never imports or runs the code, and needs no dependencies | The run's output is in the result, with the check groups it ran |
| AK2 | **Exit 1 means an error-severity finding**: it blocks until fixed or reported | No run that exited 1 is reported as clean |
| AK3 | **Rust maps the same groups onto clippy**; `ast_checker.py` never runs on `.rs` files. The mapping, command and config live in [references/rust-clippy.md](references/rust-clippy.md) | A Rust check's result shows a `cargo clippy` command, not `ast_checker.py` |
| AK4 | **A finding is a candidate, judged in context**: a security hit is weighed at its use site ([[code/security]] SE3) before it is fixed | Each fixed or dismissed finding says why |
<!-- prettier-ignore-end -->

```bash
python3 ~/.config/harnesses/skills/code/ast-check/scripts/ast_checker.py --check bugs src/
python3 ~/.config/harnesses/skills/code/ast-check/scripts/ast_checker.py src/          # all checks
python3 ~/.config/harnesses/skills/code/ast-check/scripts/ast_checker.py --json src/   # machine-readable
```

`--verbose` adds fix suggestions; `--json` feeds pipelines; `-c underscore` and `-c undefined` run one check.

| Group       | Catches                                                                              |
| ----------- | ------------------------------------------------------------------------------------ |
| `bugs`      | Mutable defaults, unreachable code, bare except, undefined calls, `_func` typos      |
| `security`  | exec/eval, shell=True, yaml.load, pickle, hardcoded secrets, SQL injection           |
| `quality`   | Cyclomatic complexity >10, unused args, >6 returns, nesting >4, eager log formatting |
| `structure` | Constants after class definitions                                                    |

| Rule | In                                                                              | Out                                                                        | Source |
| ---- | ------------------------------------------------------------------------------- | -------------------------------------------------------------------------- | ------ |
| AK1  | `ast_checker.py --check bugs src/` on code that would hit the network on import | `python -c "import src.module"` to "see if it's OK"                        | U      |
| AK2  | Exit 1 on a mutable default: fixed, re-run, exit 0 pasted                       | Exit 1 ignored because "they're just warnings"                             | U      |
| AK3  | `.rs`: `cargo clippy ... -W clippy::correctness -W clippy::suspicious`          | `ast_checker.py` pointed at a Rust crate, finding nothing, reported clean  | U      |
| AK4  | An MD5 hit used as a cache key: dismissed, with that reason                     | The same hit "fixed" by swapping in SHA-256 because the checker flagged it | E      |

Source E for AK4: [[code/security]] SE3 states the same case.

Part of [[code]]: its axioms CD1–CD9 bind this node.
