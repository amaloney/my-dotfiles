---
name: code/rust/org
description: Rust file organization - config.rs constants, lib.rs + thin main.rs, path and cache conventions
invocation: auto
---

# Organization

Handoff: `next: done`.

**Concept.** Every value and piece of logic has one obvious home, so a reader knows where to look and a change happens
in one place. Binaries keep their logic in the library, where tests can reach it; shared constants live in one module;
paths and caches follow one convention. This node narrows [[code/rust]] to where things go, and every [[code]] axiom
(CD1–CD9) still binds. Layout inside a file is [[code/rust/structure]]'s.

## Crate shape

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| RO1 | **A binary keeps its logic in `src/lib.rs`** (and modules); `src/main.rs` only parses args, sets up logging, calls into the lib, and maps errors to an exit code | `main.rs` holds no logic a test in `tests/` would need |
<!-- prettier-ignore-end -->

| Rule | In                                                     | Out                                                                               | Source |
| ---- | ------------------------------------------------------ | --------------------------------------------------------------------------------- | ------ |
| RO1  | `main.rs`: parse args, `app::run(args)`, map the error | The parsing and fetching logic in `main.rs`, testable only by spawning the binary | U      |

## Constants

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| RO2 | **Each constant has one home by reach**: shared by 2+ modules or a project-wide setting goes in `src/config.rs` as `pub(crate) const`; used 2+ times in one module goes at the top of that module, after `use`; used once is inlined ([[code/discouraged-patterns]] DP4). Never a `const` inside a fn body unless truly local to it | `grep` for a constant finds one definition, in one of the two places, or none for a value used once |
| RO3 | **`config.rs` holds only constants, statics and settings types with cross-module reach**; shared helper functions go in a module named for their concept, never `utils.rs` | Every `config.rs` item is used by 2+ modules; no `utils.rs` |
| RO4 | **`const` for compile-time values; `static` + `std::sync::LazyLock` for computed ones** (regexes, parsed defaults). No `lazy_static!` / `once_cell` in new code on MSRV ≥1.80 | No new `lazy_static!` or `once_cell` import |
| RO5 | **Path constants are `&str` converted at the boundary, or `LazyLock<PathBuf>`**, composed with `Path::join`, never string concatenation or `format!("{dir}/{file}")` | No path built with `format!` or `+` |
| RO6 | **Theme colors are named constants in `config.rs`** (`const GRUVBOX_RED: Color = Color::Rgb(...)`): a theme is a project-wide setting under RO2. No hex literals at use sites | No color literal outside `config.rs` |
<!-- prettier-ignore-end -->

```rust
pub(crate) const METADATA_DIR: &str = "metadata";
pub(crate) static CACHE_ROOT: LazyLock<PathBuf> = LazyLock::new(|| Path::new(METADATA_DIR).join("cache"));
```

<!-- prettier-ignore-start -->
| Rule | In | Out | Source |
| --- | --- | --- | --- |
| RO2 | `URL_CRATES_IO_API` in `config.rs`, used by the fetcher and the CLI | The same URL as a `const` in two modules, with different paths | U |
| RO2 | `Duration::from_secs(30)` inline at its one call (DP4 holds in Rust too, as in [[code/python/structure]] ST11) | `const DEFAULT_FETCH_TIMEOUT: Duration` at the module top, used once | U |
| RO3 | `src/registry.rs` holds the shared registry helpers | `src/utils.rs` collecting helpers for three unrelated concepts | U |
| RO4 | `static VERSION_RE: LazyLock<Regex> = LazyLock::new(\|\| Regex::new(...).expect("literal regex"));` | `lazy_static! { static ref VERSION_RE: Regex = ... }` | U |
| RO5 | `CACHE_ROOT.join("crates-io")` | `format!("{}/crates-io", CACHE_ROOT.display())` | U |
| RO6 | `Style::default().fg(GRUVBOX_RED)` | `Style::default().fg(Color::Rgb(0xcc, 0x24, 0x1d))` at the use site | U |
<!-- prettier-ignore-end -->

## Caches

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| RO7 | **Fetchers take `cache_dir: Option<&Path>`**; `None` maps to a source-specific default under the project's metadata dir (`CACHE_ROOT.join("crates-io")`). User-level caches use `dirs::cache_dir()`, never a hardcoded `~/.cache`. Tests pass a `tempfile::TempDir` path | Every fetcher has that parameter; no `~/.cache` literal |
<!-- prettier-ignore-end -->

| Rule | In                                                   | Out                                                    | Source |
| ---- | ---------------------------------------------------- | ------------------------------------------------------ | ------ |
| RO7  | `fetch_crate(name, Some(temp_dir.path()))` in a test | `fetch_crate(name)` writing to `~/.cache` during tests | U      |

[[code/rust/structure]] [[code/rust/naming]]

Part of [[code]]: its axioms CD1–CD9 bind this node.
