---
name: code/hygiene
description: Focused code hygiene for Python and Rust
---

# Code Hygiene Skill

Input: artifact path(s) + scope. Output: status, path, and next stage (`next: done` for `focused`).

**Concept.** Hygiene makes code easier to read without changing what it does: names, visibility, structure and types. A
change that alters behavior isn't hygiene, however small, so it stops the pass. This node narrows [[code]] to cosmetic
and structural cleanup after [[code/bug]], and every [[code]] axiom (CD1–CD9) still binds. Hooks run `style_gates.py` on
Python automatically; this node covers full reviews and the cases the hooks can't see.

## Scope

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| HY1 | **Never change behavior**. A fix that would alter behavior stops the pass and is reported instead | Tests and outputs are identical before and after; behavior changes appear only as reports |
| HY2 | **`focused` scope**: one trivial single-file fix and a targeted check, then `next: done`. Skip unrelated leaves and broad lint or test stages | A `focused` run touches one file and runs one check |
| HY3 | **`full` scope**: read the leaves that apply, run the language gate, then hand off to testing | A `full` run's result includes the gate's output and a testing handoff |
| HY4 | **Read only the leaves needed for actual findings** (table below) | Every leaf read matches a finding's concern |
| HY5 | **Fix hook findings as they appear**; suppress one only when it's intentional, with the reason on the suppression | Every `style:allow` or `noqa` in the diff carries a reason |
<!-- prettier-ignore-end -->

| Concern                    | Python                    | Rust                    |
| -------------------------- | ------------------------- | ----------------------- |
| Private names / visibility | [[code/python/naming]]    | [[code/rust/structure]] |
| Naming                     | [[code/python/naming]]    | [[code/rust/naming]]    |
| Structure                  | [[code/python/structure]] | [[code/rust/structure]] |
| Types                      | (hook: pyrefly)           | [[code/rust/types]]     |

Language gates:

- Python: hooks run `style_gates.py` after every edit (naming, private, wrapper, comment, docstring) and at stop, which
  adds a reuse check against the code index and pyrefly.
- Rust:
  `cargo fmt --check && cargo clippy --all-targets -- -D warnings -W clippy::pedantic -A clippy::module_name_repetitions -A clippy::must_use_candidate -A clippy::missing_errors_doc`.

| Rule | In                                                                     | Out                                                                              | Source |
| ---- | ---------------------------------------------------------------------- | -------------------------------------------------------------------------------- | ------ |
| HY1  | A typo in a ported error message left byte-identical, marked `# sic`   | The typo "fixed": golden tests pin the message text, so the fix changed behavior | E      |
| HY2  | Rename one private helper, run that file's tests, `next: done`         | Rename one helper, then run the whole lint and test suite and read every leaf    | U      |
| HY4  | A naming finding in Rust: read [[code/rust/naming]] only               | Read all four leaves for both languages before looking at the diff               | U      |
| HY5  | `# style:allow  public parser shared by brief, concept_map, and tests` | A bare `# noqa` that silences the finding with no reason                         | E      |

## Preserve

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| HY6 | **Never remove imports inside `if TYPE_CHECKING:`**. They break circular imports at runtime while keeping the type hints | No line inside a `TYPE_CHECKING` block is deleted as "unused" |
| HY7 | **Rename identifiers, never literals**: strings that tests or a ported contract pin stay byte-identical | No string literal changes in a hygiene diff |
| HY8 | **Type annotations state what the code actually returns**: a generator fixture is annotated `Iterator[T]`, not `T` | Every `yield` fixture's return annotation is an iterator type |
<!-- prettier-ignore-end -->

```python
# Preserve: used only for type hints; removing it brings back the circular import
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from package.module import SomeClass
```

| Rule | In                                                                          | Out                                                                                         | Source |
| ---- | --------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------- | ------ |
| HY6  | `from package.module import SomeClass` kept inside `if TYPE_CHECKING:`      | The import removed as unused: the circular import comes back at runtime                     | U      |
| HY7  | `msg = "To be implemnted by the inheriting class."  # sic: ported contract` | The literal corrected to "implemented", breaking the parity tests                           | E      |
| HY8  | `def mock_get() -> Iterator[MagicMock]:` on a `yield` fixture               | `def mock_get() -> MagicMock:` on the same fixture: the lint stays green, the type is wrong | E      |

Source E: each pair is saved in [patterns.md](patterns.md). Read or save pattern memory only when it's relevant or
novel.

Part of [[code]]: its axioms CD1–CD9 bind this node.
