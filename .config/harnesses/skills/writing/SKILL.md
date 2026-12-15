---
name: writing
description:
  The writing concept - text a specific reader can use to act, with every claim intact. Routes to sub-skills that narrow
  it per artifact (chat reply, README, printed guide, report, software message) and per pass (audience, structure,
  prose, reader test)
invocation: auto
keywords:
  [
    "write",
    "rewrite",
    "draft",
    "prose",
    "deslop",
    "review this text",
    "audience",
    "title",
    "headings",
    "how-to",
    "step-by-step",
    "instructions",
    "walkthrough",
    "setup steps",
    "troubleshooting",
    "guide",
    "manual",
    "readme",
    "README.md",
    "screenshot",
    "error message",
    "dialog",
    "CLI output",
    "user-facing",
    "UX copy",
    "log message",
    "report",
    "reader test",
    "persona",
  ]
---

# Writing

Handoff: `next: done`.

**Concept.** Writing is text that a specific reader can use to act: it reaches them in their conditions and their
limits, says what they need first, and keeps every fact the author had. The concept defines that space. Each sub-skill
**narrows** it for one artifact or one pass, as a regularization narrows a model's space. Examples mark hard edges and
say where each edge comes from. The structure follows [[skill-authoring]] ("Hierarchical skills").

## Axioms: bind every node

A node may add constraints, never remove these. Source: **U** for a user preference, **L** for a limit of the space (the
reader, the medium), **E** for evidence.

| #   | Axiom                                                                                                | Source | Hard cutoff (never)                             |
| --- | ---------------------------------------------------------------------------------------------------- | ------ | ----------------------------------------------- |
| W1  | **No invented specifics**: no new names, numbers, dates, examples, or anecdotes                      | U      | A rewrite that adds a plausible detail          |
| W2  | **Facts outrank style**: every number, negation, hedge, link, code span, and quotation survives      | U      | Dropping a negation to make a sentence flow     |
| W3  | **The audience gates every choice**: no edit without a reader to justify it ([[writing/audience]])   | E      | Inferring a reader from the text                |
| W4  | **No fake humanity**: no planted typos, random fragments, or manufactured hedging                    | U      | "Honestly, I kinda think…" added to sound human |
| W5  | **No singular first person** in documents; voice is `we`, or none ([[writing/chat]] narrows further) | U      | "I believe" in a report                         |
| W6  | **US English spelling**, prose and identifiers alike                                                 | U      | "colour", `normalise_input()`                   |
| W7  | **No employer, customer, competitor, or vendor names** in skills or tracked files. Name the role     | U      | A named product in a skill's example            |
| W8  | **Unsourced claims are flagged, not deleted**: `[unsourced]`, and the author decides                 | U      | Silently cutting a claim with no source         |
| W9  | **Don't name the reader's feelings**: a moment is unfamiliar, not "scary"                            | U      | "Don't panic!"                                  |

## Routing

By artifact. Use every row that applies: the constraints of all the matching nodes **intersect**.

| Writing…                                      | Nodes                                                                                         |
| --------------------------------------------- | --------------------------------------------------------------------------------------------- |
| An agent's reply to the user                  | [[writing/chat]]                                                                              |
| Steps a person follows by hand (any medium)   | [[writing/instructions]] (→ [[writing/instructions/visuals]], [[writing/instructions/print]]) |
| A README                                      | [[writing/readme]] + [[writing/instructions]] for any steps                                   |
| A research or decision report                 | [[writing/report]]                                                                            |
| Text software shows a person                  | [[writing/ui-messages]]                                                                       |
| Any document, as a review or rewrite          | the passes below                                                                              |
| A step that could cross an isolation boundary | [[trust-boundaries]] (outside this concept; linked)                                           |
| A skill                                       | [[skill-authoring]] for structure, then the passes below                                      |

By pass, in this order:

1. [[writing/audience]]: the reader block, including `limits`.
2. [[writing/structure]]: conclusion first, headings, titles, no document talk.
3. [[writing/prose]]: sentence-level patterns, the linter, and scoring.
4. [[writing/reader-test]]: personas who stop on confusion.

How many passes run depends on what a mistake costs the reader. A short text that someone reads once, with the writer on
hand, gets the node's own rules. A document someone acts on alone gets every pass.

| Artifact                                 | Audience                                                   | Passes                                     |
| ---------------------------------------- | ---------------------------------------------------------- | ------------------------------------------ |
| Chat reply                               | The user in this conversation: no block needed             | The node's rules only (C1–C6)              |
| Software message (dialog, error, CLI)    | From the task, or the product's users; a one-line block    | The node's rules (M1–M8), then prose       |
| Document: guide, README, report, skill   | Full block; drafting fills it from the task (see audience) | All four; reader-test before handing over  |
| Review or rewrite of someone else's text | Full block, given by the requester                         | All four; a missing block stops the review |

## Regularization

1. **A node narrows the space and never widens it.** A node that seems to need an exception to an axiom is a sign the
   axiom is wrong: change the axiom here, with the user, not in the node.
2. **Matching nodes intersect.** A README with steps satisfies `readme`, `instructions`, and `prose` at once.
3. **A conflict between siblings goes to the node more specific to the artifact.** Record the resolution as an example
   in both nodes. Example: `prose` watches overused words as a frequency signal, while `chat` bans them outright. In an
   agent's reply, `chat` wins.
4. **Examples carry their source** (U, L, E), and hard cutoffs are marked "never".

## Map

```mermaid
flowchart LR
    W[writing] --> AU[audience]
    W --> ST[structure]
    W --> PR[prose]
    W --> RT[reader-test]
    W --> CH[chat]
    W --> RP[report]
    W --> IN[instructions]
    W --> RM[readme]
    W --> UI[ui-messages]
    IN --> VI[visuals]
    IN --> PT[print]
    IN --> RM
    RM --> IN
    RP --> AU
    RT --> AU
    UI --> TB[trust-boundaries]
    TB --> UI
    IN --> TB
```

The map is a network, not a tree: cycles are allowed (`instructions` ↔ `readme`). Every link targets a stable node name
or rule ID, so a rename shows up as a broken link (`.harness/scripts/verify_skill_split.py`). Every node also links back
to `writing` (not drawn), so losing any one node strands no other ([[skill-authoring]] A29). Check:
`llm-skills-network build --graph --connectivity writing`.

## Shared tool

`scripts/lint_prose.py <file> --json` scans any draft and reports candidate pattern IDs. The concept owns the tool; each
node owns the IDs it checks (`P` IDs: [[writing/prose]] and [[writing/structure]]).
