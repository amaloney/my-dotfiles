---
name: skill-authoring
description:
  Writing, editing, or splitting a skill so it does one job as well as possible - the one-job test, single ownership,
  and the concept → rule → example structure every skill uses
invocation: auto
keywords: ["SKILL.md", "skill", "references/", "authoring", "new skill"]
---

# Skill authoring

Handoff: `next: done`.

## The one job

**Concept.** Each skill does one job for one kind of caller, and does it as well as it can. When a skill gets more
complex, the complexity comes from linking skills together with `[[name]]`, never from one skill growing. A skill that
does two jobs does both less well: whoever loads it for one job also has to read the rules for the other, and when those
rules conflict, the caller has nothing to settle the conflict with.

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| A1 | The `description` names one job in one clause, with no "and" joining two jobs | Read it aloud: does it describe one task? |
| A2 | Every section serves that job. A section that serves another job or another reader moves to its owner or a new skill | For each section: would a caller doing this job ever need it? |
| A3 | One owner for each rule set. Every other skill links to it and never copies it | `grep` for a rule's ID: it is defined in one file only |
| A4 | Orchestrators route and leaves do the work | An orchestrator holds no rule tables |
| A5 | Run A1–A2 again whenever you add to a skill, not only when you create it | The diff adds nothing the description doesn't cover |
| A6 | If a split leaves a skill too thin to stand alone, merge it into the skill whose job it serves | The thin skill's description would only repeat a section of another one |
<!-- prettier-ignore-end -->

<!-- prettier-ignore-start -->
| Rule | In (one job) | Out (a second job hidden inside) |
| --- | --- | --- |
| A2 | `readme` keeps how screenshots get from the user into `assets/` | `readme` keeps recovery rules that a printed card needs just as much |
| A2 | `writing` reviews prose against an audience block | `writing` sets which dialog button should be the primary one |
| A3 | `discouraged-patterns` says "a person reading an error is the caller: see [[ui-messages]]" | `discouraged-patterns` copies the eight message rules, which then drift from the owner's |
| A1 | "Polars speed and memory rules, and when DuckDB is the better choice" (one job: fast tables) | "Prose review, task instructions, and network security" |
<!-- prettier-ignore-end -->

## Concept → rule → example

Skills state ideas at three levels and never let one level stand in for another. An analogy: a room's
[temperature](https://en.wikipedia.org/wiki/Temperature) is a **concept**. It is broad, it may be vague, and it averages
a huge number of states of the objects in the room. The
[partition function](<https://en.wikipedia.org/wiki/Partition_function_(statistical_mechanics)>) is a **rule**: an
explicit way to compute part of that concept. A measured room is an **example**, and it either agrees with the rule or
doesn't.

<!-- prettier-ignore-start -->
| Level | What it is | Its job in the skill |
| --- | --- | --- |
| Concept | A broad idea that gathers many cases together. It may be vague | Says what the rules are for. Decides a case that no rule covers, or two rules disagree |
| Rule | An explicit, checkable statement that computes part of a concept | What the agent applies and verifies |
| Example | One case, marked **in** (the rule holds) or **out** (a near miss that breaks it), from at least two domains. A visual rule carries an image | Marks the edge of the rule so a new case can be placed on one side of it |
<!-- prettier-ignore-end -->

Rules for writing at each level:

| #   | Rule                                                                                                                                                 |
| --- | ---------------------------------------------------------------------------------------------------------------------------------------------------- |
| A7  | Each section opens with its concept in a few sentences, then the rules in a numbered table, then an in/out example table                             |
| A8  | A rule can be checked: someone reading the output can say whether it held. If they can't, it is still a concept; break it into rules                 |
| A9  | An example never replaces a rule. An anecdote ("the dot on the left, up high") goes in the example column; the rule it shows goes in the rule column |
| A10 | Each rule has at least one in and one out example, and examples come from at least two domains (a device and software, say)                          |
| A11 | Out examples are near misses, not strawmen: the version a careful writer would plausibly produce                                                     |
| A12 | When a rule and the concept disagree on a case, the concept wins, and the rule gets fixed                                                            |
| A13 | No employer, customer, competitor, or vendor names in examples. Describe the role ("a speaker vendor's app")                                         |

| Rule | In                                                                                  | Out                                                                              |
| ---- | ----------------------------------------------------------------------------------- | -------------------------------------------------------------------------------- |
| A9   | Rule: "Name a state by presence, not degree." Example: "a dot shows / no dot"       | Rule: "Say 'the dot on the left, up high'" (one device, stated as the rule)      |
| A8   | "Every step that can fail has a what-you-see → why → fix table"                     | "Be kind to the reader" written as a rule (a concept, so nothing can be checked) |
| A10  | Rule shown by an indicator light (device) and by a file-sync status icon (software) | Three examples, all about the same clock                                         |

## Layout

| Path                     | Holds                                                              |
| ------------------------ | ------------------------------------------------------------------ |
| `<name>/SKILL.md`        | Frontmatter, `Handoff:` line, concepts and rules, workflow, checks |
| `<name>/references/*.md` | Long templates, catalogs, and evidence that only this skill uses   |
| `<name>/scripts/`        | Runnable checks. A command beats a description                     |
| `<name>/assets/`         | Images for visual rules                                            |
| `<name>/patterns.md`     | Pattern memory (GOOD/BAD pairs the skill asks agents to save)      |

Frontmatter needs `name` and `description`, because routing matches on the description. Add `keywords:` and
`extensions:` for automatic loading. Prefer tables to prose, and a few sharp in/out pairs to many weak examples. Leaf
skills do the work; orchestrators only route.

## Before done

1. Run A1–A6 on every skill the change touches, including the ones a split takes content from.
2. Grep every rule ID that was moved: one definition, and links everywhere else.
3. Check that every `[[name]]` resolves to `skills/<name>/SKILL.md`, and that every relative link to a file resolves.
4. Update the ownership table in `.config/harnesses/README.md`, and the routing table in `AGENTS.md` if a skill was
   added.
5. Prose review with [[writing]].
