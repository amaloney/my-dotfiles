---
name: code/build-watch-fix
description: Build/CI failure loop - error-signature fixes on top of the debugging methodology
invocation: manual
---

# Build-Watch-Fix

Handoff: `next: verify`.

**Concept.** A failing build already is a feedback loop: its output is fast, repeatable and says pass or fail, so the
work is reading the error signature and fixing its cause. A known signature has a known fix; an unknown one gets the
full debugging method. This node narrows [[code/debugging]] to build, CI and watch failures, adds only build-specific
content, and every [[code]] axiom (CD1–CD9) still binds.

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| BW1 | **The build output is the loop**: [[code/debugging]] Phase 1 is done; follow Phases 2–6 | The result cites the failing build output as its reproduction |
| BW2 | **Match the error signature before hypothesising**, using the table below | The result names the signature row it matched, or says none matched |
| BW3 | **No match: run the full [[code/debugging]] method**; hypothesise first, never guess-fix | An unmatched failure has a hypothesis list before any fix (DB9) |
| BW4 | **At most 3 fix attempts per failure**, then stop and report to the user (as DB17) | No fourth attempt on the same failure |
| BW5 | **An unchanged signature after a fix means the hypothesis was wrong**: re-enter [[code/debugging]] Phase 3; never retry the same fix | No fix is applied twice to the same signature |
| BW6 | **"Orchestrate" means one agent per unique error signature**, each owning its signature's whole debug cycle; a coordinator aggregates | Each signature has exactly one agent |
<!-- prettier-ignore-end -->

| Signature                | Fix                                              |
| ------------------------ | ------------------------------------------------ |
| `ModuleNotFoundError: X` | Add X to the recipe's requirements               |
| `UnsatisfiableError`     | Add the missing dependency to the resolver queue |
| `sha256 mismatch`        | Fetch the correct hash, update the recipe        |
| `Hunk FAILED`            | Regenerate the patch from upstream               |
| `overlinking`            | Add the library to run_exports or requirements   |
| Build timeout            | Increase resource limits                         |

Recipe fixes follow [[conda/packaging]]; Python import failures in a project's own code go through [[code/python]].

| Rule | In                                                                                     | Out                                                               | Source |
| ---- | -------------------------------------------------------------------------------------- | ----------------------------------------------------------------- | ------ |
| BW2  | `sha256 mismatch` in a conda build: hash fetched, recipe updated                       | The source URL swapped for a mirror, hoping the hash then matches | U      |
| BW3  | A CI linker error matching no row: three hypotheses listed, then one tested            | Flags added to the linker line until the error changes            | U      |
| BW5  | `ModuleNotFoundError: yaml` again after adding `yaml`: back to Phase 3, finds `pyyaml` | `yaml` added a second time under `host:` as well                  | U      |
| BW6  | Two signatures in one CI run: two agents, one each                                     | One agent chasing both, mixing their fixes in one diff            | U      |

Part of [[code]]: its axioms CD1–CD9 bind this node.
