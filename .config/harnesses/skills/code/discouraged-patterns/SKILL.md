---
name: code/discouraged-patterns
description: AI code smells - patterns that look careful but add noise or hide bugs
invocation: auto
keywords: [code review, slop, anti-pattern, smell]
---

# Discouraged Patterns (Code)

Handoff: `next: done`.

**Concept.** Some patterns score well in RLHF but make code worse. Models add the _look_ of care (try/except, named
constants, docstrings) where it does nothing, and that noise hides the code that matters or the bug underneath. A
pattern is a smell when it has no reason specific to this code: ask what would break without it. This node narrows
[[code]] to reviewing for those smells, and every [[code]] axiom (CD1–CD9) still binds. CD4 (comments) and CD2 (extend
before adding) are the axioms most of these rules narrow.

Hooks enforce DP1 and DP2 (`comment_rule`, `docstring_rule`). The other rules are applied in review.

## Comments

Comments explain _why_ (a constraint, a workaround, a magic number), never _what_ ([[code]] CD4).

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| DP1 | **A docstring that repeats the function name is deleted**, or rewritten to say why | No docstring is the function name turned into a sentence |
| DP2 | **A comment that restates the code is deleted** | No comment can be rebuilt from the line beneath it |
| DP3 | **A comment that claims something checkable is verified or deleted** | Each factual claim in a comment was checked in this change |
<!-- prettier-ignore-end -->

| Rule | In                                                                       | Out                                          | Source |
| ---- | ------------------------------------------------------------------------ | -------------------------------------------- | ------ |
| DP1  | `load_config` with no docstring, or one saying why it reads the env last | `def load_config(): """Load the config."""`  | U      |
| DP2  | `# Copied: each machine adds its own channels` above a copy step         | `# increment counter` above `i += 1`         | U      |
| DP3  | `# ValueError covers JSONDecodeError`, checked before it was written     | `# thread-safe` on a function nobody checked | E      |

## Single-use abstractions

Pull a helper out at its third use, or sooner only when its name explains intent the code can't
([[code/python/structure]] ST7).

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| DP4 | **A module-level constant used once is inlined** | Every module constant has two or more uses |
| DP5 | **A helper called from one place is inlined**, unless its name explains something the code can't | Every single-caller helper's name says something its body doesn't |
| DP6 | **A wrapper that only rewords an error is deleted** | No function exists only to catch and re-raise with new words |
<!-- prettier-ignore-end -->

| Rule | In                                                                                  | Out                                                                | Source |
| ---- | ----------------------------------------------------------------------------------- | ------------------------------------------------------------------ | ------ |
| DP4  | `timeout=30` written at its one call                                                | `DEFAULT_FETCH_TIMEOUT = 30` defined at the top, used once         | U      |
| DP4  | Python too: [[code/python/structure]] ST11 inlines a value used once                | ST11 read as "every constant at the top", overriding DP4           | U      |
| DP4  | Rust too: [[code/rust/org]] RO2 inlines `Duration::from_secs(30)` used once         | RO2 read as "every constant at the module top", overriding DP4     | U      |
| DP4  | C++ too: [[code/cpp]] CP17 makes `kBufferSize` `constexpr` only when it has 2+ uses | CP17 read as "every literal becomes a `constexpr`", overriding DP4 | U      |
| DP5  | `is_retryable(status)` kept: the name says more than `status in {...}`              | `_build_url(base, path)` returning `f"{base}/{path}"`, called once | U      |

## Error handling

Ask how the code could fail and what the caller sees when it does. When the caller is a person (a dialog, an error
message, CLI output), the message is part of the failure path: apply [[writing/ui-messages]] M1–M8.

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| DP7 | **Every try/except is justified by how the code inside can fail**; `except Exception` around code that can't fail is removed | Each `except` names the failure it handles |
| DP8 | **A timeout raises, or returns the sentinel the caller already expects**; never `None` | No timeout path returns `None` to a caller that doesn't check for it |
| DP9 | **A required dependency is imported plainly**; no `try: import X / except ImportError` | `ImportError` is caught only for optional dependencies |
| DP10 | **A caught error is re-raised, or the reason it isn't is stated** | No catch-and-log block ends without `raise` or a comment saying why |
<!-- prettier-ignore-end -->

| Rule | In                                                         | Out                                                               | Source |
| ---- | ---------------------------------------------------------- | ----------------------------------------------------------------- | ------ |
| DP7  | `except (OSError, ValueError):` around a fetch and a parse | `try: total = a + b / except Exception: log(...)`                 | E      |
| DP9  | `import polars as pl` in a module that needs Polars        | `try: import polars as pl / except ImportError: pl = None`        | U      |
| DP10 | `except OSError: log.warning(...); raise`                  | `except OSError as e: log.error(e)`, then the function carries on | U      |

## Duplication

Fix the one helper; don't keep two ([[code]] CD2).

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| DP11 | **Search before adding**: query [[code-index]] `find_duplicates()` and use the existing helper, fixing it if needed | The change adds no function that duplicates one the index returns |
| DP12 | **Logic lives in one place**: the same regex, parsing or constants in several files move to one source | `grep` for the pattern finds one definition |
| DP13 | **One representation per data shape**: no parallel classes for the same data | No TypedDict and dataclass, or two aggregation classes, describe the same thing |
<!-- prettier-ignore-end -->

| Rule | In                                                             | Out                                                             | Source |
| ---- | -------------------------------------------------------------- | --------------------------------------------------------------- | ------ |
| DP11 | A new parameter on the existing `load_collections()`           | `load_collections_v2()` beside it                               | U      |
| DP12 | `RULE_ID_RE` defined once in `brief.py`, imported where needed | The same rule-ID regex pasted into three scripts                | E      |
| DP13 | One dataclass for a row                                        | A TypedDict and a dataclass for the same row, converted between | U      |

## Symptom vs root cause

Trace the problem to where it starts and fix it there.

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| DP14 | **Fix the output at its source**, not at every caller | No fix repeats the same correction at several call sites |
| DP15 | **Fix the code, not the test's expected value** | No expected value changes to match output nobody checked |
| DP16 | **No guard for a state that can't happen** | Every `is not None` or similar guard has a path where the value can actually be missing |
<!-- prettier-ignore-end -->

| Rule | In                                                    | Out                                                   | Source |
| ---- | ----------------------------------------------------- | ----------------------------------------------------- | ------ |
| DP14 | The producer strips the trailing newline once         | `.strip()` added at every call site                   | U      |
| DP15 | The parser fixed so the test's expected value appears | The expected value changed to match the wrong output  | U      |
| DP16 | No check on a value the constructor always sets       | `if x is not None:` around a value that is always set | U      |

## Strings

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| DP17 | **Multiline messages are concatenated with explicit `\n`**, never triple-quoted or f-strings with embedded newlines | No triple-quoted string builds a message |
<!-- prettier-ignore-end -->

Explicit `\n` makes the whitespace visible. A triple-quoted string hides leading and trailing newlines and makes the
indentation ambiguous.

```python
# In
message = (
    f"Error in '{name}'\n\n"
    "To fix:\n"
    "  1. Do this\n"
    "  2. Do that\n"
)

# Out
message = f"""
Error in '{name}'

To fix:
  1. Do this
  2. Do that
"""
```

| Rule | In                                    | Out                                                               | Source |
| ---- | ------------------------------------- | ----------------------------------------------------------------- | ------ |
| DP17 | The parenthesized concatenation above | The triple-quoted f-string above: it starts with a hidden newline | U      |

## Structure

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| DP18 | **Imports go at the top**, unless a stated reason keeps one inside a function | Each function-level import has a comment saying why |
| DP19 | **A module is ordered imports, constants, functions, classes** | No class appears above the constants or functions it uses |
| DP20 | **A utility file over 500 lines is split by domain** | No utility module exceeds 500 lines |
| DP21 | **One spelling per name**: pick one and rename every use | No two spellings of the same name in the codebase |
<!-- prettier-ignore-end -->

| Rule | In                                                      | Out                                              | Source |
| ---- | ------------------------------------------------------- | ------------------------------------------------ | ------ |
| DP18 | An import inside a function, commented "breaks a cycle" | An import inside a function, no reason given     | U      |
| DP21 | `font_size` everywhere                                  | `font_size` in one module, `fontsize` in another | U      |

## Review

Before approving AI-generated code, run DP11, DP3, DP7, DP4–DP5 and DP14 in that order: existing function, comment
claims, every try/except, single-use constants and helpers, root cause or symptom.

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| DP22 | **If most lines need fixing, start over** rather than patching | The review records "start over" when over half the lines have findings |
<!-- prettier-ignore-end -->

| Rule | In                                                | Out                                          | Source |
| ---- | ------------------------------------------------- | -------------------------------------------- | ------ |
| DP22 | Rewrite a function where most lines had a finding | Twenty review comments on a 30-line function | U      |

Lints that catch some of these:

| Lint      | Catches                         |
| --------- | ------------------------------- |
| `BLE001`  | `except Exception` (DP7)        |
| `PLC0415` | imports inside functions (DP18) |
| `# noqa`  | review every instance           |

Naming, types and structure fixes found in the same pass go to [[code/hygiene]].

Part of [[code]]: its axioms CD1–CD9 bind this node.
