---
name: code/security
description:
  Cross-language security rules for code - insecure defaults, secrets, injection, untrusted input, supply chain, least
  privilege. Language nodes narrow these with their own patterns and detection commands
invocation: auto
---

# Security

Handoff: `next: done`.

**Concept.** Secure code fails closed: when a secret, a check, or an input is missing or untrusted, the code stops or
refuses instead of carrying on with a convenient default. These rules hold in every language. The language nodes,
[[code/python/security]] and [[code/rust/security]], narrow them with concrete patterns and `rg` detection commands.
Bound by the [[code]] axioms.

Each rule below appears in both language nodes today; a rule only one language states stays in that language's node.

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| SE1 | **No fallback secrets**: a missing key, token or password is an error, never a default value | Every secret read fails when unset |
| SE2 | **Fail closed**: an unset or unparsable security switch takes the secure branch | No auth or verify flag defaults to off |
| SE3 | **Judge crypto at its use site**: a weak hash is a finding when it protects passwords, tokens or encryption, not when it keys a cache or checksum | Each weak-hash finding names what the hash protects |
| SE4 | **TLS verification stays on**; any exception is per host, never global | No global "accept invalid certificates" switch |
| SE5 | **Secrets never reach output**: not in logs, debug output, error responses or tracebacks | Secret-holding types redact; errors to users are generic |
| SE6 | **Least privilege on files and resources**: restrictive permissions by default; `0o666`/`0o777` and public ACLs are findings | No world-writable mode or public ACL without a stated reason |
| SE7 | **No injection**: queries are parameterized and commands run without a shell, with arguments as a list | No query or shell command built by string formatting from input |
| SE8 | **Untrusted paths are confined**: reject absolute paths and `..`, resolve, then check the result is still under the base | Every user-supplied path is resolved and checked against its base |
| SE9 | **Outbound requests to user-supplied URLs are allowlisted** by scheme and host (SSRF) | No fetch of a raw user URL |
| SE10 | **Untrusted data is never deserialized by a format that can run code or allocate without limit** | Untrusted bytes go through a safe, size-limited, schema'd format |
<!-- prettier-ignore-end -->

| Rule | In                                                            | Out                                                                          | Source |
| ---- | ------------------------------------------------------------- | ---------------------------------------------------------------------------- | ------ |
| SE1  | `env["KEY"]` (Python); `env::var("KEY").context(...)?` (Rust) | `env.get("KEY") or "dev"`; `unwrap_or("dev".into())`                         | E      |
| SE2  | Auth flag missing → auth required                             | `getenv("AUTH", "false")`                                                    | E      |
| SE3  | MD5 as a cache key, not reported                              | MD5 for passwords, reported only because "MD5 is weak"                       | E      |
| SE5  | A manual `Debug` impl that prints `token: [redacted]`         | `traceback.format_exc()` returned in an HTTP response                        | E      |
| SE7  | `subprocess.run(["git", arg])`; `Command::new("git").arg(x)`  | `os.system(f"cmd {user_input}")`; `sh -c` with `format!`                     | E      |
| SE8  | Resolve, then check `starts_with(base)`                       | `base + user_path`; Rust `base.join(user_path)` with an absolute `user_path` | E      |

Source E: both [[code/python/security]] and [[code/rust/security]] state the rule, with these patterns.

**Supply chain** is Rust-only today ([[code/rust/security]]: `cargo audit`, `cargo deny`, new-dependency checks) and
stays there until another language node states it.

A flow that could move a secret or a device across an isolation boundary goes to [[trust-boundaries]]. An audit of a
whole change for logic and IO/security defects runs from [[code/bug]], which loads this node and the language's.
