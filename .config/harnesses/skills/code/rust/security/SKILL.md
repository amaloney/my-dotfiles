---
name: code/rust/security
description: Rust security patterns - unsafe audit, supply chain, overflow, insecure defaults, common vulns
invocation: auto
---

# Rust Security

Handoff: `next: done`.

**Concept.** In Rust, memory safety is the compiler's job until `unsafe`, FFI or a dependency opts out; logic
vulnerabilities are unchanged. So Rust security means keeping the opt-outs few, justified and audited, and applying the
cross-language rules of [[code/security]] (SE1–SE10) with Rust's own patterns. This node narrows [[code/security]] and
[[code/rust]], and every [[code]] axiom (CD1–CD9) still binds. On Rust code, a rule here wins over the cross-language
node ([[code]] Regularization 3).

## `unsafe`

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| SR1 | **Forbid `unsafe` by default**: `unsafe_code = "forbid"` in `[lints.rust]`; a crate that needs it uses `deny` plus a per-item `#[allow]` | `Cargo.toml` sets `unsafe_code` to `forbid` or `deny` |
| SR2 | **Every `unsafe` block carries a `// SAFETY:` comment** stating the invariant it upholds (clippy `undocumented_unsafe_blocks`) | `rg -n 'unsafe\s*(\{\|fn\|impl)'` finds no site without `SAFETY:` |
| SR3 | **Minimal scope**: an `unsafe` block wraps one operation, not a whole function | No `unsafe` block holds more than the operation that needs it |
| SR4 | **Expose a safe wrapper** that enforces the invariant; `unsafe fn` only when the caller must uphold it, documented under `# Safety` | Every `pub unsafe fn` has a `# Safety` doc section |
| SR5 | **Run Miri on code with `unsafe`**: `cargo +nightly miri test` | The Miri run's output is in the result for each change touching `unsafe` |
<!-- prettier-ignore-end -->

| Rule | In                                                                        | Out                                                                | Source |
| ---- | ------------------------------------------------------------------------- | ------------------------------------------------------------------ | ------ |
| SR2  | `// SAFETY: index < len checked on the line above` before `get_unchecked` | `unsafe { buf.get_unchecked(i) }` with no comment                  | U      |
| SR3  | `let byte = unsafe { *ptr };` inside an otherwise safe function           | `unsafe fn parse(...)` because one line dereferences a raw pointer | U      |

## Supply chain

This is Rust-only today; [[code/security]] adds it when another language states it.

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| SR6 | **Audit the lockfile**: `cargo audit` (RustSec advisories) and `cargo deny check` (advisories, licenses, banned or duplicate crates, allowed sources) | Both run clean, or each finding is reported |
| SR7 | **Vet a new dependency before adding it**: maintenance, download count, `unsafe` footprint (`cargo geiger`), and whether it has a `build.rs` or proc-macro, both of which run arbitrary code at build time | The result names each check for every new dependency |
<!-- prettier-ignore-end -->

| Rule | In                                                                    | Out                                                   | Source |
| ---- | --------------------------------------------------------------------- | ----------------------------------------------------- | ------ |
| SR7  | "New crate: maintained, widely used, no `build.rs`, 2 `unsafe` sites" | A crate added because its README example fit the task | U      |

## Rust-only rules

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| SR8 | **No homemade crypto**: use `ring`, `rustls` or RustCrypto AEADs | No XOR or hand-rolled cipher modes |
| SR9 | **Compare secrets in constant time** with `subtle::ConstantTimeEq` | No `==` on tokens, MACs or password hashes |
| SR10 | **Arithmetic on untrusted sizes is checked**: `checked_add(...).ok_or(...)?`, since release builds wrap silently | No unchecked `+`/`*` on lengths or offsets from input |
| SR11 | **Casts that can truncate use `try_from`** | `rg -n '\bas (u8\|u16\|u32\|i32\|usize)\b'` hits are each reviewed |
| SR12 | **Untrusted indexes use `.get()`**, never `buffer[index]` | No direct indexing with an index from input |
| SR13 | **Untrusted input never panics**: errors propagate to a 4xx, never `unwrap()` on request data ([[code/rust/errors]]) | No `unwrap`/`expect` on request-derived values |
| SR14 | **Untrusted structs deny unknown fields**: `#[serde(deny_unknown_fields)]` | Every serde type fed by untrusted input has the attribute |
<!-- prettier-ignore-end -->

| Rule | In                                                | Out                                                 | Source |
| ---- | ------------------------------------------------- | --------------------------------------------------- | ------ |
| SR10 | `len.checked_add(offset).ok_or(Error::Overflow)?` | `len + offset`: wraps in release                    | U      |
| SR11 | `u32::try_from(value)?`                           | `value as u32`                                      | U      |
| SR12 | `buffer.get(index).ok_or(...)?`                   | `buffer[index]`: a crafted index panics the service | U      |
| SR13 | A parse error returned as 400                     | `body.parse::<u64>().unwrap()`                      | U      |

## Rust patterns for SE1–SE10

These rows are the Rust form of [[code/security]]'s rules; the SE column names the rule each one narrows.

<!-- prettier-ignore-start -->
| Category | Vulnerable | Secure | SE |
| --- | --- | --- | --- |
| Fallback secrets | `env::var("KEY").unwrap_or("dev".into())` | `env::var("KEY").context("KEY not set")?` | SE1 |
| Fail-open | `env::var("AUTH").map_or(false, ...)` | Default to the secure branch | SE2 |
| Weak crypto | `md5`, `sha1` crates for passwords | `argon2` / `password-hash` | SE3 |
| TLS off | `danger_accept_invalid_certs(true)` | Default verification; per-host pinning only | SE4 |
| Secret in logs | `#[derive(Debug)] struct Creds { token: String }` | `secrecy::SecretString`; a manual `Debug` that redacts | SE5 |
| Permissive files | `.mode(0o666)` / `0o777` | `0o600` for secrets, `0o644` at most otherwise | SE6 |
| SQL injection | `format!("SELECT ... WHERE id = {id}")` | `sqlx::query!("... WHERE id = $1", id)` | SE7 |
| Command injection | `Command::new("sh").arg("-c").arg(format!("git {input}"))` | `Command::new("git").arg(input)` (no shell) | SE7 |
| Path traversal | `base.join(user_path)` (an absolute `user_path` replaces `base`) | Reject absolute and `..` components, then `canonicalize` and check `starts_with(base)` | SE8 |
| SSRF | `reqwest::get(user_url)` | Allowlist scheme and host | SE9 |
| Unsafe deserialize | `bincode` on untrusted bytes without a size limit | Size-limited config; schema'd formats | SE10 |
| Unbounded alloc | `Vec::with_capacity(header.len)` | Cap against a maximum before allocating | SE10 |
<!-- prettier-ignore-end -->

## Detection

```bash
rg -n 'unsafe\s*(\{|fn|impl)' --type rust                  # unsafe sites: each needs SAFETY: (SR2)
rg -n 'unwrap_or\(\s*"[^"]*"' --type rust                   # fallback secrets/defaults (SE1)
rg -n 'danger_accept_invalid|verify_hostname\(false' --type rust   # SE4
rg -n 'Command::new\("(sh|bash|cmd)"\)' --type rust         # shell invocation (SE7)
rg -n 'format!\(\s*"(SELECT|INSERT|UPDATE|DELETE)' --type rust     # SE7
rg -n '\bas (u8|u16|u32|i32|usize)\b' --type rust            # truncating casts to review (SR11)
```

Related: [[code/rust/errors]], [debugging: Rust](../../debugging/references/rust.md).

Part of [[code]]: its axioms CD1–CD9 bind this node.
