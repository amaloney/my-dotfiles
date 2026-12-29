---
name: code/rust/test-gen
description: Fan-out generate Rust unit/integration/regression/property tests
invocation: manual
---

# Test Generator

Handoff: `next: verify`.

**Concept.** Generating tests in bulk is safe when the work is split so no two agents edit the same file, each agent
writes the kind of test its target needs, and the result is linted and run like any other code. This node narrows
[[code/rust]] to fanning out test generation, and every [[code]] axiom (CD1–CD9) still binds. Each generated test
follows [[code/rust/testing]]; property tests follow [[code/rust/property-testing]].

## Protocol

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| RG1 | **Analyze first**: one agent lists untested `pub` and `pub(crate)` functions as `file:fn:type_needed:shape`, with shape `unit`, `integration` or `property` (roundtrip/invariant) | The generate step starts from that list |
| RG2 | **Split by file ownership**: integration and regression agents each write their own `tests/*.rs` file; unit tests edit source files, so **one agent per source file**, never two on the same file | No two agents' outputs touch the same path |
| RG3 | **Each agent loads the skills for its test type** (table below) | Every agent prompt names its skills |
| RG4 | **Property tests are generated only where an algebraic shape was found** (roundtrip, invariant), by an agent loading [[code/rust/property-testing]] | Each property test names the shape that justified it |
| RG5 | **Verify like any code**: `cargo nextest run -p <crate>`, then `cargo test -p <crate> --doc`; `cargo clippy --all-targets` stays clean, since test code is linted too | All three outputs are in the result |
| RG6 | **A new dev-dependency stops the run** (`rstest`, `proptest`, `tempfile`): report it to the user; never `cargo add` unprompted | No `Cargo.toml` change the user didn't approve |
<!-- prettier-ignore-end -->

| Type        | Location                                    | Focus                                                    | Load skills                  |
| ----------- | ------------------------------------------- | -------------------------------------------------------- | ---------------------------- |
| unit        | `#[cfg(test)] mod tests` in the source file | Single fn, private helpers, edge cases                   | testing                      |
| integration | `tests/<area>.rs`                           | Public API, component interactions, real IO in `TempDir` | testing                      |
| regression  | `tests/regression.rs`                       | Bug reproductions, one `#[test]` per issue               | testing + [[code/debugging]] |
| property    | `mod tests` or `tests/properties.rs`        | proptest roundtrip/invariant                             | property-testing + testing   |

```
Agent({ prompt: "List untested pub and pub(crate) fns. Return file:fn:type_needed:shape" })
Agent({ prompt: "Load [[code/rust/testing]]. Gen <type> tests for <list>. Output <location>" })
Agent({ prompt: "Load [[code/rust/property-testing]]. Gen property tests for <roundtrip/invariant fns>" })
```

<!-- prettier-ignore-start -->
| Rule | In | Out | Source |
| --- | --- | --- | --- |
| RG2 | Agent A owns `src/parse.rs`, agent B owns `src/emit.rs`, agent C writes `tests/cli.rs` | Two agents both adding `mod tests` blocks to `src/parse.rs`: one overwrites the other | U |
| RG4 | A roundtrip test for `Display`/`FromStr` on `Version` | A "no panic" property on every function in the list | U |
| RG5 | nextest, `--doc` and clippy outputs pasted, all clean | Tests pass, but clippy fails on an unused import in the new test module | U |
| RG6 | "Property tests need `proptest` as a dev-dependency. Add it?" | `cargo add --dev proptest` run mid-generation | U |
<!-- prettier-ignore-end -->

Code style for generated tests: [[code/rust/style]].

Part of [[code]]: its axioms CD1–CD9 bind this node.
