---
name: writing/audience
description:
  The audience block (role, situation, knows, needs, task, conditions, limits, register, vocabulary) that gates every
  writing pass
keywords: audience, reader, persona, limits, register, vocabulary
---

# Audience contract

Handoff: `next: done`.

## Concept

Text is good only for a named reader. The audience block names that reader. Every other node narrows the space of
acceptable text using the block's fields, so a missing block leaves every later pass guessing.

Which artifacts need a full block is set by the pass-depth table in [[writing]]. Where one is needed:

- **Drafting** new text: fill the block from the task and the conversation ("managers" gives `role`), and state the
  fields you filled. Ask only for a field that would change the text and that nothing given supplies. A missing
  **subject** (which two databases, which device) is not an audience gap: ask for it, because W1 forbids inventing it.
  When asking isn't possible (a subagent) or the task is only a plan or outline, continue with a labeled placeholder
  (`<database A>`) and list it as an open question; the finished text never ships with one.
- **Reviewing** someone else's text: the requester supplies the block, because the text itself is not evidence of its
  reader (W3).

Without a block where one is needed, the skill returns `needs: audience` and stops: readability targeting without a
reader is a guess, and models adapt poorly when the target is implicit ([rooein2023audience], [trott2024readability]).

## The block

```yaml
audience:
  role: who reads this, by job title or relationship (for example: on-call SRE, buying committee member)
  situation: what they are doing when they read it and the decision in front of them
  knows: concepts, terms, and background they already have
  needs: the minimum they must understand to act
  task: what they must do after reading (approve, debug, reply, escalate)
  conditions: time available, device, noise (for example: phone, two minutes, between meetings)
  limits: eyesight, color vision, hands, tech comfort, tools they lack (for example: cataracts, red/green color blind, stiff
    fingers, never used a smartphone, can't take photos)
  register: genre conventions to keep (see below)
  vocabulary: terms to define, terms to avoid, house terms to keep
```

Rules:

1. Name the reader, not a demographic. "Busy engineering manager deciding whether to approve a migration" beats
   "technical audience".
2. Write `knows` as a list of specific things. Everything outside that list gets defined once, in plain words, at first
   use.
3. `conditions` governs length and structure more than any style rule: two minutes on a phone means one screen of
   conclusion, then detail.
4. If `task` is missing, ask what the reader must do. A document with no task is a document with no reader.
5. Fill `limits` whenever the reader has to see, touch, or operate something. Limits shape the words more than knowledge
   does: a reader who sees red as brown can't use "the red dot". Personas for [[writing/reader-test]] are built from
   this field. When it is unknown, write `limits: unknown`. Don't leave it out.
6. Keep the block out of the document. Naming the reader, listing their assumed knowledge, or explaining how the guide
   is organized is document talk (P22). The block shapes the prose from the outside.

## Genre table

| Genre                    | Keep                                                                                | Drop                                              | Do not                                     |
| ------------------------ | ----------------------------------------------------------------------------------- | ------------------------------------------------- | ------------------------------------------ |
| Technical / reference    | exact terms, code, measured numbers, caveats                                        | promotional adjectives, significance clauses      | simplify away precision                    |
| Academic                 | disciplinary terms, calibrated hedging, methods conventions (passive voice is fine) | inflated framing, empty novelty claims            | strip necessary qualification              |
| Business / decision memo | decision, owner, constraint, trade-off, dates                                       | inspiration, throat-clearing, restated background | manufacture urgency                        |
| Customer-facing          | concrete outcomes, prices, dates, what changed for them                             | internal jargon, hedging stacks                   | promise what the evidence does not support |
| Chat / conversational    | contractions, short sentences, directness                                           | headers, bold, lists unless they help             | invent slang or typos                      |

## Checks after editing

1. **Term check.** Every term outside `knows` is defined at first use. No definition for a term inside `knows`.
2. **Task check.** The first paragraph names the decision or action; the reader can stop there and still act.
3. **Length check.** The conclusion fits the `conditions` budget.
4. **Register check.** Compare against the genre row. A methods section that reads like a blog post fails even if the
   prose is clean.
5. **Readability probe.** Sample the three longest sentences and ask who they exclude. [trott2024readability] finds
   models can estimate and modify readability (r = 0.76 against human judgments) but with substantial variance; use the
   model estimate as a hint, then read the sentence.

## When the audience is not specified

For a review, or a draft where a field that changes the text can't be filled, return this and stop, without editing:

```
needs: audience
missing: role, task, conditions
suggested block:
  role: ...
  situation: ...
  knows: ...
  needs: ...
  task: ...
  conditions: ...
```
