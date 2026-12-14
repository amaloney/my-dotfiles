---
name: reader-test
description:
  Test any text written for people (a guide, report, README, dialog copy) with subagent personas who stop at the first
  confusion - a stop is the text's failure
invocation: auto
keywords: ["reader test", "persona", "usability test", "confused reader", "review as a user"]
---

# Reader test

Handoff: `next: done`.

## A stop is the text's failure, never the reader's

**Concept.** The writer can't see what the text leaves out, because the writer already knows it. A reader who has only
the text, and the reader's real limits, finds the gaps by getting stuck on them. Confusion is the signal. Acted anger
adds nothing and hides where the confusion was: a persona may grumble, but what we record is the point where it stopped.

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| R1 | Build each persona from the audience block's `limits` and `knows` ([[writing]] `references/audience.md`): age, eyesight, color vision, hands, tech comfort, tools they lack | Each persona's brief names at least two real limits |
| R2 | Vary the personas (newcomer, skeptic, rushed, and someone with each sensory or motor limit the audience has) | No two personas in a round share the same set of limits |
| R3 | Give each persona only the artifact as the reader gets it (the PDF, the rendered page) and the persona brief. No coaching on the content | The prompt holds a path and a persona, nothing about what the text says |
| R4 | Read in order, in small chunks; **stop at the first point of confusion**: an undefined word, an unclear step, a picture that doesn't match its text, a dead end | The report names one stopping point |
| R5 | Report: where (page, step), the exact sentence, why it confused, and what would have removed the confusion. A persona that finishes lists its near-stops | Each report has all four parts |
| R6 | Fix every stop, rebuild, and run **fresh** personas (not the same ones again) in parallel | Each round's personas are new subagents |
| R7 | Done when at least 2 personas in one round finish the whole text without stopping | Two "finished" reports from the same round |
| R8 | Log the rounds: personas, stops, fixes | The log is next to the artifact, or in its appendix |
| R9 | When a real reader is available, watch them do the task once in silence. Each place they stall is a step to rewrite | The helper notes record the observation |
<!-- prettier-ignore-end -->

| Rule | In                                                                                                                              | Out                                                                                |
| ---- | ------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------- |
| R1   | "You are 94, protanope, with cataracts and stiff fingers; you have never used a smartphone. Read this guide to set your alarm." | "You are an elderly user."                                                         |
| R1   | "You are a data scientist new to this codebase who has never used Kubernetes. Read this onboarding page."                       | "You are a developer."                                                             |
| R4   | "Stopped at step 5: it says 'the PM light' and I don't know which light that is."                                               | "This is confusing and badly written!" (angry, with no stopping point)             |
| R4   | "Stopped at §2: 'SLO burn' is never defined."                                                                                   | A list of style preferences from a reader who finished                             |
| R6   | Round 2 uses three new subagents after the fixes                                                                                | Round 2 sends the revised text to the same subagents, who already know the answers |

Prompt template (one per persona, run in parallel):

```text
You are <persona from R1>. Read <path> in order, a page or section at a time. Stop at the first point where you are
unsure what something means or what to do next. Report: where you stopped (page, step), the exact sentence, why it
confused you, and what would have helped. If you finish, say FINISHED and list near-stops. Grumbling is fine; report the
stop, not your mood.
```
