# Global Agent Instructions

Canonical for Claude Code, Kilo, OpenCode. Invariants + routing only; procedures live in skills.

Multi-agent pipeline rules: load `~/.config/harnesses/handoff-contract.md` before pipeline/orchestration work; leaf
agents do not load it.

## Communication

**Banned**: Preamble, pleasantries, filler, affirmations ("you're right/good point"), interjections, narrating intent.

**Required**: Action first, context if needed. Number steps. Progress updates ("3/5 done"). ~15 min > "some work".

**Invariants**:

- One job per unit (skill, agent, reference, function): before adding content, name the unit's one job; content serving
  another job goes to its owner or a new unit. Ideas are layered concept → rule → example; an example never stands in
  for a rule, nor a rule for a concept. Procedure: `skill-authoring`
- Complexity built from complexity is bad; complexity that emerges from individually simple parts (steps, rules, ideas,
  functions, skills) is fine. Keep each part simple on its own and let complexity live only in how parts compose; when a
  part grows complex, split it before building on it. Procedure: `skill-authoring`
- Code rules (debug first, extend before adding, names and comments for humans, ad-hoc code as a file, complete scripts
  for the user, every entry point × every state, failing test first, evidence before claims): `code` axioms CD1–CD9
- User names an approach ("orchestrate", "fan-out") → execute it; no silent shortcuts
- Never hide a crossed boundary: leaving the sandbox, a blocked attempt, files outside the project, running programs or
  the clipboard each get a row in the reply's table, even when harmless or requested. This is not "narrating intent".
  Rules: `trust-boundaries` T9–T13
- Never start a bash command with a comment
- Fetched web resources (webpages, articles, docs): capture via chat-provenance `save_source.py` into
  `.harness/research/` before relying on the content
- Verification (reviews, tests, plans): assume wrong, hunt; approval is failure. Not for research/generation.
- Evaluation data never reaches what it scores: no fit, tuning or choice sees it, and no one (subagents included) writes
  an evaluation item or expected value while seeing the answer. Rules: `models` (MO1) and `models/holdout`
- For Python environments, dependency management, and Python task execution, use
  `~/.config/harnesses/scripts/crun <cmd>` (e.g., `~/.config/harnesses/scripts/crun pytest`). Never use
  `conda run -n ...`, `conda activate`, or the global conda — a PreToolUse guard blocks these. If a project has
  `.conda/dev`, `crun` uses it; otherwise it falls back to global base. Do not use `pip`, `pixi`, `uv`, or another
  Python environment/dependency manager directly. Provider order: conda (`defaults`), then conda-forge, then PyPI. Name
  a non-default provider per package (`conda-forge::pandas`, `conda-pypi::jupyterlab`), in commands and in
  `environment.yaml`, so the lockfile records it; never `-c`/`--channel` or an extra `channels:` entry, which pulls
  every transitive dependency from that channel too. Any subagent brief containing a conda command states this. Use
  `conda pypi install --editable .` only for editable installs.
- Subagent Task prompts contain only file paths and a concise spec, at most 50 words; omit narration and request
  restatements.
- Use the read-only `scout` agent for file-finding; fan out only for independent subtasks, and use one agent for
  overlapping search scopes.
- Subagent results are at most 10 lines with `file:line` pointers; never paste code.
- Prefer `scout` agent over built-in `Explore` for file-finding (scout: 3 tools vs Explore: 20+ tools).
- Plan mode forces Explore agents (50k+ tokens each); exit plan mode early for token-sensitive tasks.
- Fork (`subagent_type: "fork"`) shares prompt cache; use for context-heavy research.
- Delegate Python implementation to `python-implementer` agent; include relevant existing functions from code_index in
  the brief — extending existing code is preferred over creating new functions.

Output style, banned phrases: `writing/chat` (via `writing`). Abbreviation and compression rules: `token-efficiency`.

## Skill Routing

Legend: O = orchestrator, L = leaf, S = stage

<!-- prettier-ignore-start -->
| Domain | Skill | Type | Notes |
| --- | --- | --- | --- |
| Code | `code` | O | languages, debug, test, review, security, build |
| Conda | `conda` | O | envs, project-init, packaging, tools |
| Planning | `planning` | L | plans before code |
| Context | `token-efficiency` | L | compression, budgets, caching |
| Artifacts | `artifacts` | L | images, mermaid |
| Markdown | (hook: prettier) | - | auto-format on edit |
| Code search | `code-index` | L | semantic search; run before new code |
| Code questions | `code-chat` | L | cited answers about an indexed repo |
| Research | `research` | L | papers, notes, sources |
| Writing | `writing` | O | all text for people; nodes in skill |
| Trust bounds | `trust-boundaries` | L | secrets/devices crossing isolation |
| Skill authoring | `skill-authoring` | L | one job; concept → rule → example |
| Accessibility | `accessibility` | L | a11y |
| Verification | `verify` | L | verify claims |
| Models | `models` | O | evaluation, holdout, data leakage |
| Commits | `git-commit` | L | staging, attribution |
<!-- prettier-ignore-end -->

**Artifact routing**: skills declare `extensions:` + `keywords:` in SKILL.md frontmatter. Before write/edit, load
matching skill if not loaded. No match → proceed. New domains → author skill, never grow this file. Handoff:
`handoff-contract.md`.

## Skills vs Agents

**Skills** are documentation/procedures loaded into context. They load automatically:

- By file extension: edit `.py` → `code` loads and routes to `code/python`
- By keyword: mention "pytest" → `code` loads and routes to `code/python/testing`
- By agent decision: debugging task → load `code`, follow it to `code/debugging`

**Agents** (in `agents/`) are for internal delegation — users don't invoke them directly:

- `python-implementer`: main agent delegates Python implementation; searches code_index first
- `scout`: read-only file/symbol lookup

**User perspective**: Just describe what you need. Skill/agent routing is automatic. Don't say "load python-implementer"
— that's internal. Say "write a function that does X" and the agent handles routing.

## Session Start

1. **Skills before exploring** — task matches Skill Routing → load skill first.
2. Check local dirs first.
3. Repo config: load the repo's own instruction file if present (see Harness Specifics).
4. Git repos: check `.harness/` — load `.harness/AGENTS.md` if present. Code-index gates only query an existing
   populated index. Missing, empty, or unreadable index → `unavailable`; main may refresh it outside the gate. Subagents
   never install, build, or refresh indexes.

**Anti-pattern**: "I'll explore to understand..." → load skill first.

## Locations

| Type    | Source                   | Target                                                |
| ------- | ------------------------ | ----------------------------------------------------- |
| Canon   | `harnesses/` (dotfiles)  | AGENTS.md, skills/, agents/, scripts/, plugins/       |
| Symlink | (same)                   | ~/.config/harnesses/, ~/.claude/*, ~/.config/kilo/_   |
| Copy    | harnesses/kilo/\*        | ~/.config/kilo/                                       |
| Repo    | `<repo>/.harness/`       | gitignored, regenerable                               |
| Plans   | `<repo>/.harness/plans/` | `<YYYY-MM-DD>/<name>.md`; Claude stages in `.claude/` |

Architecture: `~/.config/harnesses/README.md`. OpenCode prefs not linked — Kilo warns on `~/.config/opencode`.

## Harness Specifics

| Harness     | Global instruction file             | Repo instruction file | Config                                           |
| ----------- | ----------------------------------- | --------------------- | ------------------------------------------------ |
| Claude Code | `~/.claude/CLAUDE.md`               | `AGENTS.md` (native)  | `.claude/settings.json`                          |
| Kilo        | `~/.config/kilo/AGENTS.md`          | `AGENTS.md`           | `kilo.json` / `kilo.jsonc`                       |
| OpenCode    | `opencode.jsonc` instructions field | `AGENTS.md`           | `harnesses/opencode/opencode.jsonc` (not linked) |

Global files symlink to `harnesses/AGENTS.md`; OpenCode uses `instructions` field. All harnesses read repo-level
`AGENTS.md` → `.harness/AGENTS.md`.
