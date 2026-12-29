---
name: code/rust/property-testing
description: proptest property-based testing - strategies, shapes, shrinking, regression files
invocation: auto
---

# Property-Based Testing (proptest)

Handoff: `next: done`.

**Concept.** A property test states something that holds for every input and lets the generator hunt for the one input
where it doesn't. It is worth as much as the property is strong and independent of the code it checks. The method is the
same in every language ([[code/python/property-testing]] uses the same shape catalogue); this node narrows [[code/rust]]
to proptest, and every [[code]] axiom (CD1–CD9) still binds.

## Choosing the property

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| RQ1 | **Find the algebraic shape** (table below) before writing the test | Each property test names its shape |
| RQ2 | **Assert the strongest property the code supports**: no panic → invariant → idempotence → roundtrip or oracle. "No panic" alone is fuzzing: use `cargo fuzz` for that | No property test asserts only that the code doesn't panic |
| RQ3 | **Never restate the implementation**: the oracle must be independent of the code under test | No assertion recomputes the result the way the function does |
<!-- prettier-ignore-end -->

| Property       | Formula                  | Where it applies                                    |
| -------------- | ------------------------ | --------------------------------------------------- |
| Roundtrip      | `decode(encode(x)) == x` | serde, parsers/printers, `FromStr`/`Display`        |
| Inverse        | `f(g(x)) == x`           | encrypt/decrypt, compress/decompress                |
| Oracle         | `new(x) == reference(x)` | optimization, rewrite, unsafe fast path vs safe one |
| Idempotence    | `f(f(x)) == f(x)`        | normalization, formatting, dedup                    |
| Invariant      | Holds before and after   | collections, state machines                         |
| Easy to verify | `is_sorted(sort(x))`     | complex algo with cheap checker                     |
| Commutativity  | `f(a, b) == f(b, a)`     | merges, set ops                                     |

| Rule | In                                                            | Out                                                              | Source |
| ---- | ------------------------------------------------------------- | ---------------------------------------------------------------- | ------ |
| RQ2  | `Display`/`FromStr` roundtrip on `Version`                    | `Version::from_str(&s)` only checked not to panic                | U      |
| RQ3  | A SIMD fast path checked against the plain safe loop (oracle) | `prop_assert_eq!(add(a, b), a + b)`: restates the implementation | U      |

## Writing it

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| RQ4 | **Inside `proptest!` use `prop_assert!` and `prop_assert_eq!`**: a plain `assert!` panics and shrinks worse | No plain `assert!` inside a `proptest!` block |
| RQ5 | **Generate valid inputs by construction** (`prop_compose!`, `.prop_map`); `prop_filter` only sparingly, with a reason, since rejections slow the run and can leave only trivial inputs | Every `prop_filter` has a reason string and keeps most inputs |
| RQ6 | **Bound every collection's size** | No `vec(..., 0..)` or other unbounded size |
| RQ7 | **The property itself can't overflow**: use `wrapping_*`/`checked_*` in the oracle, or bound the ranges | No unchecked arithmetic on generated integers in the assertion |
<!-- prettier-ignore-end -->

```rust
use proptest::prelude::*;

proptest! {
    #[test]
    fn display_parse_roundtrip(version in any::<Version>()) {
        let text = version.to_string();
        prop_assert_eq!(text.parse::<Version>().unwrap(), version);
    }

    #[test]
    fn normalize_is_idempotent(input in "\\PC{0,64}") {          // regex strategy: any printable, ≤64 chars
        let once = normalize(&input);
        prop_assert_eq!(normalize(&once), once);
    }
}
```

| Need                    | Strategy                                                                                             |
| ----------------------- | ---------------------------------------------------------------------------------------------------- |
| Any value of a type     | `any::<T>()`; derive with `#[derive(proptest_derive::Arbitrary)]`                                    |
| Bounded numbers         | `0u32..1000`                                                                                         |
| Strings by shape        | regex literal `"[a-z]{1,16}"`                                                                        |
| Collections             | `prop::collection::vec(elem, 0..50)`                                                                 |
| One of                  | `prop_oneof![Just(Mode::A), Just(Mode::B)]`                                                          |
| Composite domain values | `prop_compose! { fn arb_user()(id in 1u64.., name in "[a-z]{3,12}") -> User { User { id, name } } }` |
| Derived constraint      | `.prop_map(...)` / `.prop_filter("reason", ...)`                                                     |

<!-- prettier-ignore-start -->
| Rule | In | Out | Source |
| --- | --- | --- | --- |
| RQ5 | `arb_user()` built with `prop_compose!` from valid parts | `any::<User>().prop_filter("valid", is_valid)`: most cases rejected | U |
| RQ6 | `vec(any::<Entry>(), 0..50)` | `vec(any::<Entry>(), 0..)`: one case runs for minutes | U |
| RQ6 | Differs from [[code/python/property-testing]] PP5 (full ranges by default): sizes are bounded here for runtime, a stated constraint PP5 allows | A Rust collection left unbounded to follow PP5 | U |
| RQ7 | `prop_assert_eq!(sum(&xs), xs.iter().fold(0u64, \|a, x\| a.wrapping_add(*x)))` | `a + b` in the oracle on two `any::<u64>()` values: the test panics on overflow | U |
<!-- prettier-ignore-end -->

## Shrinking and regressions

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| RQ8 | **Commit `proptest-regressions/<module>.txt`**: failures shrink to a minimal case recorded there and replayed first on every run | The regression files are tracked in git |
| RQ9 | **A fixed counterexample also gets an explicit `#[test]`** for the minimized case ([[code/rust/testing]]) | Each fix to a property failure adds a named unit test |
<!-- prettier-ignore-end -->

| Rule | In                                                                   | Out                                                                 | Source |
| ---- | -------------------------------------------------------------------- | ------------------------------------------------------------------- | ------ |
| RQ8  | `proptest-regressions/parse.txt` committed with the fix              | The file gitignored as generated: the bug can come back unnoticed   | U      |
| RQ9  | `#[test] fn parses_empty_version_suffix()` added for the shrunk case | The fix relies only on the regression file to keep the case covered | U      |

Part of [[code]]: its axioms CD1–CD9 bind this node.
