---
name: code/debugging
description: Bug diagnosis methodology - feedback loop, reproduce, hypothesise, instrument, fix, cleanup
invocation: auto
adapted-from: obra/superpowers v6.4.2 (MIT)
allowed-tools:
  - Read
  - Grep
  - Glob
  - Bash
---

# Debugging

Handoff: `next: code/test-driven-development`.

**Concept.** A bug is found when a fast, repeatable signal says pass or fail, and a fix is right when it removes the
cause that signal points to. Without the signal, every change is a guess; with it, each hypothesis costs seconds. This
node narrows [[code]] to diagnosing a bug, and every [[code]] axiom (CD1–CD9) still binds; it is CD1 ("debug first")
worked out step by step. Phases run in order.

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| DB1 | **No fix without the root cause**: a fix for a symptom counts as a failure | Every fix names the cause it removes |
| DB2 | **Skip a phase only with a stated reason** | Each skipped phase has its reason in the result |
<!-- prettier-ignore-end -->

| Excuse                 | Why it doesn't hold                 |
| ---------------------- | ----------------------------------- |
| "Simple, skip process" | Simple bugs have causes too         |
| "Emergency"            | Systematic beats thrashing          |
| "Multiple fixes"       | Then no fix can be isolated         |
| "One more" (2+ failed) | Three means an architecture problem |

| Rule | In                                                             | Out                                                      | Source |
| ---- | -------------------------------------------------------------- | -------------------------------------------------------- | ------ |
| DB1  | The parser returns `None` for empty input; fixed in the parser | `.strip()` added at the caller where the crash showed up | U      |
| DB2  | Phase 1 skipped: "the failing CI test is already the loop"     | Phase 3 skipped with no reason, straight to a fix        | U      |

## Phase 0: Triage

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| DB3 | **Run the static checks first**: Python `ast_checker.py --check bugs src/` plus `query_temporal.py impact <fn>`; Rust `cargo clippy -- -W clippy::correctness -W clippy::suspicious` ([[code/ast-check]]) | The triage output is in the result before any hypothesis |
<!-- prettier-ignore-end -->

Language patterns: [references/python.md](references/python.md), [references/rust.md](references/rust.md), and
[[code/bug]] BG5–BG14.

## Phase 1: Build a feedback loop

This is the core of the skill: a fast, deterministic pass/fail signal means the bug is found. No loop, no progress.

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| DB4 | **Build the loop before anything else**, taking the first method in the table below that works | The result names the loop and its method |
| DB5 | **Make it fast and deterministic**: a 2 s deterministic loop beats a 30 s flaky one. A non-deterministic bug runs 100× or under stress | The loop's run time and pass/fail rate are stated |
| DB6 | **Snapshot the environment** to `.harness/debug/<task>/env.txt` (gitignored harness state) | The file exists for the task |
| DB7 | **No loop possible: stop**, list what was tried, and ask the user | No hypothesis is tested without a loop |
<!-- prettier-ignore-end -->

| Priority | Method                                          |
| -------- | ----------------------------------------------- |
| 1        | Failing test (unit/integration/e2e)             |
| 2        | Curl/HTTP script against dev server             |
| 3        | CLI invocation + diff against snapshot          |
| 4        | Headless browser (Playwright/Puppeteer)         |
| 5        | Replay captured trace/payload                   |
| 6        | Throwaway harness (minimal subset, mocked deps) |
| 7        | Property/fuzz loop (1000 random inputs)         |
| 8        | Bisection harness (`git bisect run`)            |

| Rule | In                                                                  | Out                                                         | Source |
| ---- | ------------------------------------------------------------------- | ----------------------------------------------------------- | ------ |
| DB4  | A failing pytest that reproduces the crash, written first           | Reading the code for an hour, then trying a fix             | U      |
| DB5  | An intermittent failure looped 100×: fails 7 of 100                 | One passing run taken as "can't reproduce"                  | U      |
| DB7  | "Tried a test, a CLI diff and a replay; none reproduce. Need logs." | A fix shipped anyway, with no way to tell whether it worked | U      |

## Phase 2: Reproduce

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| DB8 | **The reproduction matches the user's bug**: their description, reproducible across runs (or at a high enough rate), with the exact symptom captured | The captured symptom matches the user's report word for word or value for value |
<!-- prettier-ignore-end -->

| Rule | In                                                      | Out                                                                    | Source |
| ---- | ------------------------------------------------------- | ---------------------------------------------------------------------- | ------ |
| DB8  | The user's `KeyError: 'step'`, reproduced with that key | A nearby `IndexError` reproduced and fixed, while the user's bug stays | U      |

## Phase 3: Hypothesise

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| DB9 | **3–5 ranked, falsifiable hypotheses before testing any**, shown to the user, who often re-ranks or rules some out at once. Form: "If X is the cause, then changing Y makes the bug disappear / changing Z makes it worse" | The list is in the result before the first test |
| DB10 | **After 2 falsified hypotheses, stop**: back to Phase 1 if the loop is too slow, or ask the user if access is the gap | No third hypothesis is tested without that step |
<!-- prettier-ignore-end -->

| Rule | In                                                                                | Out                                                   | Source |
| ---- | --------------------------------------------------------------------------------- | ----------------------------------------------------- | ------ |
| DB9  | "1. Empty frame: an empty input makes it fail, a one-row input passes. 2. … 3. …" | "Probably a race condition," then a fix               | U      |
| DB10 | Two hypotheses falsified, so the 30 s loop is cut to 2 s before a third           | A third, fourth and fifth guess on the same slow loop | U      |

## Phase 4: Instrument

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| DB11 | **One variable at a time**; a debugger beats targeted logs, and never "log everything" | Each instrumented run changes one thing |
| DB12 | **Tag debug logs `[DEBUG-xxxx]`** so cleanup can find them | Every added log line carries the tag |
| DB13 | **Across components, instrument every boundary first** to find the failing layer | Boundary logs exist before any layer's internals are logged |
| DB14 | **Performance: measure, then bisect** | A measurement precedes each performance change |
| DB15 | **"Stop guessing" or "stuck" from the user sends you back to Phase 1** | The next step after that message is loop work |
<!-- prettier-ignore-end -->

Test pollution (a test passes alone and fails in the suite): `scripts/find-polluter.sh` finds the test that leaves the
state behind.

| Rule | In                                                               | Out                                                        | Source |
| ---- | ---------------------------------------------------------------- | ---------------------------------------------------------- | ------ |
| DB11 | A breakpoint on the parse, then one log at the cache read        | `print` added to every function in the module              | U      |
| DB13 | Logs at hook → script → index boundaries; the script layer fails | The index internals logged first, while the hook never ran | U      |

## Phase 5: Fix and regression test

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| DB16 | **The fix goes through [[code/test-driven-development]]**: a failing regression test first, then the fix, then the loop re-run. The test covers the real callers (`query_temporal.py callers`); an input-space bug gets a property test | The regression test was seen failing before the fix |
| DB17 | **Three failed fixes, each revealing a new problem: stop**. The architecture is wrong; take it to the user | No fourth fix attempt in that pattern |
<!-- prettier-ignore-end -->

| Rule | In                                                                         | Out                                               | Source |
| ---- | -------------------------------------------------------------------------- | ------------------------------------------------- | ------ |
| DB16 | A test calling the real `load_collections()` caller, red, then green       | A test of a private helper no real caller reaches | U      |
| DB17 | "Three fixes, three new failures: the cache layer's design is the problem" | A fourth patch on the same layer                  | U      |

## Phase 6: Cleanup

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| DB18 | **Close the loop**: the original repro no longer reproduces, `rg '\[DEBUG-' src/` returns nothing, and the commit message states the hypothesis that held | All three are shown in the result |
<!-- prettier-ignore-end -->

| Rule | In                                                                  | Out                                                 | Source |
| ---- | ------------------------------------------------------------------- | --------------------------------------------------- | ------ |
| DB18 | "Cause: empty frame reaches `.loc[0]`" in the commit, no debug tags | `[DEBUG-4f2a]` lines left in `src/` after the merge | U      |

## References

| Reference                                                                      | Contents                                                           |
| ------------------------------------------------------------------------------ | ------------------------------------------------------------------ |
| [references/python.md](references/python.md)                                   | Python bug patterns                                                |
| [references/rust.md](references/rust.md)                                       | Rust bug patterns                                                  |
| [references/root-cause-tracing.md](references/root-cause-tracing.md)           | Trace bugs backward through the call stack to the original trigger |
| [references/defense-in-depth.md](references/defense-in-depth.md)               | Validate at every layer; make the bug structurally impossible      |
| [references/condition-based-waiting.md](references/condition-based-waiting.md) | Replace arbitrary timeouts with condition polling                  |

Part of [[code]]: its axioms CD1–CD9 bind this node.
