---
name: writing/prose
description:
  Sentence-level review of a draft - removes LLM tells, keeps every claim, scores the result; the review and rewrite
  pass of the writing concept
invocation: auto
allowed-tools:
  - Read
  - Write
  - Edit
  - Grep
  - Glob
  - Bash
---

# Prose

Handoff: `next: done`.

**Concept.** Prose that reads as written by a person for a specific reader: every sentence carries information, and none
stages, inflates, or decorates it. This node narrows [[writing]] at the sentence level. The axioms W1–W9 still bind.
Document-level patterns (P10, P11, P17, P22, P23) belong to [[writing/structure]].

The research behind the rules: `~/Development/proserv/research/deslop-prose/research/topics/llm-prose-markers/` (corpus
evidence), the neighboring `deslop-tools/` note, and `audience-and-structure/`. Catalog with citations:
[references/patterns.md](references/patterns.md). Worked rewrites: [references/examples.md](references/examples.md).

## Contract

1. `draft`: a file path or pasted text.
2. `audience`: the block from [[writing/audience]]. When the artifact needs one ([[writing]] pass depth) and it's
   missing, return `needs: audience` and stop.
3. `sources`: bib keys, file references, or `none` (W8).
4. `mode`: `review` returns recommendations; `draft` returns rewritten text plus a change log.

In review mode the output is a numbered findings table (location, pattern ID, problem, replacement, evidence tier), then
the linter's before and after counts, the score, and the judgment calls left open. Review mode never rewrites silently.

## Workflow

1. Read the draft in full and list every claim: numbers, names, dates, links, code, negations, hedges, quoted speech.
2. Scan with `python3 <writing-folder>/scripts/lint_prose.py <file> --json`. The hits are candidates, not verdicts.
3. Audience and structure passes ([[writing/audience]], [[writing/structure]]), where the pass-depth table in
   [[writing]] calls for them. A software message skips both.
4. Sentence pass: apply P01–P09, P12–P16, P18–P21 with the smallest edit that fixes each.
5. Verify: re-run the linter, and compare the claim list against the revision. A surviving tell or a dropped fact sends
   the draft back to step 4. An unchecked rewrite leaves most tells in place.
6. Report in the format of [references/examples.md](references/examples.md#review-output-example).

## When to act

One sighting is enough for P01–P07, P09, P13, P20, P21. P08, P12, and P14–P19 need a second signal in the same passage.
Never touch quoted speech, code, legal or regulated wording, a documented house style, or text the author calls
deliberate. Reasons: [references/patterns.md](references/patterns.md#act-on-one-sighting).

| Rule                | In                                                         | Out                                                                  | Source |
| ------------------- | ---------------------------------------------------------- | -------------------------------------------------------------------- | ------ |
| One sighting (P01)  | "It's not just a feature, it's a new way to work" → cut it | Leaving it because it appears only once                              | E      |
| Second signal (P08) | Two noun piles in one paragraph → rewrite with verbs       | Rewriting a single, deliberate "implementation plan"                 | E      |
| Never (quoted)      | Keep "It's not just X, it's Y" inside a customer quote     | "Fixing" the customer's words                                        | U      |
| Watch words (P07)   | "robust" three times in a page → replace two of them       | Banning "robust" from every document (only [[writing/chat]] bans it) | E      |

## Scoring

Score 0 to 2 on each dimension, 10 in total. Below 6, revise before returning.

| Dimension    | 0                                 | 1                | 2                              |
| ------------ | --------------------------------- | ---------------- | ------------------------------ |
| Directness   | announces, stages the point       | mixed            | states the point               |
| Density      | cuttable sentences                | some padding     | every sentence carries weight  |
| Rhythm       | metronomic                        | some variation   | varies with meaning            |
| Evidence     | unsourced claims                  | partial sourcing | every claim sourced or flagged |
| Audience fit | wrong register or knowledge level | close            | matches the block              |

## Boundaries

Overused vocabulary is a signal in aggregate, not a ban. Voice follows the genre: methods sections keep passive voice,
and legal text keeps mandated phrasing. Don't optimize for AI detectors. Don't invent a persona or an opinion.
