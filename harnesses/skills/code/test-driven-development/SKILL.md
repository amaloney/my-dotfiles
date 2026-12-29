---
name: code/test-driven-development
description: Write failing test before production code - red-green-refactor
invocation: auto
adapted-from: obra/superpowers v6.4.2 (MIT)
---

# Test-Driven Development

Handoff: `next: code/bug`.

**Concept.** A test proves something only if it was seen to fail first: a test that has never failed may not be testing
the behavior at all. So the test comes first, fails for the expected reason, and then the least code that makes it pass
is written. This node narrows [[code]] to adding behavior, and every [[code]] axiom (CD1–CD9) still binds; it is CD8
worked out step by step.

## Iron law

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| TD1 | **No production code without a failing test first.** Code written before its test is deleted and started again: not kept "as a reference", not adapted while writing tests | Every new function's test was run red before the function existed |
| TD2 | **Exceptions only with the user's OK**: throwaway prototypes, generated code, config files | Each untested addition names the exception and the user's OK |
<!-- prettier-ignore-end -->

| Excuse                         | Why it doesn't hold                                        |
| ------------------------------ | ---------------------------------------------------------- |
| "Too simple to test"           | Simple code breaks. The test takes 30 seconds              |
| "I'll test after"              | A test written after proves nothing: you never saw it fail |
| "Manually tested already"      | No record, no re-run, easy to forget cases                 |
| "Deleting X hours is wasteful" | Sunk cost. Keeping untrusted code is the waste             |
| "TDD is dogmatic"              | It catches bugs before commit and makes refactoring safe   |
| "Explore first"                | Fine: throw the exploration away, then start with a test   |

| Rule | In                                                          | Out                                                    | Source |
| ---- | ----------------------------------------------------------- | ------------------------------------------------------ | ------ |
| TD1  | The retry test written, run red, then the retry loop        | The retry loop written first, then a test fitted to it | U      |
| TD2  | A generated lockfile committed untested, with the user's OK | A "config-like" helper module skipped as config        | U      |

## Red, green, refactor

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| TD3 | **Red: one minimal test** for one behavior, with a clear name, against the real code (mocks only if unavoidable) | Each new test asserts one behavior |
| TD4 | **Verify red: run it.** It fails (not errors) for the expected reason, the feature missing and not a typo. A test that passes at once tests existing behavior: fix the test | The red run's failure message is shown and names the missing behavior |
| TD5 | **Green: the simplest code that passes.** No extra features, no "while I'm here" | Every changed line is needed by the red test |
| TD6 | **Verify green on the full suite**, not just the new file; every other red test is reported and fixed now | The full-suite output is shown; no failure is left unreported |
| TD7 | **Refactor only while green**: remove duplication, improve names, extract helpers. No new behavior | Tests are green before and after each refactor |
| TD8 | **A good test names the break it catches and exercises the real thing** ([references/good-tests.md](references/good-tests.md)) | Each test's name says what breakage it catches |
| TD10 | **Expected values come from the spec or an independent calculation**, never from running the code under test: an expectation copied from the output is an answer-key leak ([[models/holdout]] HO7) | Each expected value can be traced to the spec, a hand calculation, or a reference implementation |
<!-- prettier-ignore-end -->

```typescript
// RED: test('retries failed operations 3 times', ...) — expect(result).toBe('success'); expect(attempts).toBe(3)
// GREEN: for (let i = 0; i < 3; i++) { try { return await fn(); } catch (e) { if (i === 2) throw e; } }
```

<!-- prettier-ignore-start -->
| Rule | In | Out | Source |
| --- | --- | --- | --- |
| TD4 | TypeScript: red with `expected attempts 3, received 1` | Red with `ReferenceError: retyr is not defined`: a typo, not missing behavior | U |
| TD4 | Python: red with `AssertionError: 'success' != None` | Green on the first run, then the implementation written anyway | U |
| TD6 | `pytest` on the whole suite: 42 passed, pasted | Only the new file run; a red test elsewhere scrolled past and not reported | U |
| TD6 | Conflict with [[code/python/testing]] PT1 settled: narrow runs while iterating, the full suite once at green; recorded in both nodes | Every red-green step runs the full suite, burying the one failure | U |
| TD6 | Same settlement with [[code/rust/testing]] TR1: one crate and test while iterating, the workspace once at green | `cargo test` at the workspace root after every edit | U |
| TD6 | Same settlement with [[code/windows/dotnet-testing]] DN7: `dotnet test --filter` while iterating, a bare `dotnet test` once at green | A filtered run reported as the green verification | U |
| TD7 | The duplicated parse lifted into one helper while every test stays green | A new option added during the refactor step | U |
| TD10 | A checksum test whose expected digest was computed with `sha256sum` on the fixture file | The function run once, its output pasted into the assertion: the test now passes on whatever the code does | U |
| TD10 | A gold set's draft signatures written from the request text alone | Draft signatures written while looking at the real signatures: a gain of 0.07 reported as 0.17 | E |
<!-- prettier-ignore-end -->

## Bugs

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| TD9 | **A bug fix starts with a failing test that reproduces the bug**, then runs the cycle; the test proves the fix and prevents regression. Full diagnosis: [[code/debugging]] Phase 5 (DB16) | The diff adds a test that was red on the unfixed code |
<!-- prettier-ignore-end -->

| Rule | In                                                              | Out                                               | Source |
| ---- | --------------------------------------------------------------- | ------------------------------------------------- | ------ |
| TD9  | A test with an empty frame, red with `KeyError`, then the guard | The guard added, with "covered by existing tests" | U      |

## When stuck

| Problem                | Solution                                              |
| ---------------------- | ----------------------------------------------------- |
| Don't know how to test | Write the wished-for API; write the assertion first   |
| Test too complicated   | The design is too complicated: simplify the interface |
| Must mock everything   | The code is too coupled: inject dependencies          |
| Test setup huge        | Extract helpers; still complex → simplify the design  |

## Before done

TD1, TD4 and TD6 hold for every new function: each test was seen red for the expected reason, and the full suite is
green with clean output. Edge cases and errors have tests too.

Part of [[code]]: its axioms CD1–CD9 bind this node.
