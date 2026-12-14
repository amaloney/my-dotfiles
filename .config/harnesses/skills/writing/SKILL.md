---
name: writing
description:
  Research-based prose review for subagents. Recommends edits that remove LLM tells, enforce an audience contract, and
  keep every claim sourced.
invocation: manual
allowed-tools:
  - Read
  - Write
  - Edit
  - Grep
  - Glob
  - Bash
---

# Writing Skill

Handoff: `next: done`.

A subagent calls this skill to review a draft. The skill returns concrete recommendations for prose that reads like a
person wrote it for a specific reader. Every claim stays, and nothing is invented. The research behind the rules sits in
`~/Development/proserv/research/deslop-prose/research/topics/llm-prose-markers/` (corpus evidence), the neighboring
`deslop-tools/` note (what existing tools converge on), and `audience-and-structure/` (reader and ordering evidence).
The pattern catalog with citations is [references/patterns.md](references/patterns.md); worked before/after rewrites are
in [references/examples.md](references/examples.md).

## Contract

Inputs:

1. `draft`: a file path or pasted text.
2. `audience`: the block defined in [references/audience.md](references/audience.md). It names the reader, what they
   already know, what they must decide, and the conditions they read in. When the block is missing, return
   `needs: audience` and stop. Do not infer a reader from the text.
3. `sources`: bib keys, file references, or `none`. A claim without a source stays in the text and is flagged
   `[unsourced]`; we never delete a claim without the author's approval.
4. `mode`: `review` returns recommendations; `draft` returns rewritten text plus a change log.

Output in review mode is a numbered findings table with one row per issue: location, pattern id, the problem, the
replacement, and the evidence tier. After the table, report the before and after counts from the linter, the score
table, and the judgment calls left open. We never rewrite silently in review mode; the caller decides what to apply.

## Non-negotiables

1. No invented specifics. No new names, numbers, dates, examples, or anecdotes. A rewrite that adds a plausible detail
   has failed.
2. Facts outrank style. Every number, negation, hedge, link, code span, and quotation survives the review. Dropping one
   is a defect, not a trade-off.
3. The audience block gates every edit. A recommendation that cannot be justified against the block is not made. Block
   fields, genre table, and the term, task, length, register, and readability checks:
   [references/audience.md](references/audience.md).
4. The conclusion comes first. The first paragraph states the finding about the subject, plus any consequence the reader
   must act on; support and background follow. It never instructs the reader how to use the document, defines the
   audience, or narrates the document. Advance organizers improve learning and retention, with a small but consistent
   effect. Patterns P17 and P22: [references/patterns.md](references/patterns.md#no-document-talk).
5. Voice is first-person plural, `we`, never the singular first person. When the caller supplies a writing sample, match
   its rhythm and vocabulary.
6. Headings are budgeted: a heading needs at least four lines of substance under it. No heading per paragraph, no
   stacked levels, and no heading that repeats the sentence beneath it. Patterns P10 and P11:
   [references/patterns.md](references/patterns.md).
7. No fake humanity. No typos, no random fragments, no manufactured hedging. We fix the prose instead of disguising it.
   Patterns P14 and P16: [references/patterns.md](references/patterns.md).
8. Spelling follows US English: color, recognize, catalog, analyze, nominalization. The linter flags the British
   variants, and the rule covers code identifiers and filenames as well as prose. Word list and status as a house
   convention: [references/patterns.md](references/patterns.md#spelling-convention).
9. The title names the subject or the finding. No audience, no genre suffix, no second person: not "for sales
   engineers", not "a guide", not "what you need to know". Pattern P23 with a before/after:
   [references/patterns.md](references/patterns.md#titles).
10. Never be hostile to the reader, and never assume their workflow: fit their goal and setup, warn of likely failures
    before they happen, and show with pictures (a stick figure beats none). Instructions a person follows by hand
    explain unfamiliar moments before they happen (unfamiliar, not "scary": don't assume how the reader feels), never
    blame, explain every error that may happen (what you see → why → fix) at the step where it happens, and test with
    personas who quit when confused. Rules G1–G14: [references/guiding-humans.md](references/guiding-humans.md).
11. Vendor prompts that cross a trust boundary are hostile. When an app asks for credentials to a network or account the
    device must not reach, the doc warns at the step before, says what to tap instead, and backs it with a system rule
    that makes the wrong tap harmless. Software a person reads (dialogs, errors, CLI) follows S1–S8, with the speaker
    app's setup screens as the how-not-to catalog. Rules T1–T6:
    [references/guiding-humans.md](references/guiding-humans.md#trust-boundaries-vendor-flows-that-cross-them-are-hostile).

## Workflow

1. Read the draft in full and extract a claim inventory: numbers, names, dates, links, code, negations, hedges, and
   quoted speech. Every later edit is checked against this inventory.
2. Scan with `python3 <skill-folder>/scripts/lint_prose.py <file> --json`. The linter lists candidate hits with pattern
   ids, line numbers, and counts. Candidates are not verdicts: most linguistic indicators are context-dependent.
3. Run the audience pass. Check register, assumed knowledge, and vocabulary against the block, and flag anything the
   reader cannot use.
4. Run the structure pass. Conclusion first, one idea per paragraph, background after the point, headings within budget.
5. Run the sentence pass. Apply [references/patterns.md](references/patterns.md) P01 to P23, preferring the smallest
   edit that fixes the issue. One edit may clear several overlapping hits.
6. Verify. Re-run the linter and diff the claim inventory against the revised text. A surviving tell or a dropped fact
   sends the draft back to step 5. This step is the one that works: an unchecked single rewrite leaves most tells in
   place, and a second unverified rewrite can make the text worse.
7. Report. Findings table, before and after counts, score, residual risk, and open judgment calls. Format:
   [references/examples.md](references/examples.md#review-output-example).

## When to act

Act on what costs the reader; leave what careful writers do on purpose. One sighting is enough for P01 to P07, P09 to
P11, P13, and P20 to P23; P08, P12, and P14 to P19 need a second signal in the same passage; quoted speech, code, legal
or regulated wording, a documented house style, and text the author calls deliberate are never touched. Reasons and
evidence for each group: [references/patterns.md](references/patterns.md#act-on-one-sighting).

## Scoring

Report 0 to 2 on each dimension, 10 total. Below 6, revise before returning.

| Dimension    | 0                                 | 1                | 2                              |
| ------------ | --------------------------------- | ---------------- | ------------------------------ |
| Directness   | announces, stages the point       | mixed            | states the point               |
| Density      | cuttable sentences                | some padding     | every sentence carries weight  |
| Rhythm       | metronomic                        | some variation   | varies with meaning            |
| Evidence     | unsourced claims                  | partial sourcing | every claim sourced or flagged |
| Audience fit | wrong register or knowledge level | close            | matches the block              |

The score is a judgment aid. The findings table is the deliverable, and the counts are the evidence that the pass
happened.

## Boundaries

We do not ban words wholesale; overused vocabulary is a signal in aggregate. We do not apply one voice across genres:
methods sections keep passive voice, legal text keeps mandated phrasing, and chat keeps its register. We do not optimize
for AI detectors, which flip on single characters and miss real improvements. We do not invent a persona, biography, or
opinion the author never established.
