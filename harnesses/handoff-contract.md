# Handoff Contract

Rules for multi-agent pipelines. The main agent is an orchestrator only.

## Main agent

- Never reads, writes, or pastes code.
- Every delegation is a Task call whose prompt contains ONLY: artifact path(s) + stage spec.
- Routes strictly by stage verdicts (`next: <stage>`).

## Skill priming and briefs

Spend few tokens finding the area, more on deciding, and the most on checking the result.

1. Prime: run `llm-skills-network prime "<user's ask>"`. It prints the matching concepts with one line per node, and no
   `SKILL.md` is read. On `no match` (exit 1), fall back to the skill list.
2. Decide: interpret the ask against those node lines and pick the node or nodes each subagent needs. Read a concept's
   `SKILL.md` only when the node lines can't settle the choice.
3. Brief: run `mkdir -p .harness/briefs && llm-skills-network brief <node>... > .harness/briefs/<task>.md` once per
   subagent. The prompt passes that path, which keeps it within the 50-word limit: the file holds the node paths, the
   concept's axioms with their hard cutoffs, and the node rule IDs.
4. Verify: check the returned artifact against every axiom and node rule ID in the brief file, on top of what the
   post-tool hooks enforce. A rule that failed sends the artifact back to the subagent with the rule ID.

A brief with no axioms or node rules means the skill lacks `#`-headed rule tables (`skill-authoring` A30). Brief from
its node paths alone and report the gap.

## Subagents

- Do one thing, then hand off.
- Input contract: file path + stage spec. Hydrate from disc — never from prompt-embedded code.
- Output contract: exactly one short result — status + artifact path + `next: <stage>`.
- Research/explore subagents return only concise findings with `file:line` pointers; no pasted code, narration, or broad
  file summaries.
- Full-scope create/audit/hygiene stages run `style_gates.py` and report command + pass/fail; do not paste full
  successful output. Focused scope runs one targeted check.
- Read own pattern memory only when relevant; save novel patterns only.
- Fan-out: sub-subagents invisible to main; only aggregates return.
- A subagent that writes evaluation items, labels or expected values gets only what a real user would have at that
  moment, never the answer it will be scored against (`models/holdout` HO7). Split the work by what each stage may see.

## Artifacts

- The file on disc is the message bus.
- Cross-stage references are `file:symbol` pointers, never inlined code.

## Termination

Handoff edges (`next:`) form a DAG. Reference links (`[[...]]`) transfer no control and are unconstrained.

<!-- prettier-ignore-start -->
| Rank | Stage | Skills |
| --- | --- | --- |
| 0 | route | `code`, `code/python`, `code/rust`, `code/windows`, `conda`, `models` |
| 1 | diagnose/plan | `code/debugging`, `planning`, `research`, `code-index`, `code/python/repo-init`, `code/python/pixi-pyproject`, `code/python/modern-tooling`, `code/rust/recon`, `code/rust/repo-init`, `code/rust/tooling` |
| 2 | create | `code/python/naming`, `code/python/structure`, `code/python/security`, `code/python/polars`, `code/rust/style`, `code/rust/types`, `code/rust/naming`, `code/rust/structure`, `code/rust/errors`, `code/rust/org`, `code/rust/security`, `code/security`, `code/test-driven-development`, `code/bash-shell`, `code/cpp`, `artifacts`, `accessibility`, `code/windows/*`, `conda/*` |
| 3 | audit | `code/bug`, `code/ast-check` |
| 4 | hygiene | `code/hygiene`, `code/discouraged-patterns`, `code/rust/violations` |
| 5 | test | `code/python/testing`, `code/python/test-gen`, `code/python/conftest`, `code/python/mocking`, `code/python/property-testing`, `code/python/async-testing`, `code/rust/testing`, `code/rust/test-gen`, `code/rust/property-testing`, `code/windows/dotnet-testing`, `code/build-watch-fix`, `code/cli-verification` |
| 6 | verify/ship | `verify`, `git-commit` |
<!-- prettier-ignore-end -->

Rules:

1. **Ranks** — `next:` valid iff `rank(target) > rank(source)` or `done`. Only main starts fresh pipelines.
2. **Hop budget** — artifacts carry `hops: 6`; each handoff decrements; at 0 emit `next: done` + partial.
3. **Visited ledger** — artifacts record `visited: [<stages>]`. Stage in list → refuse, emit `next: done` + conflict.
4. **No-revert** — preserve predecessor's work. Wrong earlier output → `next: done` + regression note.
5. **`next: done`** — terminal. `verify` and `git-commit` are universal sinks.

## Hooks

Format/lint + re-indexing fire on edit/write (orthogonal, not a stage). Hookless harnesses use `style_gates.py`.

## Energy barrier

No new code without code-index verdict:

1. **Duplicate check**: Run `find_duplicates()` for exact name matches. Existing name → refactor or reuse.
2. **Similarity check**: Search for similar functionality. High similarity (≥0.8) → refactor refs.
3. **No match**: Create spec only after both checks pass.

An unavailable index is not a no-match; main may proceed on explicit user request without rebuilding it.

**TYPE_CHECKING imports are exempt from "unused import" cleanup.** They exist to prevent circular imports.

## Python File Edits

Enforced by `style_gates.py` hooks:

- **edit tier** (PostToolUse): `style_gates.py --event edit` runs ruff + AST rules (naming, private, wrapper, comment,
  docstring) on each edited file. Findings feed back as hook errors and are fixed in the same turn.
- **stop tier** (SubagentStop/Stop): `style_gates.py --event stop` runs the full suite on all files edited in the
  session, adding the reuse check (against code_index) and pyrefly. Max 3 rounds before letting the agent stop.

Delegate Python implementation to `python-implementer` agent. In the brief, include relevant existing functions from
code_index — extending existing code is preferred over creating new functions.

Focused scope skips audit fan-out, full lint, and test generation. Full scope retains the mandatory pipeline.
