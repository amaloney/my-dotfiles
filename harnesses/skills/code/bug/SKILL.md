---
name: code/bug
description: Audit and fix code bugs by logic and IO/security
---

# Bug Skill

Input contract: `file path(s) + stage spec`. Output contract: `status + path + next: code/hygiene`.

**Concept.** A bug audit reads a finished change statically and fixes the defects it can confirm, with the smallest diff
that removes each one. It covers two lenses: logic (what the code computes) and edge/IO/security (what happens when the
outside world fails or attacks). Whatever it can't confirm by reading goes back with evidence, not a guess. This node
narrows [[code]] to auditing a change, and every [[code]] axiom (CD1–CD9) still binds.

## Fan-out

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| BG1 | **Two read-only sub-subagents**: A gets logic, B gets edge/IO/security. Each receives only the file path(s), its lens, and the owner file for that lens (table below) | Each sub-subagent prompt has a path, one lens, one owner path, and no edit permission |
| BG2 | **This node holds the edits**: aggregate both lenses' findings, rank them by severity, apply the fixes, then hand off | Findings are ranked in the result; only this node's diff changes files |
| BG3 | **Pattern sources are chosen by extension, and never copied**. A mixed-language change gives each sub-subagent every matching row | Each lens prompt names the owner file for every extension in the change |
| BG4 | **Rust lens A also runs clippy** as its static pass: `cargo clippy --all-targets -- -W clippy::correctness -W clippy::suspicious` ([[code/ast-check]] AK3) | The Rust audit's result includes the clippy output |
<!-- prettier-ignore-end -->

| Language | A: logic                              | B: security                                      |
| -------- | ------------------------------------- | ------------------------------------------------ |
| `.py`    | `code/debugging/references/python.md` | [[code/security]], then [[code/python/security]] |
| `.rs`    | `code/debugging/references/rust.md`   | [[code/security]], then [[code/rust/security]]   |

Paths are under `~/.config/harnesses/skills/`.

| Rule | In                                                                        | Out                                                                                  | Source |
| ---- | ------------------------------------------------------------------------- | ------------------------------------------------------------------------------------ | ------ |
| BG1  | Lens B's prompt: `src/fetch.py`, edge/IO/security, `code/python/security` | Lens B's prompt carries the whole diff, the plan and both lenses' pattern tables     | U      |
| BG3  | A `.py` + `.rs` change: both lenses get both rows                         | The Rust file audited with Python's security patterns only                           | U      |
| BG3  | The lens prompt links [[code/python/security]]                            | The lens prompt pastes that node's pattern table, which then drifts from the owner's | U      |

## Edge / IO

This node is the only owner of these rules.

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| BG5 | **Writes are atomic**: write a temporary file, then rename it over the target. This holds for charts, parquet and pickle too | No write opens the final path directly |
| BG6 | **A new write path keeps the old writer's preconditions** (create the parent dir, temporary file plus rename) | Each new writer does everything the writer it replaces did before writing |
| BG7 | **Check the status before parsing**: a non-200 or empty response raises before `.json()` or the parser runs | Every parse follows a status check |
| BG8 | **Every network call has an explicit, finite timeout** | No request call without `timeout=` or the language's equivalent |
| BG9 | **A cache has a freshness check**, a TTL or a conditional request, and its key includes every input that changes the result, formatted literals included | Each cache names its TTL; each key lists every result-affecting input |
| BG10 | **Catch what the parse can actually raise**: fetch, then JSON, then `int()` catches `(OSError, ValueError)`, since `ValueError` covers `JSONDecodeError` | The `except` covers every parse step inside the `try` |
| BG11 | **A parse error names its input**: catch it and re-raise with which parameter failed | No bare `ValueError` leaks out of a parameter parse |
| BG12 | **Check the shape of external data before indexing it**: required columns exist, a frame isn't empty before `.loc[0]` | Each column filter or `[0]` lookup has a guard or a clear error before it |
| BG13 | **A type dispatch raises on an unhandled type**; an implicit `None` return is a bug | Every `isinstance` chain ends with `raise TypeError` |
| BG14 | **Parallel async work gets its own handle**: one cursor or connection per task, closed in `finally` | No cursor or connection object is shared across `create_task` calls |
<!-- prettier-ignore-end -->

<!-- prettier-ignore-start -->
| Rule | In | Out | Source |
| --- | --- | --- | --- |
| BG5 | `plt.savefig(tmp_path)`, then `os.replace(tmp_path, path)` | `plt.savefig(path)`: a crash mid-write leaves a corrupt chart | E |
| BG6 | `out_path.parent.mkdir(parents=True, exist_ok=True)` before the streaming write | A ported `ParquetWriter(cdir / key)` with no `mkdir`: `FileNotFoundError` on a new dir | E |
| BG7 | `resp.raise_for_status(); data = resp.json()` | `data = requests.get(url).json()` | E |
| BG8 | `requests.get(url, timeout=30)` | `requests.get(url)`: hangs forever on a dead host | E |
| BG9 | The cache key includes `desired_rows`, which the SQL formats into `LIMIT` | The key hashes only the bound parameters: a different `LIMIT` returns stale rows | E |
| BG10 | `except (OSError, ValueError):` around fetch, `json.loads` and `int()` | `except (OSError, json.JSONDecodeError):`: `int("abc")` escapes and crashes the fetcher | E |
| BG11 | `raise ValueError(f"Cannot parse threshold '{s}': {e}") from e` | `strptime(s[:10], ...)` with the bare `ValueError` left to escape | E |
| BG12 | `if len(counts) == 0: return None`, then `counts.loc[0, "step"]` | `df["ATTRIB_TYPE"]` on a frame the caller may pass without that column | E |
| BG13 | The pandas/polars dispatcher ends with `raise TypeError(...)` | The dispatcher falls off the end and returns `None`, which propagates silently | E |
| BG14 | `cursor = conn.cursor()` inside each task, closed in `finally` | `cursor = source._cursor` shared by every parallel task: results corrupt on interleave | E |
<!-- prettier-ignore-end -->

Source E: each pair is a fix saved in [patterns.md](patterns.md).

## Fixing

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| BG15 | **Minimal diff**: fix the bug and nothing else; refactoring is the next stage, [[code/hygiene]] | Every changed line is needed by a finding |
| BG16 | **Never weaken a test to make it pass** | No assertion is loosened, skipped or deleted in the diff |
| BG17 | **Static audit by default**: reproduce first only when a failing loop already exists | No new reproduction harness unless a failing test or command came with the task |
| BG18 | **Don't guess-fix what reading can't confirm** (intermittent, timing- or environment-dependent, needs a repro). Report it with evidence; main routes it to [[code/debugging]] | Each unconfirmed finding is in the result with its evidence and no code change |
| BG19 | **Pattern memory**: recall the `bug` patterns at the start; save each novel fix to [patterns.md](patterns.md) as a BAD/GOOD pair tagged with its language | A novel fix in this run appears in `patterns.md` |
<!-- prettier-ignore-end -->

| Rule | In                                                                        | Out                                                                                      | Source |
| ---- | ------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------- | ------ |
| BG15 | Add `timeout=30` to the one call that lacked it                           | Add the timeout and also rename the module's helpers "while here"                        | U      |
| BG16 | Fix the parser so the expected value comes out                            | Change the expected value to match the wrong output ([[code/discouraged-patterns]] DP15) | U      |
| BG18 | "Flaky under load; two runs logged" reported, with no code change         | A `sleep(1)` added before the call, hoping the race goes away                            | U      |
| BG19 | A duplicated consecutive assignment, found once and saved: lint misses it | The same fix made again in a later run, because it was never saved                       | E      |

Part of [[code]]: its axioms CD1–CD9 bind this node.
