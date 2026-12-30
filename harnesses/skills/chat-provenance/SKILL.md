---
name: chat-provenance
description: Verbatim provenance logging of user chats and agent/subagent outputs into
  .harness/chat-provenance/YYYY-MM-DD.md, plus capture of fetched web resources into .harness/research/ — append-only
  daily logs with # HH:MM headings, entry kinds, hash chain, session manifests. Answers "how we got here".
invocation: auto
---

# Chat Provenance

Handoff: `next: done`.

Verbatim append-only daily log: `.harness/chat-provenance/YYYY-MM-DD.md`. Web captures:
`.harness/research/YYYY-MM-DD/<slug>.md`. ISO 15489: records fixed at creation, corrections are new entries.
Descriptions (manifests, index) regenerable from log.

**Why**: how a solution was reached matters as much as the solution. The log keeps the path, including failed attempts
and crossed boundaries, so the user can check it later. A log the user has to go looking for doesn't count as telling
them: what must be shown in the reply itself is [[trust-boundaries]] T9–T13.

**Design**: repo-local state (matches `.harness/` architecture). Multi-repo sessions linked by `--session` id.

## Entry kinds

- `user`
- `assistant`
- `action` (tool calls, redaction events)
- `decision` (chose/rejected/because)
- `source` (web capture links)
- `summary` (session summaries, dual-basis)
- `session` (start/end markers). Kind is the `## <kind>` heading; `--role user|assistant` remains the speaker axis.

## Entry format (v2)

````markdown
# 14:20

## user

agent: main | session: a1b2c3 | seq: 42 | attr: rmaloney | model: provider/model | at: main@1a2b3c4 | prev: sha256:…

```markdown
<verbatim content>
```
````

```

`seq` is per-day monotonic; `attr` is the human creator (`CHAT_PROVENANCE_USER`, else OS user);
`model` from `--model`/`CHAT_PROVENANCE_MODEL`; `at` is branch@commit at write time; `prev` hashes
the previous entry block (first entry hashes the frontmatter + first time heading) — a tamper-evident
chain. `event: <iso>` is added when event time differs from log time.

## Enforcement (logging is not agent-optional)

- **Kilo**: `~/.config/kilo/plugins/chat-provenance.js` logs user prompts (`chat.message`), assistant
  finals (`message.updated` with `time.completed`), tool actions (`tool.execute.after`), and session
  markers (`session.created`).
- **Claude Code**: `claude-hook.py` registered in `~/.claude/settings.json` for `UserPromptSubmit`,
  `Stop`, `SubagentStop`; dedupes repeated Stop fires via message id. `boundary_report.py` (`Stop`) adds
  one `action` entry per turn listing that turn's boundary crossings.

When acting manually (hooks absent), follow the trigger rules below.

## Trigger rules

1. **User message received** → log verbatim before acting (`--role user`).
2. **Final response** → log verbatim (`--role assistant`).
3. **Subagent, before returning** → log with `--agent <type> --task <task-id>`.
4. **Fetched web resource** → `save_source.py` before relying on it.
5. **Never edit or delete prior entries.** Corrections are new entries.
6. **Never log secrets.** Scripts redact common key patterns; every redaction emits its own
   `## action` entry (pattern class only) so the intervention is part of the record.

## Scripts (stdlib-only; content on stdin, never argv)

- `log_entry.py --role … [--kind …] [--agent …] [--session …] [--task …] [--model …] [--event-time …]`
- `save_source.py --source-url <url> [--type …] [--title …]` (stdin) or `--url <url>` (fetch).
  Captures get Dublin Core frontmatter + body `digest: sha256:…`; dedupe by body digest (`cached:`);
  differing content gets `-2`, `-3` suffixes; each capture appends a `## source` entry (with digest)
  and a research `index.md` row.
- `session.py start [--goal …] [--id …]` → marker entry + prints session id.
  `session.py end <id> --outcome … [--summary …] [--basis context-window|log-replay]` → appends
  `## summary` record + close marker. `session.py summarize <id> --replay` → summary drafted from
  log entries (covers crashed sessions). `session.py rebuild` → regenerates `sessions/` manifests +
  `index.md` from the logs; manifests carry ISAD(G)-minimal description (reference, level, title,
  dates, extent, creator, contributing agents, admin history, scope, arrangement, access, related,
  appraisal, description control). Never hand-edit manifests or index.
- `render.py [date] [--session id]` → readable narrative on stdout (prompts quoted, long assistant
  entries collapsed with pointers, decisions/actions/sources grouped).
- `verify.py [date|all]` → recomputes the hash chain and seq order; exit 1 on the first break.

## Concurrency

All writers hold an exclusive `fcntl.flock` on `.harness/chat-provenance/.lock` for the whole
scan+append (lockdir fallback on non-POSIX). Daily log writes are true appends (`open("a")`);
derived files (manifests, indexes) use tempfile + `os.replace`. Concurrent main/subagent writers
queue, never interleave or clobber.

## Failure modes

No git repo → exit 1, skip logging. Empty stdin → exit 2. Fetch error → exit 1. Lock → queue. Git fails → field omitted.

## Rules

Verbatim = verbatim. One entry per event. Redaction in `scripts/shared.py`. `basis:` honest. Legacy entries tolerated.
PDF/papers → `research` skill. Tests: `conda run -n <env> pytest`.
```
