# Pattern catalog

Evidence tiers: **A** = controlled or corpus study, **B** = single-genre study, **C** = catalog or practitioner
inventory (no controlled measurement found), **S** = published standard or guideline, **H** = house convention with no
external source. Keys match `references.bib` in `~/Development/proserv/research/deslop-prose`. Citation forms here are
short; the topic notes carry the exact claims.

<!-- prettier-ignore-start -->
| Id | Pattern | Before | After | Evidence |
| --- | --- | --- | --- | --- |
| P01 | Binary contrast (negative parallelism) | "It's not just a feature, it's a new way to work." / "This isn't about speed. It's about trust." | "Shared drafts are out today." | C: wikipedia-ai-writing; A context: reinhart2024style |
| P02 | Staged run-up, throat clearing | "Here's the thing." / "It's worth noting that..." / "Let's dive in." | Start with the claim | C: wikipedia-ai-writing, humanizer |
| P03 | Reflexive transitions and section summaries | "In conclusion," / "The key takeaway is" / "That said," at every paragraph head | Delete; let order carry the logic | C: wikipedia-ai-writing; B: herbold2023essays |
| P04 | Forced triads, rule of three | "faster, cleaner, and more reliable" where two items carry the point | Use the count the content needs | C: wikipedia-ai-writing ("LLMs overuse the rule of three") |
| P05 | Inflated significance, trailing analysis | "marking a pivotal moment", "highlighting the importance of X" | Keep the fact, drop the significance clause | C: wikipedia-ai-writing, humanizer |
| P06 | Vague attribution | "Experts agree", "studies show", "industry reports suggest" | Name the source, or flag `[unsourced]` | C: wikipedia-ai-writing; A: ji2023hallucination |
| P07 | Overused vocabulary | delve, intricate, underscore, pivotal, robust, leverage, seamless, tapestry, landscape, testament | The plain word, or delete the sentence | A: kobak2024excess, juzek2024delve; caution A: elattar2026features |
| P08 | Nominalization, noun piles | "the implementation of the optimization of throughput" | "we optimized throughput" | B: reinhart2024style, herbold2023essays |
| P09 | Em dash pile-up | "the plan—which we revised—failed" on every other line | Comma, colon, period, parentheses | A: freeburg2026markdown, czuma2026medrxiv, czuma2026congress |
| P10 | Markdown residue in prose | Bold scatter, bullets for a single sentence, inline-header lists, Title Case headings | Plain sentences; lists only for parallel items | A: freeburg2026markdown; C: wikipedia-ai-writing |
| P11 | Heading overuse, outline shape | H2 for every paragraph; "Challenges and Future Directions" endings | One heading per two or more paragraphs of substance; delete decorative headings | C: wikipedia-ai-writing, humanizer; A context: freeburg2026markdown |
| P12 | Sentence-length monotony | Four sentences in a row of 14-16 words | Split long ones, merge short ones where meaning allows | B: munoz2023contrasting |
| P13 | Sycophancy and chatbot residue | "Great question!", "You're absolutely right", "I hope this helps" | Delete the wrapper | A: sharma2023sycophancy, cheng2025elephant |
| P14 | Stacked hedges | "could potentially possibly be argued" | Keep the one hedge the evidence supports | C: humanizer |
| P15 | False ranges | "from onboarding to advocacy" with no real scale | List the items or name the span | C: humanizer |
| P16 | Dramatic fragments, one-line closers | "Let that sink in." / "Speed. That's the tradeoff." | Merge into the claim or cut | C: wikipedia-ai-writing, stop-slop |
| P17 | Writing about the document | "This section will explore...", "The table below compares..." | State the content directly | C: humanizer |
| P18 | Re-explaining what the reader knows | Restating the question; defining terms the audience block says they know | Cut to what the audience lacks | C: humanizer; A: rooein2023audience |
| P19 | Character residue | Curly quotes, stray markdown, emoji bullets, non-breaking spaces | Normalize to the document's convention | C: humanizer (weak alone) |
| P20 | Buried command | "Before a customer call, learn the verdict on each difference and the line to say for each." | "Learn each verdict before a customer call. Have the line to say for each ready." | H: house rule; S: iso24495 |
| P21 | Compound-complex sentence | One sentence with a fronted clause, two coordinated actions, and a trailing relative clause | Split into two or three sentences, one action each | H: house rule; S: iso24495 |
| P22 | Document talk and audience definition | "This guide is for new sales engineers. We assume you know what Python is. Before a call, learn the verdict..." | Open with the finding about the subject; delete the reader definitions and usage instructions | H: house rule |
| P23 | Audience or genre in the title | "Chainguard vs Anaconda for fixing vulnerable Python packages: a sales engineer guide" | Name the subject or the finding: "Chainguard leads Anaconda on public proof for vulnerable Python fixes" | H: house rule |
<!-- prettier-ignore-end -->

## Commands and sentence shape

A command earns its force from the first word. Two rules follow from that, and both are house conventions:

1. Lead with the verb. Move conditions, timing, and audience qualifiers after the action, or cut them. The reader who
   stops after the first clause still has the instruction.
2. One action per sentence. Coordination joins actions of equal weight; subordination carries one dependency. A
   sentence that stacks a fronted clause, two coordinated actions, and a relative clause makes the reader hold three
   things before acting. It reads as description, not instruction.

Before: "Before a customer call, learn the verdict on each of the 11 differences (section 2) and the line to say for
each (section 3)."

After: "Learn the verdict of each difference before a customer call. Have the line to say for each ready."

The same edit applies to non-imperative prose: "Although the migration is small, we scheduled it for January, which
gives the team time to prepare" becomes "We scheduled the migration for January. It is small, and the team needs the
time to prepare." [iso24495] covers short sentences and one idea per sentence at the guideline level; the
compound-complex ceiling itself is our convention, reported with tier H.

## No document talk

A report exists to say something about its subject. The first paragraph carries the finding; it never explains the
document, defines the reader, or tells the audience how to prepare. The audience block is an input to the writing, never
content inside it.

Before (opening of a comparison report):

> Chainguard is ahead of Anaconda on public proof, and Anaconda claims a wider reach that no public source yet backs.
> Before a customer call, learn the verdict on each of the 11 differences (section 2) and the line to say for each
> (section 3). Where our sources are silent or conflict, use the holding line ("let me confirm with our product team")
> instead of improvising.

> This guide is for new Anaconda sales engineers who will meet Chainguard in customer conversations. Chainguard is a
> competitor that sells fixed, security-patched Python packages. We assume you know what Python is and that pip and
> conda install Python packages. We explain each security term in plain words where it first appears and again in the
> glossary (section 8). Section 2 also lists the terms its tables use. Sections 4 to 7 hold the evidence, for when
> someone asks how we know.

After:

> Chainguard is ahead of Anaconda on public proof, and Anaconda claims a wider reach that no public source yet backs.
> The comparison below grades every claim by what a customer can check.

The first paragraph answers the report's question. The reading instructions and the reader assumptions are gone; if the
author needs them, they belong in a separate note the reader can open, not in the report.

## Titles

A title names the subject or the finding. It never names the audience, the genre, or the reader's relationship to the
text: no "for sales engineers", no "a guide", no "what you need to know". The audience block already decided who reads
it; repeating that decision in the title pushes the subject aside.

Before: "Chainguard vs Anaconda for fixing vulnerable Python packages: a sales engineer guide"

After: "Chainguard leads Anaconda on public proof for vulnerable Python fixes"

When the finding is contested, use the subject: "Chainguard vs Anaconda: public proof for vulnerable Python fixes". Both
answer what the report is about; neither addresses the reader.

## Act on one sighting

P01-P07, P09-P11, P13, P20-P23. These either damage comprehension (P01, P03, P06, P08), mislead or waste the reader's
time (P05, P06, P13, P22, P23), carry corpus-level evidence of model default (P07, P09, P10), or are mechanical
conventions with a single correct outcome (P20, P21).

## Act only with a second signal in the same passage

P08, P12, P14-P19. Careful writers use each of these deliberately. [elattar2026features] finds that most linguistic
indicators are strongly context-dependent; a single hit is not a defect.

## Never act

Quoted speech, code and configuration, legal or regulated wording, a documented house style, and text the author says is
deliberate. Preserve any em dash, heading, or three-item list the author explicitly wants.

## Word watchlist

Use as a frequency signal, not a ban: delve, intricate, underscore, pivotal, robust, leverage, seamless, tapestry,
landscape, testament, showcase, foster, navigate, meticulous, multifaceted, holistic, crucial, realm, nuanced,
paramount, embark, journey, testament. [kobak2024excess] measures abrupt post-ChatGPT frequency jumps for such style
words in 15M PubMed abstracts (13.5% lower bound for 2024 abstracts, up to 40% in some subcorpora); [juzek2024delve]
isolates 21 focal words and finds model tests consistent with RLHF as a cause. The list dates: treat it as evidence
about the past, not a permanent ban list.

## Rules with catalog-only evidence

P01, P04, P11 and parts of P02, P05, P06 appear in practitioner catalogs ([wikipedia-ai-writing], humanizer,
stop-slop) with no controlled measurement in our search. Use them, but in the findings table mark the evidence tier as
C. The same caution applies in reverse: absence of a citation is not absence of a problem.

## Spelling convention

US English is a house rule, not an AI tell: color, recognize, catalog, analyze, nominalization, center, license,
toward, modeled, labeled. The linter reports British variants as `SPELL` findings, and the rule reaches code
identifiers and filenames because mixed spellings read as carelessness even when every sentence is clean. No research
source backs this row; report it as a house convention, not as evidence.
