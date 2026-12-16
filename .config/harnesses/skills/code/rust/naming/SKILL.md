---
name: code/rust/naming
description: Rust naming conventions - case, abbreviations, constants, conversion and getter names
invocation: auto
---

# Naming

Handoff: `next: done`.

**Concept.** A name tells the reader what a value is, and in Rust's API vocabulary what calling a method costs. Case is
compiler-warned; whole words, category prefixes and the `as_`/`to_`/`into_` conventions are not, so they are review
gates. This node narrows [[code/rust]] to naming, and every [[code]] axiom (CD1–CD9) still binds; RN2–RN3 are CD3 for
Rust. [[code/python/naming]] states the same word rules for Python (NM1–NM3).

## Words

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| RN1 | **Case follows the compiler**: `snake_case` for crates, modules, fns, locals and fields; `UpperCamelCase` for types, traits and variants; `SCREAMING_SNAKE` for `const`/`static`; acronyms as words (`HttpClient`) | `cargo build` shows no `non_snake_case` / `non_camel_case_types` warnings; no all-caps acronym in a type name |
| RN2 | **No single-letter bindings**, ever: loops, closures, match arms, `if let`. Exceptions with established meaning: generic params (`T`, `E`, `K`, `V`), lifetimes (`'a`), `_` / `_name`, and `f` for the `fmt::Formatter` | No one-letter binding in the diff outside those exceptions |
| RN3 | **No cryptic abbreviations** (table below). Allowed idioms: `args`, `id`, `url`, `api`, `io`, `fmt` | Every abbreviation in the diff is on the allowed list |
| RN4 | **The abbreviation grep runs on every file you create or edit**, because clippy doesn't catch these. A review-rejected abbreviation not in the table is added to the table and the pattern | `grep -nE '\b(rec\|req\|resp\|buf\|ctx\|cfg\|err\|res)\b' <file>` prints nothing |
| RN5 | **Constants start with their category**: `URL_CRATES_IO_API`, not `CRATES_IO_API_URL` (same as [[code/python/naming]] NM3) | Every constant's first word names its kind |
<!-- prettier-ignore-end -->

| Bad    | Good                  |
| ------ | --------------------- |
| `rec`  | `record`              |
| `req`  | `request`             |
| `resp` | `response`            |
| `buf`  | `buffer`              |
| `ctx`  | `context`             |
| `cfg`  | `config`              |
| `err`  | `error`               |
| `res`  | `result` / `response` |

| Rule | In                                                                           | Out                                                        | Source |
| ---- | ---------------------------------------------------------------------------- | ---------------------------------------------------------- | ------ |
| RN1  | `struct HttpClient`                                                          | `struct HTTPClient`                                        | U      |
| RN2  | `for item in &items`; `\|count\| count + 1`                                  | `for i in &items`; `\|x\| x + 1`                           | U      |
| RN2  | `impl<T: Display> fmt::Display for Wrapper<T>` with `f: &mut fmt::Formatter` | `let p = Path::new(dir);`                                  | U      |
| RN3  | `for record in records`                                                      | `for rec in records`                                       | U      |
| RN4  | `Err(error) => ...` after the grep                                           | `Err(err) => ...`: compiles, passes clippy, fails the gate | U      |
| RN5  | `URL_CRATES_IO_API`                                                          | `CRATES_IO_API_URL`                                        | U      |

`clippy::many_single_char_names` fires only past a threshold, so RN2 and RN4 are review gates, not lints.

## API names

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| RN6 | **Method names state their cost** (Rust API Guidelines, table below): `as_` is free and borrowed, `to_` is expensive or allocating, `into_` consumes `self`; getters have no `get_` prefix, mutable getters end `_mut`, fallible constructors are `try_` / `TryFrom`, and booleans are predicate phrases. `get` is reserved for keyed lookups | Each conversion's prefix matches what it costs; no `get_` on a field getter |
| RN7 | **`_name` means "intentionally unused"**, never "private": Rust has real privacy, so visibility is `pub` ([[code/rust/structure]] RU5). A `_name` that is used drops the underscore | No `_`-prefixed binding is read |
<!-- prettier-ignore-end -->

| Prefix / form  | Cost                      | Example                         |
| -------------- | ------------------------- | ------------------------------- |
| `as_`          | free, borrowed → borrowed | `as_str()`, `as_bytes()`        |
| `to_`          | expensive or allocating   | `to_string()`, `to_lowercase()` |
| `into_`        | consumes `self`           | `into_inner()`, `into_bytes()`  |
| getter         | no `get_` prefix          | `fn name(&self) -> &str`        |
| mutable getter | `_mut` suffix             | `fn name_mut(&mut self)`        |
| fallible ctor  | `try_` / `TryFrom`        | `try_new()`, `TryFrom<&str>`    |
| bool           | predicate phrase          | `is_empty()`, `has_children()`  |

<!-- prettier-ignore-start -->
| Rule | In | Out | Source |
| --- | --- | --- | --- |
| RN6 | `fn to_lowercase(&self) -> String` | `fn as_lowercase(&self) -> String`: `as_` promises a free borrow | U |
| RN6 | `fn name(&self) -> &str` | `fn get_name(&self) -> &str` | U |
| RN7 | `let _guard = lock.lock();` never read | `let _config = load()?; run(&_config);` | U |
| RN7 | Python differs: `_name` there marks internal API ([[code/python/naming]] NM6), because Python has no real privacy | The Python NM6 cases applied to Rust, adding `_` to private helpers | L |
<!-- prettier-ignore-end -->

[[code/rust/types]] [debugging: Rust](../../debugging/references/rust.md)

Part of [[code]]: its axioms CD1–CD9 bind this node.
