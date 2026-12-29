---
name: writing/structure
description:
  Document-level shape - conclusion first, budgeted headings, titles that name the subject, no talk about the document
invocation: auto
---

# Structure

Handoff: `next: done`.

**Concept.** A document's shape serves its subject: the reader meets the finding first, and nothing in the frame (the
title, the headings, the opening) talks about the document or its reader instead of the subject. This node narrows
[[writing]] at the document level. Sentence-level patterns belong to [[writing/prose]]. Evidence tiers and citation keys
follow [../prose/references/patterns.md](../prose/references/patterns.md).

<!-- prettier-ignore-start -->
| # | Rule | Check | Evidence tier |
| --- | --- | --- | --- |
| P17 | Never write about the document ("This section will explore…", "The table below compares…") | No sentence has the document as its subject | C: humanizer |
| P22 | **Conclusion first.** The first paragraph states the finding about the subject (for steps: what the reader will have done when they finish), plus any consequence the reader must act on. It never defines the audience or explains how to use the document | Reading only paragraph 1, the reader can act | H: house rule; A context: advance organizers (`audience-and-structure/`) |
| P23 | **The title names the subject or the finding**: no audience, no genre suffix, no second person | No "for …", "a guide", "what you need to know" | H: house rule |
| P11 | **Headings are budgeted**: at least four lines of substance under each, no stacked levels, no heading that repeats the sentence beneath it | The linter's P11 count is 0 | C: wikipedia-ai-writing, humanizer; A context: freeburg2026markdown |
| P10 | **No markdown residue**: bold scatter, one-sentence bullets, inline-header lists, Title Case headings | Lists hold parallel items only | A: freeburg2026markdown; C: wikipedia-ai-writing |
<!-- prettier-ignore-end -->

Advance organizers (stating the point before the detail) improve learning and retention, with a small but consistent
effect. That is the evidence for P22 (`audience-and-structure/` in the research folder above).

<!-- prettier-ignore-start -->
| Rule | In | Out | Source |
| --- | --- | --- | --- |
| P22 | "Backup tool A is ahead of tool B on public proof; tool B's faster-restore claim has no public source." | "This guide is for new support engineers. We assume you know what a backup is. Sections 4–7 hold the evidence." (never) | U |
| P22 | Incident note: "Checkout failed for 40 minutes because the payment key expired." | "This document describes the incident timeline and our learnings." | U |
| P23 | "Backup tool A leads tool B on public proof for file restores" | "Backup tool A vs tool B: a support engineer guide" (never) | U |
| P23 | "Expired payment key stopped checkout for 40 minutes" | "What you need to know about the checkout outage" | U |
| P11 | One H2 over three paragraphs of substance | An H3 over every paragraph, and a "Conclusion" heading over one sentence | E |
| P17 | "Tool A restores in 4 minutes; tool B in 9." | "The table below compares restore times." | E |
<!-- prettier-ignore-end -->

When the finding is contested, the title uses the subject: "Backup tool A vs tool B: public proof for file restores".

## Worked example: an opening with document talk (P22)

Before (opening of a comparison report):

> Backup tool A is ahead of tool B on public proof, and tool B claims faster restores that no public source yet backs.
> Before a support call, learn the verdict on each of the 11 differences (section 2) and the line to say for each
> (section 3). Where our sources are silent or conflict, use the holding line ("let me confirm with our product team")
> instead of improvising.

> This guide is for new support engineers who will hear about tool A in conversations. Tool A is a backup service that
> publishes its restore tests. We assume you know what a backup is and that rsync copies files. We explain each storage
> term in plain words where it first appears and again in the glossary (section 8). Section 2 also lists the terms its
> tables use. Sections 4 to 7 hold the evidence, for when someone asks how we know.

After:

> Backup tool A is ahead of tool B on public proof, and tool B claims faster restores that no public source yet backs.

The first paragraph answers the report's question, and the reading instructions and reader assumptions are gone.

Reading instructions and reader assumptions the author still wants go in a separate note, never in the document
([[writing/audience]]: the block shapes the text from outside it).
