---
name: code/python/security
description: Python security review and fixes
invocation: auto
---

# Python Security

Handoff: `next: done`.

**Concept.** Python's security failures are mostly convenient defaults and APIs that run data as code. This node narrows
[[code/security]] (SE1–SE10) to Python: the patterns below show what each SE rule looks like in Python, and the PS rules
add what only Python states. Every [[code]] axiom (CD1–CD9) still binds, under the [[code/python]] router.

## SE rules in Python

| Python pattern found                                         | Fix                                                               | Narrows |
| ------------------------------------------------------------ | ----------------------------------------------------------------- | ------- |
| `env.get('KEY') or 'dev'`; `password='admin123'`             | `env['KEY']`: fail if missing; no secret defaults                 | SE1     |
| `getenv('AUTH', 'false')`                                    | Default to the secure value: `'true'`                             | SE2     |
| `hashlib.md5(password)`                                      | `hashlib.pbkdf2_hmac` or `bcrypt`                                 | SE3     |
| `verify_ssl: false`, `verify=False`, `CERT_NONE`             | Per-host exceptions only                                          | SE4     |
| `traceback.format_exc()` in a response                       | Generic error messages in production                              | SE5     |
| `ACL='public-read'`, mode `0o666`                            | Explicit restrictive permissions                                  | SE6     |
| `f"SELECT * WHERE id={x}"`; `os.system(f"cmd {user_input}")` | Parameterized `(?, x)`; `subprocess.run([...])` without a shell   | SE7     |
| `open(base + user_path)`                                     | `Path(base).joinpath(p).resolve()`, then check it is under `base` | SE8     |
| `requests.get(user_url)`                                     | Allowlist hosts and schemes                                       | SE9     |
| `pickle.loads(user_data)`; `yaml.load(data)`                 | JSON or protobuf; `yaml.safe_load(data)`                          | SE10    |

## Python rules

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| PS1 | **Token signatures are always verified**, with no opt-out option | No `jwt.decode` call passes `verify` options that turn checking off |
| PS2 | **A verify function raises on failure**; it never returns `False` for the caller to forget | No security check's failure path is a boolean return |
| PS3 | **Crypto calls name their key material**: `key=`, `nonce=`, never positional `bytes, bytes` | Every encrypt or sign call passes key material by keyword |
| PS4 | **Permissions are typed**: an Enum or a set of typed values, never a comma string | No permission is parsed from a string like `"admin,write,read"` |
| PS5 | **No `eval` or `exec` on input**; parse it with `ast` or a sandboxed evaluator | No `eval(` or `exec(` call takes external data |
| PS6 | **User-supplied templates render in a sandbox** | No user template reaches an unsandboxed `render` |
| PS7 | **Timeouts are finite**: `timeout=0` means no timeout ([[code/bug]] BG8) | No `timeout=0` or `None` on a network or lock call |
| PS8 | **Report a secret default only when it feeds signing, encryption, a session or a token**; skip per-boot random values, cache keys and correlation IDs. `env.get(X, Y)` runs with the default, so it's vulnerable; `env[X]` crashes, so it's secure | Each SE1 finding names what the default feeds |
| PS9 | **A review runs the detection commands below** and reports their output | The result includes each command's hits or "none" |
<!-- prettier-ignore-end -->

```bash
rg -n "\.get\(['\"].*['\"],\s*['\"]" --type py          # fallback secrets (SE1)
rg -n "hashlib\.(md5|sha1)\(" --type py                  # weak crypto (SE3)
rg -n "verify\s*=\s*False|CERT_NONE" --type py           # TLS disabled (SE4)
rg -n "traceback\.(format_exc|print_exc)" --type py      # debug in responses (SE5)
rg -n "chmod|0o[67][67][67]" --type py                   # permissive modes (SE6)
```

| Rule | In                                             | Out                                                       | Source |
| ---- | ---------------------------------------------- | --------------------------------------------------------- | ------ |
| PS1  | `jwt.decode(token, key, algorithms=["HS256"])` | `jwt.decode(t, options={"verify_signature": False})`      | U      |
| PS2  | `verify(sig)` raises `InvalidSignature`        | `verify(sig)` returns `False`, and the caller ignores it  | U      |
| PS3  | `encrypt(msg, key=key, nonce=nonce)`           | `encrypt(msg, nonce, key)`: arguments swapped, no error   | U      |
| PS4  | `{Permission.ADMIN, Permission.WRITE}`         | `"admin,write,read"` split on commas                      | U      |
| PS5  | `ast.literal_eval(text)` for a literal         | `eval(user_input)`                                        | U      |
| PS7  | `requests.get(url, timeout=30)`                | `timeout=0`, read as "no wait" but meaning "wait forever" | U      |
| PS8  | `env.get("SESSION_SECRET", "dev")` reported    | `env.get("CACHE_PREFIX", "app")` reported as a secret     | U      |

Bugs found in the same audit: [[code/debugging]]. Tests for a fix: [[code/python/testing]].

Part of [[code]]: its axioms CD1–CD9 bind this node.
