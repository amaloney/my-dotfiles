# Before and after

Generic examples for training and self-check. Real drafts in
`~/Development/proserv/research/deslop-prose/ research/topics/llm-prose-markers/fixtures/`.

## 1. Product note (P01, P02, P07, P16)

Before:

> Here's the thing: shared drafts aren't just a feature—they're a whole new way to collaborate. For months our team was
> drowning in files named final_v7.docx. Let that sink in. Now two people can edit at once, and every change appears
> live. It's seamless, and it's free on every plan.

After:

> Shared drafts are out today. Two people can edit the same document and see each other's changes as they type. Comments
> stay attached to the sentence they are about. It is free on every plan.

Edits: P02 run-up deleted; P01 contrast replaced by the claim; P07 "seamless" dropped; P09 em dash removed; P16 closer
cut; "drowning in files named final_v7.docx" kept because it is a concrete fact the author supplied.

## 2. Technical paragraph (P07, P08, P05)

Before:

> The implementation of the optimization of query planning represents a pivotal enhancement, underscoring our commitment
> to robust performance and highlighting the intricate interplay between caching and parallelism.

After:

> We rewrote query planning to use cached plans, which cut median latency from 41 ms to 12 ms. Caching and parallelism
> interact: raising worker count past 8 made the cache miss rate worse.

Edits: P08 nominalizations replaced with verbs; P05 trailing analysis cut; P07 watch words removed; the measurement
added only because the author supplied it — a reviewer never invents the number.

## 3. Structure-heavy report (P11, P10, P03)

Before:

> ## Overview
>
> The migration is important.
>
> ## Why This Matters
>
> Teams need faster builds.
>
> ## Key Details
>
> **Duration:** three weeks.
>
> ## Conclusion
>
> In conclusion, the migration will deliver value across many dimensions.

After:

> The migration takes three weeks and cuts build times by half. We schedule it for the week of 12 January; the only
> blocker is the staging database copy, which needs an owner by Friday. Staging access, the rollback plan, and the owner
> decision follow.

Edits: P11 headings deleted (each covered one paragraph); P10 inline-header bullet folded into a sentence; P03
transition cut; the point moved into the first sentence.

## 4. Chat reply (P13, P06, P14)

Before:

> Great question! You're absolutely right that this could potentially possibly be a caching issue. Studies show that
> most latency problems are cache-related. I hope this helps!

After:

> Your cache hypothesis fits the evidence: hits drop to 60% after deploy. Check whether the deploy changed the cache
> key; that would explain the drop. If it did not, the next suspect is connection reuse.

Edits: P13 wrapper deleted; P14 hedge stack collapsed to the one hedge the evidence supports; P06 "studies show"
replaced by the observation the author had.

## 5. Command with a buried verb (P20, P21)

Before:

> Before a customer call, learn the verdict on each of the 11 differences (section 2) and the line to say for each
> (section 3).

After:

> Learn the verdict of each difference before a customer call. Have the line to say for each ready.

Edits: the condition moves behind the action; the second action becomes its own sentence; the section numbers go
because the reader is already in the document. A reader who stops after the first clause still has the instruction.

## 6. Opening that addresses the reader instead of the subject (P22, P20, P17)

Before:

> Chainguard is ahead of Anaconda on public proof, and Anaconda claims a wider reach that no public source yet backs.
> Before a customer call, learn the verdict on each of the 11 differences (section 2) and the line to say for each
> (section 3). Where our sources are silent or conflict, use the holding line ("let me confirm with our product team")
> instead of improvising.
>
> This guide is for new Anaconda sales engineers who will meet Chainguard in customer conversations. Chainguard is a
> competitor that sells fixed, security-patched Python packages. We assume you know what Python is and that pip and
> conda install Python packages. We explain each security term in plain words where it first appears and again in the
> glossary (section 8). Section 2 also lists the terms its tables use. Sections 4 to 7 hold the evidence, for when
> someone asks how we know.

After:

> Chainguard is ahead of Anaconda on public proof, and Anaconda claims a wider reach that no public source yet backs.
> Chainguard publishes a process article, documentation, and a way to check how each file was built; Anaconda publishes
> one product page and one press release. Where the sources are silent or conflict, the comparison marks the claim as
> stated only, never as documented.

Edits: the first sentence already carried the finding, so it stays and the reader instructions leave (P22, P20). The
second paragraph defined the audience and narrated the document; it is deleted (P22, P17). The evidence grading stays
because it is a property of the comparison, not an instruction. The audience block still shaped the wording: plain
definitions at first use, no security jargon.

## 7. Title addressed to the reader (P23)

Before:

> Chainguard vs Anaconda for fixing vulnerable Python packages: a sales engineer guide

After:

> Chainguard leads Anaconda on public proof for vulnerable Python fixes

Edits: the audience leaves the title and the finding takes its place; the genre suffix goes with it. A filename may stay
descriptive, but the H1 and the document title name the subject or the finding, never the reader.

## Review output example

| #   | Location    | Pattern | Problem                                 | Replacement                    | Evidence |
| --- | ----------- | ------- | --------------------------------------- | ------------------------------ | -------- |
| 1   | intro.md:4  | P01     | "isn't just X, it's Y" delays the claim | "Shared drafts are out today." | C        |
| 2   | intro.md:4  | P09     | unspaced em dash joins two claims       | split into two sentences       | A        |
| 3   | intro.md:9  | P07     | "seamless" carries no meaning here      | delete the adjective           | A        |
| 4   | intro.md:11 | P16     | one-line closer repeats the paragraph   | cut                            | C        |

Counts before/after: P01 2->0, P09 4->0, P07 3->0, P16 2->0. Dropped facts: none. Open: whether "free on every plan" is
still true after the pricing change; author to confirm.
