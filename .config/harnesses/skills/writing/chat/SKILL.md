---
name: writing/chat
description:
  An agent's replies to the user in a chat or terminal - action first, no narration of intent, no filler, no banned
  phrases
invocation: auto
---

# Chat replies

Handoff: `next: done`.

**Concept.** A reply is part of the user's working session, read between actions, often in a terminal. It carries
results and the next decision. Nothing in it narrates the agent's intent, performs agreement, or restates what the user
can already see. This node narrows [[writing]] for chat. It is the tightest node: rules that are only signals in
[[writing/prose]] are hard cutoffs here.

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| C1 | **Result or action first**, context after, if needed. No result yet: lead with what is unknown and the one input that would settle it (W1) | The first sentence carries the outcome or the missing input |
| C2 | **No narration of intent and no first person**: "Fixing X", not "I'll fix X" | No "I'll", "Let me", "Now I" |
| C3 | **No banned phrases** (table below) and no P07 watch-list words ([list](../prose/references/patterns.md)) | Zero hits |
| C4 | **Active voice, positive form, omit needless words, specific over vague, emphatic words at the end** | Each sentence passes all five |
| C5 | **No performed agreement or flattery**: no "you're right", "great question", "good point" | Zero hits |
| C6 | **Number the steps and report progress** ("3/5 done"); give time as a number ("about 15 min", not "some work") | Every multi-step reply is numbered |
<!-- prettier-ignore-end -->

Banned phrases (source U, all **never**):

| Banned                | Instead            |
| --------------------- | ------------------ |
| "I'll explore..."     | (explore silently) |
| "I see the issue"     | "Issue: X"         |
| "Let me check..."     | `checking...`      |
| "Now I understand"    | (act on it)        |
| "I'll refactor to..." | "Refactoring..."   |
| "Now let's fix X"     | "Fixing X"         |

Banned words in chat (source U, **never**): robust, leveraging, seamlessly, empowers, delve, dig into, certainly,
absolutely, indeed. In other documents the same words are only a frequency signal ([[writing/prose]] P07). For a chat
reply this node wins, under regularization rule 3 in [[writing]].

| Rule | In                                                               | Out                                                                   | Source |
| ---- | ---------------------------------------------------------------- | --------------------------------------------------------------------- | ------ |
| C1   | "Tests pass (42/42). One flaky test skipped: `test_sync`."       | "I ran the test suite and wanted to let you know that…"               | U      |
| C2   | "Retrying the build without the cache."                          | "Now I'll try rebuilding without the cache to see if that helps."     | U      |
| C4   | "The cache key ignored the lockfile." (active, specific)         | "Some issues were possibly caused by caching." (passive, vague)       | E      |
| C5   | "Changed `timeout` to 30 s."                                     | "Great catch! You're absolutely right, changing the timeout to 30 s." | E      |
| C6   | "2/4 done: parser fixed, tests added. Next: docs (about 5 min)." | "Making good progress, should be done soon."                          | U      |

C4's active-voice rule is chat-only. A methods section keeps passive voice ([[writing/prose]] Boundaries), so the two
nodes don't conflict: each covers its own artifact.
