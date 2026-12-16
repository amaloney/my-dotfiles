---
name: code/rust/testing
description: Rust testing core - unit/integration/doc tests, assertions, nextest, rstest fixtures
invocation: auto
---

# Rust Testing Core

Handoff: `next: verify`.

**Concept.** A Rust test is worth keeping when it runs fast in isolation, lives where it can see exactly what it tests,
and says what it observed when it fails. This node narrows [[code/rust]] to writing and running tests, and every
[[code]] axiom (CD1–CD9) still binds. Property tests go to [[code/rust/property-testing]]; generating many tests at once
goes to [[code/rust/test-gen]].

## Running tests

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| TR1 | **Run the narrowest target while iterating**: one crate and one test or binary, never the whole workspace. The full suite runs once, at verify green ([[code/test-driven-development]] TD6) | No mid-iteration run is a bare `cargo test` or `cargo nextest run` at the workspace root |
| TR2 | **Doctests run separately**: `cargo test -p <crate> --doc`, because nextest doesn't run them | A crate with doc examples has a `--doc` run in the result |
<!-- prettier-ignore-end -->

```bash
cargo nextest run -p <crate> -E 'test(parse_header)'     # name filter (substring)
cargo nextest run -p <crate> -E 'binary(integration)'    # one tests/integration.rs binary
cargo test -p <crate> parse_header                       # without nextest
cargo test -p <crate> --doc                              # doctests (nextest does not run them)
```

Add `-- --nocapture` (cargo test) or `--no-capture` (nextest) to see `println!`/`dbg!` output.

<!-- prettier-ignore-start -->
| Rule | In | Out | Source |
| --- | --- | --- | --- |
| TR1 | `cargo nextest run -p parser -E 'test(parse_header)'` while fixing | `cargo test` at the workspace root after every edit | U |
| TR1 | Conflict with TD6 settled: narrow while iterating, full suite once at green; recorded in both nodes | The full suite skipped at the end because TR1 said "never the workspace" | U |
| TR2 | `cargo nextest run -p parser` then `cargo test -p parser --doc` | nextest green, reported as "all tests pass", with the doctests never run | U |
<!-- prettier-ignore-end -->

## Where tests live

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| TR3 | **A test lives where it sees what it tests** (table below): private items in a `#[cfg(test)] mod tests` at the end of the file, public API in `tests/<area>.rs`, usage on `pub` items as doc examples | No integration test reaches a private item; no unit test sits outside its file |
| TR4 | **A binary's logic lives in `lib.rs`** so integration tests can reach it ([[code/rust/org]]) | `main.rs` holds only argument parsing and a call into the library |
<!-- prettier-ignore-end -->

| Kind        | Location                                                  | Sees                            |
| ----------- | --------------------------------------------------------- | ------------------------------- |
| Unit        | `#[cfg(test)] mod tests` at end of the file               | private items (`use super::*;`) |
| Integration | `tests/<area>.rs` (shared helpers: `tests/common/mod.rs`) | public API only                 |
| Doc         | `///` examples on `pub` items                             | public API; doubles as docs     |

| Rule | In                                                                | Out                                                            | Source |
| ---- | ----------------------------------------------------------------- | -------------------------------------------------------------- | ------ |
| TR3  | A private helper tested in `mod tests` with `use super::*;`       | The helper made `pub` so `tests/helpers.rs` can call it        | U      |
| TR4  | `main.rs` calls `app::run(args)`; `tests/cli.rs` calls `app::run` | All logic in `main.rs`, so only a subprocess test can reach it | U      |

## Assertions

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| TR5 | **Pick the assertion that shows the difference** (table below): `assert_eq!` for values, `matches!` for shapes, a tolerance for floats, a snapshot for large output | No float is compared with `==`; no large struct is compared field by field |
| TR6 | **A bare `assert!` carries a message** saying what was observed | Every `assert!(...)` without `_eq` has a format message |
| TR7 | **Test a `Result` rather than a panic**: `#[should_panic]` only when the API panics by contract, and then with `expected =` | Every `#[should_panic]` names its expected message |
| TR8 | **A test that uses `?` returns `Result`** instead of unwrapping every step | No test chains several `.unwrap()` calls where `?` would do |
<!-- prettier-ignore-end -->

| Need                  | Use                                                                           |
| --------------------- | ----------------------------------------------------------------------------- |
| Equality (shows diff) | `assert_eq!(actual, expected)`, `pretty_assertions` for big structs           |
| Enum variant / shape  | `assert!(matches!(value, Pattern { .. }))`                                    |
| Float                 | `assert!((actual - expected).abs() < 1e-9)`                                   |
| Panic expected        | `#[should_panic(expected = "index out of range")]`; prefer testing a `Result` |
| Large output          | `insta::assert_snapshot!` / `assert_debug_snapshot!`                          |

```rust
#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_valid_header() {
        let header = Header::parse("v=2").unwrap();
        assert_eq!(header.version, 2);
    }

    #[test]
    fn rejects_empty_input() {
        let error = Header::parse("").unwrap_err();
        assert!(matches!(error, ParseError::Empty), "got {error:?}");
    }

    #[test]
    fn returns_result() -> Result<(), ParseError> {   // `?` inside tests
        assert_eq!(Header::parse("v=3")?.version, 3);
        Ok(())
    }
}
```

| Rule | In                                                             | Out                                                                      | Source |
| ---- | -------------------------------------------------------------- | ------------------------------------------------------------------------ | ------ |
| TR5  | `assert!((ratio - 0.3).abs() < 1e-9)`                          | `assert_eq!(ratio, 0.3)`: fails on `0.30000000000000004`                 | U      |
| TR6  | `assert!(matches!(error, ParseError::Empty), "got {error:?}")` | `assert!(matches!(error, ParseError::Empty))`: fails with no value shown | U      |
| TR7  | `Header::parse("").unwrap_err()` matched against `Empty`       | `#[should_panic]` with no `expected`, passing on any panic               | U      |

## Fixtures and isolation

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| TR9 | **Repeated setup or tables of cases use `rstest`** (`#[fixture]`, `#[case]`), the pytest-fixture analogue | No test file copies the same setup into three or more tests |
| TR10 | **Files go in a `tempfile::TempDir`** (deleted on drop), never a fixed path under `/tmp` | No test writes to a hard-coded path |
| TR11 | **Tests never mutate `std::env`**: it is process-global and races under the parallel runner. Inject config instead | No `env::set_var` or `remove_var` in test code |
<!-- prettier-ignore-end -->

```rust
use rstest::{fixture, rstest};

#[fixture]
fn registry() -> Registry { Registry::with_defaults() }

#[rstest]
#[case("v=1", 1)]
#[case("v=42", 42)]
fn parses_versions(registry: Registry, #[case] input: &str, #[case] expected: u32) {
    assert_eq!(registry.parse(input).unwrap().version, expected);
}
```

| Rule | In                                                        | Out                                                                   | Source |
| ---- | --------------------------------------------------------- | --------------------------------------------------------------------- | ------ |
| TR9  | One `#[rstest]` with four `#[case]` rows                  | Four near-identical `#[test]` functions                               | U      |
| TR10 | `let dir = TempDir::new()?; dir.path().join("out.json")`  | `File::create("/tmp/out.json")`: collides when tests run in parallel  | U      |
| TR11 | `Config { api_url: "http://localhost".into() }` passed in | `env::set_var("API_URL", ...)` in one test, read by another at random | U      |

## Not yet covered

Mocking (`mockall`), async (`#[tokio::test]`), BDD (`cucumber`): see the [[code/rust]] router's "Not yet covered" note.

Part of [[code]]: its axioms CD1–CD9 bind this node.
