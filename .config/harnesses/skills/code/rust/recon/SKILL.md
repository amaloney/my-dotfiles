---
name: code/rust/recon
description: Profile Rust project - outputs .harness/code-index/profile.json
invocation: manual
---

# Rust Project Recon

Handoff: `next: done`.

**Concept.** A Rust project profile records what `cargo metadata` and one scan of the repo can tell an agent (identity,
workspace members, MSRV, where constants live), so other Rust skills read one file instead of rescanning. A profile is
only as good as it is fresh. This node narrows [[code/rust]] to building that profile, and every [[code]] axiom
(CD1–CD9) still binds.

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| RC1 | **Build the profile before other Rust skills run**: at session start in a Rust repo, after a major refactor or a new workspace member, or when `profile.json` is missing or older than 7 days | `find .harness/code-index/profile.json -mtime +7` prints nothing |
| RC2 | **The script writes the skeleton**: run `profile.sh` from the repo root (needs `cargo` and `jq`); it fills project identity, workspace members, targets, features and toolchain from `cargo metadata` | `jq '.' .harness/code-index/profile.json` parses and shows `project.*` filled |
| RC3 | **Fill what the script can't detect**: `structure`, `patterns`, `testing` and `linting` are completed from a scan, in the shape of `scripts/profile.schema.json` | No field the scan can answer is left `null` |
| RC4 | **Skills read the profile instead of rescanning**: constants go in `patterns.config_rs_path`, and `project.rust_version` (MSRV) bounds which std APIs are allowed | A skill's answer cites the profile field it used |
<!-- prettier-ignore-end -->

```bash
~/.config/harnesses/skills/code/rust/recon/scripts/profile.sh          # RC2, from the repo root
jq '.' .harness/code-index/profile.json                                # validate
find .harness/code-index/profile.json -mtime +7 2>/dev/null && echo "stale"   # RC1
```

| Rule | In                                                                     | Out                                                                         | Source |
| ---- | ---------------------------------------------------------------------- | --------------------------------------------------------------------------- | ------ |
| RC1  | A crate added to the workspace: profile rebuilt before the next task   | The old profile used, so the new member is missing from `workspace_members` | U      |
| RC3  | `patterns.config_rs_path` set to `src/config.rs` after the scan        | Every non-`project` field left `null` because the script didn't fill them   | U      |
| RC4  | `rust_version = "1.75"`: `once_cell` used, since `LazyLock` needs 1.80 | `std::sync::LazyLock` written into a crate whose MSRV is 1.75               | U      |

Related: [[code/rust/structure]], [[code/rust/org]], [[code/rust/repo-init]].

Part of [[code]]: its axioms CD1–CD9 bind this node.
