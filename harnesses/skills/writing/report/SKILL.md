---
name: writing/report
description:
  Research and decision reports - every claim traceable to a source, verdicts only where evidence exists on both sides,
  Markdown plus PDF output
invocation: auto
---

# Reports

Handoff: `next: done`.

**Concept.** A report lets its reader make a decision, or hold a conversation, that rests only on claims they could
check. This node narrows [[writing]] for reports. The passes still apply: [[writing/audience]], [[writing/structure]]
(the finding comes first), [[writing/prose]], and [[writing/reader-test]].

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| RP1 | **No audience, no report.** The audience block lives in the report's frontmatter (`audience:`), never in its body | Frontmatter has the block; the body never mentions the reader |
| RP2 | **Define every acronym and product term at first use**, or in a glossary the first section links to | No undefined term outside the block's `knows` |
| RP3 | **Every claim about a product carries a source ID** that resolves to a URL in the Sources table. Mark vendor-authored and secondary sources | Each ID resolves; vendor sources are marked |
| RP4 | **Internal statements are labeled "internal, not citable"** and never decide a verdict | No verdict rests only on an internal row |
| RP5 | **A verdict needs cited evidence on both sides.** Where one side has none, the verdict is "not determinable", or is limited to what is documented | No verdict fills a gap with an assumption |
| RP6 | **Output is Markdown source plus PDF**, both kept in `reports/`. Slides are Markdown with `<!-- slide -->` separators, one landscape page per slide | Both files exist and match |
| RP7 | **Reader test with jargon-averse personas** (newcomer, senior, skeptic, rushed), via [[writing/reader-test]]. Stops also include an unsupported claim, a contradiction, and a missing "so what". Done when a round of at least two readers has **no** reader stopping (stricter than R7, which needs two to finish) | The round log is in the technical appendix |
<!-- prettier-ignore-end -->

<!-- prettier-ignore-start -->
| Rule | In | Out | Source |
| --- | --- | --- | --- |
| RP1 | Frontmatter: `audience: {role: support engineer, task: answer restore questions, …}` | Body opens: "This report is for support engineers who…" (never; [[writing/structure]] P22) | U |
| RP3 | "Tool A publishes monthly restore tests [S4, vendor]." | "Tool A is known for reliable restores." | U |
| RP5 | "Restore speed: not determinable. Tool B publishes no measurements." | "Tool A is probably faster, since tool B doesn't publish numbers." (never) | U |
| RP5 | Drug trial summary: "No head-to-head trial exists; the comparison is limited to placebo-controlled results." | "Drug A outperforms drug B" based on separate trials | E |
<!-- prettier-ignore-end -->

[[research]] produces the evidence. This node decides how it is written up.
