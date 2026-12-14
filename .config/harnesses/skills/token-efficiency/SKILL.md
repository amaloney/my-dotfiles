---
name: token-efficiency
description: Token optimization - context management, compression triggers, caching
invocation: auto
---

# Token Efficiency

Handoff: `next: done`.

This skill manages context: compression, budgets, masking, and caching. How replies to the user are written (output
style, banned phrases, banned words) belongs to [[writing/chat]]. The rhetorical patterns it bans are cataloged in
[[writing/prose]].

## Compression

Drop articles. Abbreviate: DB/auth/config/fn/impl. Arrows: X → Y. Fragments OK. Tables > prose.

## Context Budget

| Utilization | Action                              |
| ----------- | ----------------------------------- |
| 60%+        | Consider partitioning to sub-agents |
| 70%+        | Trigger compaction/summarization    |
| 80%+        | Mask old tool outputs               |

**Allocate**: tool outputs 35%, history 30%, retrieved docs 20%, buffer 15%

## Observation Masking

After 3+ turns, replace verbose tool output with:

```
[Obs:{ref_id} elided. Key: {summary}. Retrievable.]
```

**Never mask**: current task outputs, last turn, active debugging errors

## Compaction Rules

1. Tool outputs first (consume 80%+ of tokens)
2. Old conversation turns second
3. Retrieved docs third
4. **Never** system prompt, tool definitions, schemas

Target: 50-70% reduction, <5% quality loss

## Structured Summaries

`## Intent` [goal] `## Files` path: change `## Decisions` choice + why `## Next` action

## KV-Cache Optimization

Order: system prompt → tool defs → templates → history → current query. Whitespace change invalidates downstream cache.

## Measure

Track tokens-per-task. Re-reading = compression too aggressive. Re-fetching = lost info. Repetition = attention
degraded.

## Partitioning

Task > 60% → sub-agents. Break-even: 3+ subtasks (coordination overhead).
