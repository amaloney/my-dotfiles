---
name: code/rust/errors
description: Rust error handling - Result and ?, thiserror vs anyhow, no unwrap outside tests, context
invocation: auto
---

# Errors

Handoff: `next: done`.

**Concept.** An error tells the caller what failed and where, and keeps its source chain so nothing is lost on the way
up. A recoverable failure is a value the caller handles; a broken invariant is a bug that stops the program. This node
narrows [[code/rust]] to error handling, and every [[code]] axiom (CD1–CD9) still binds. Security-relevant failures
(secrets in errors, fail-closed) are [[code/security]]'s.

## Kinds and crates

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| ER1 | **Recoverable failure is `Result`; a bug or broken invariant is `panic!`**. Never the reverse: no `panic!`/`unreachable!` for input validation | No `panic!` on a path reachable from input, IO, network or env |
| ER2 | **The error type follows the crate kind** (table below), matching what the crate already uses, recorded in `profile.patterns.error_crate` ([[code/rust/recon]]) | The crate's error crate matches its kind and its profile entry |
| ER3 | **A library's public API returns a concrete error type**, never `Box<dyn Error>` | No `pub fn` in a lib returns `Box<dyn Error>` |
<!-- prettier-ignore-end -->

| Crate kind           | Error type                                                      |
| -------------------- | --------------------------------------------------------------- |
| Library              | `thiserror` enum per module boundary: callers match on variants |
| Binary / application | `anyhow::Result` + `.context(...)` at each boundary             |
| Both (lib + bin)     | `thiserror` in lib, `anyhow` in `main.rs`                       |

| Rule | In                                                                | Out                                                          | Source |
| ---- | ----------------------------------------------------------------- | ------------------------------------------------------------ | ------ |
| ER1  | `Err(ParseError::BadPort(raw))` for a bad config value            | `panic!("bad port")` while reading user config               | U      |
| ER2  | A lib + bin crate: `thiserror` in `lib.rs`, `anyhow` in `main.rs` | `anyhow::Error` returned from the library's public functions | U      |

## `unwrap` and `expect`

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| ER4 | **`unwrap`/`expect` only in tests, doctests and examples**, or on a provably infallible value with `expect("why it cannot fail")`. Never on IO, user input, network or env: propagate with `?`. Clippy `unwrap_used` / `expect_used` enforce it ([[code/rust/tooling]]); tests opt out with `allow-unwrap-in-tests = true` | `cargo clippy -- -W clippy::unwrap_used -W clippy::expect_used` is clean outside tests |
<!-- prettier-ignore-end -->

| Rule | In                                                              | Out                         | Source |
| ---- | --------------------------------------------------------------- | --------------------------- | ------ |
| ER4  | `"127.0.0.1".parse::<IpAddr>().expect("literal is a valid IP")` | `env::var("HOME").unwrap()` | U      |

## Propagation

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| ER5 | **Context once per boundary**, not at every `?` | Each boundary function adds one `.context`/`.with_context`; inner `?`s add none |
| ER6 | **Never stringify an error**: `map_err(\|error\| error.to_string())` discards the source chain. Wrap with `#[from]` / `#[source]` | No `to_string()` inside `map_err` |
| ER7 | **A discarded `Result` is never silent**: no `let _ = fallible();`. Handle it, propagate it, or `.ok()` with a comment saying why | Each `.ok()` on a `Result` has a why-comment; no `let _ =` on a `Result` |
<!-- prettier-ignore-end -->

```rust
// Out: loses which file
let text = fs::read_to_string(&path)?;

// In: context at the boundary
let text = fs::read_to_string(&path)
    .with_context(|| format!("reading config {}", path.display()))?;
```

| Rule | In                                                  | Out                                                       | Source |
| ---- | --------------------------------------------------- | --------------------------------------------------------- | ------ |
| ER5  | The `with_context` above, once, in `load_config`    | `.context("reading")?` on every line inside `load_config` | U      |
| ER6  | `#[error("reading config")] Io(#[from] io::Error)`  | `.map_err(\|error\| error.to_string())?`                  | U      |
| ER7  | `tx.send(event).ok(); // receiver may have hung up` | `let _ = fs::remove_file(&tmp);` with no comment          | U      |

## Matching

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| ER8 | **Several non-fatal failure modes for one result `match` into a single value, with one exit**; fatal errors still propagate | The function has one `Ok(...)` exit after the `match` |
| ER9 | **Match the narrowest variant** (`io::ErrorKind::NotFound`) over a catch-all `Err(_) =>`. A wildcard arm only at an aggregator boundary where one source must never sink the whole result, and it logs (same as [[code/python/structure]] ST18) | Each `Err(_)` arm sits at an aggregator boundary and logs |
<!-- prettier-ignore-end -->

```rust
let data = match fetch(&url) {
    Ok(data) => Some(data),
    Err(FetchError::NotFound) => { tracing::warn!(%url, "not found"); None }
    Err(error) => return Err(error.into()),   // fatal: propagate
};
if let (Some(data), Some(cache_dir)) = (&data, cache_dir) {
    write_cache(cache_dir, data)?;
}
Ok(data)
```

| Rule | In                                                                                            | Out                                                                        | Source |
| ---- | --------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------- | ------ |
| ER8  | The fetch above: not-found becomes `None`, one `Ok(data)` exit                                | Three `return Ok(None)` statements spread across nested `if let`s          | U      |
| ER9  | `Err(error) if error.kind() == io::ErrorKind::NotFound => None`                               | `Err(_) => None` around a cache read: a permission error looks like a miss | U      |
| ER9  | `Err(error) => { tracing::warn!(%error, source); continue }` in the loop merging five sources | `Err(_) => {}` with no log                                                 | U      |

[debugging: Rust](../../debugging/references/rust.md)

Part of [[code]]: its axioms CD1–CD9 bind this node.
