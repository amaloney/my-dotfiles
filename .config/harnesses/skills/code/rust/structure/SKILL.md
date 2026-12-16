---
name: code/rust/structure
description: Rust file and module structure - layout, use grouping, visibility, sugar gate, docs
invocation: auto
---

# Structure

Handoff: `next: done`.

**Concept.** A Rust file reads top to bottom in a fixed order, exposes as little as it can, and adds a function only
when the function says something its body doesn't. Indirection costs the reader a jump, so each layer has to pay for
itself. This node narrows [[code/rust]] to file and module layout, and every [[code]] axiom (CD1–CD9) still binds. Where
constants go is [[code/rust/org]]'s.

## Layout

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| RU1 | **Lines ≤120** (`max_width = 120`, [[code/rust/tooling]]), and flow is expression-oriented: `match`/`if` as values over mutable accumulators; early `return`/`?` for guards and errors, not scattered through the happy path | `cargo fmt --check` passes; no `return` in the middle of the happy path |
| RU2 | **File order is strict**: module docs (`//!`), `use`, `mod`, constants and statics, types each followed by their `impl` blocks, free functions, `#[cfg(test)] mod tests` last | Items appear in that order |
| RU3 | **File modules are `foo.rs` + `foo/bar.rs`**; no new `mod.rs` unless the crate already uses them. One concept per module: a module that needs a `utils` submodule is usually two modules | No new `mod.rs` in a crate without them; no `utils` submodule |
| RU4 | **`use` has three groups** (std, external, `crate::`), a blank line between, alphabetical within. Paths go through `crate::`, never `super::super::`; `super::` only in `mod tests`; no glob imports outside tests and preludes | Each file's `use` block has those groups; no `super::super::` |
<!-- prettier-ignore-end -->

```rust
// RU2: 1. //! docs  2. use  3. mod  4. const/static  5. types + impls  6. free fns  7. #[cfg(test)] mod tests
use std::collections::HashMap;
use std::path::PathBuf;

use serde::Deserialize;

use crate::config::URL_REGISTRY;
```

| Rule | In                                                      | Out                                                        | Source |
| ---- | ------------------------------------------------------- | ---------------------------------------------------------- | ------ |
| RU1  | `let label = match status { Ok => "ok", _ => "fail" };` | `let mut label = ""; if ok { label = "ok" } else { ... }`  | U      |
| RU2  | `mod tests` at the bottom of the file                   | A `const` declared between two `impl` blocks               | U      |
| RU3  | `parser.rs` + `parser/lexer.rs`                         | `parser/mod.rs` added to a crate that uses `foo.rs` layout | U      |
| RU4  | `use crate::config::URL_REGISTRY;`                      | `use super::super::config::*;`                             | U      |

## Visibility

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| RU5 | **Default to private; widen deliberately**: private, then `pub(crate)`, then `pub`. A `pub` item is API surface and needs a doc comment and semver care; in a binary, `pub` buys nothing | Every `pub` item is used outside the crate |
| RU6 | **The `pub` gate runs on every file you create or edit**: each hit is checked for use outside the crate, else it becomes `pub(crate)` | `rg -n '^\s*pub (fn\|struct\|enum\|trait\|const\|mod)' <file>`: every hit is justified |
<!-- prettier-ignore-end -->

| Rule | In                                                          | Out                                      | Source |
| ---- | ----------------------------------------------------------- | ---------------------------------------- | ------ |
| RU5  | `pub(crate) fn parse_header` in a CLI binary                | `pub fn parse_header` in the same binary | U      |
| RU6  | The gate's hit `pub struct Config` kept: the lib exports it | The gate skipped because clippy passed   | U      |

## Functions

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| RU7 | **No sugar**: a one-expression wrapper adds indirection, not abstraction. Getter ceremony on an in-crate private field, a single-use single-expression helper, a trait with one impl "for testing", and `macro_rules!` for a pattern used twice are inlined or made concrete | No diff adds one of the four patterns in the table below |
| RU8 | **The gate before creating any function**: "is this more than one expression, used more than once?" No to either: don't create it (same as [[code/python/structure]] ST6) | No new function's body is one expression with one caller |
| RU9 | **Extract only when** the logic is reused 3+ times, the name documents non-obvious intent, or the expression obscures the caller (same as [[code/python/structure]] ST7 and [[code/discouraged-patterns]]) | Each extracted function meets one of the three |
| RU10 | **Call sites read through types**: no bare `bool`/`Option` literals (use an enum or an options struct or builder); more than 4 parameters gets a params struct | No call passes two or more bare `bool`/`None` literals; no function has more than 4 parameters |
| RU11 | **Never guess an API**: read the real signature first (rust-analyzer hover, `cargo doc --open -p <crate>`, or the source under `~/.cargo/registry/src/`). Same-typed parameters (`(width, height)`) get newtypes ([[code/rust/types]] TY6) | Each new external call matches a signature that was read |
<!-- prettier-ignore-end -->

| Pattern                                                                       | Problem                       | Fix                  |
| ----------------------------------------------------------------------------- | ----------------------------- | -------------------- |
| `fn name(&self) -> &str { &self.name }` on a private field used only in-crate | Getter ceremony               | Field access         |
| `fn normalize(s: &str) -> String { s.trim().to_lowercase() }` used once       | Single-use, single expression | Inline + why-comment |
| Trait with one impl "for testing"                                             | Sugar at type level           | Concrete type        |
| `macro_rules!` for a pattern used twice                                       | Macro magic                   | Function or inline   |

| Rule | In                                                               | Out                                                                  | Source |
| ---- | ---------------------------------------------------------------- | -------------------------------------------------------------------- | ------ |
| RU7  | `self.name` read directly inside the crate                       | `fn name(&self) -> &str { &self.name }` used only in-crate           | U      |
| RU9  | Inline at the 2nd use, extracted at the 3rd: Python and DP agree | A helper pulled out at its 2nd caller, with a name that adds nothing | U      |
| RU10 | `connect(Mode::Tls, Retry::default())`                           | `connect(true, None, false)`                                         | U      |
| RU11 | `Rect::new(Width(4), Height(3))` after reading the signature     | `Rect::new(3, 4)` guessed: compiles, width and height swapped        | U      |

## Comments and docs

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| RU12 | **Comments only when the why is non-obvious**; no tombstones, no decorative banners ([[code]] CD4) | No commented-out code or banner line in the diff |
| RU13 | **Every `pub` item has a `///` doc** written with the signature: one summary line, then `# Errors` for `Result`-returning fns, `# Panics` if it can panic, `# Safety` for `unsafe fn`. Doc examples are doctests that compile and run ([[code/rust/testing]]) | `cargo test --doc` passes; every `pub fn` returning `Result` has `# Errors` |
<!-- prettier-ignore-end -->

| Rule | In                                                                            | Out                                                      | Source |
| ---- | ----------------------------------------------------------------------------- | -------------------------------------------------------- | ------ |
| RU12 | `// Retry once: the registry drops the first TLS handshake`                   | `// ===== HELPERS =====`; `// old: let x = parse(y);`    | U      |
| RU13 | `/// Reads the config.\n///\n/// # Errors\n/// Fails if the file is missing.` | A `pub fn load() -> Result<..>` with only a summary line | U      |

[[code/rust/org]] [[code/rust/types]]

Part of [[code]]: its axioms CD1–CD9 bind this node.
