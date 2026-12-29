---
name: code-index
description: Query an existing code index
invocation: manual
allowed-tools:
  - Read
  - Grep
  - Glob
  - Bash
---

# Code Index

Handoff: `next: done`.

SQLite stores code entities and relations; ChromaDB stores semantic embeddings. The gate is read-only: never install,
build, or refresh an index.

## Gate

1. Missing `.harness/code-index/code_graph.db` → `unavailable`.
2. Run `sqlite3 -readonly .harness/code-index/code_graph.db 'SELECT COUNT(*) FROM current_entities;'`. Query error or
   zero rows → `unavailable` immediately.
3. On a populated index, run from the repo root:
   `~/.config/harnesses/scripts/crun code-index gate "<requested behavior>" --signature "<draft def line>"`. Always pass
   the draft signature; what it adds has not been measured without a leak. The command prints the verdict, the refs and
   the modules itself. Any failure gives `unavailable`. Do not install anything.
4. `similar` means "read these refs before writing", not "reuse this". The verdict is a threshold on a score, so it can
   pass a request for code that doesn't exist and miss code that does. Read the refs whatever it says, and don't take
   unhelpful refs as proof that nothing exists: for requests worded like real issues, the right function was among the
   top five only about half the time ([evaluation.md](docs/evaluation.md)). Read the top module when nothing fits,
   because a new function belongs in that module.
5. Return only:

```
verdict: similar | no-match | unavailable
refs: file:symbol (score), ...
modules: path (similarity) summary, ...
next: <stage>
```

Never paste code. `unavailable` is not a no-match; main may proceed on the explicit user request without rebuilding the
index.

## Pre-Create Duplicate Check

Before creating a new function, class, or constant, query the index:

```bash
~/.config/harnesses/scripts/crun code-index duplicates | grep -i "<name>"
```

If the name exists elsewhere:

- **Reuse**: Import and use the existing implementation
- **Refactor**: If existing is insufficient, modify it rather than creating parallel

The `duplicates` command returns same-name entities in different files. High-similarity names (e.g., `fetch_metadata` vs
`get_metadata`) warrant manual review with `code-index search`.

To answer a person's question about the code, use [[code-chat]].

Build or refresh only in a separate main-agent action, following `docs/build-an-index.md`. The package and its commands
are described in `README.md` in the `code-index` repo, cloned beside the dotfiles repo. Measuring a change to the search
follows [[models/holdout]] and `docs/evaluation.md`.
