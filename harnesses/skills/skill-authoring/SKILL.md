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
| A3 | `discouraged-patterns` says "a person reading an error is the caller: see [[writing/ui-messages]]" | `discouraged-patterns` copies the eight message rules, which then drift from the owner's |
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

## Complexity from simple parts

**Concept.** Complexity built from complexity is bad: when complex parts are combined, nobody can explain the whole by
reading the parts, and each fix adds another layer. Complexity is fine when it _emerges_ from parts that are each simple
on their own terms (steps, rules, ideas, directions, functions, skills). A complex system is, informally, "a large
network of relatively simple components with no central control, in which emergent complex behavior is exhibited"
(Mitchell 2006, `.harness/research/2026-12-14/complex-systems-network-thinking-mitchell-sfi-wp-2006-10-036.md`). Its
parts interact through limited channels, so the whole stays _nearly decomposable_: the parts can be separated, though
they still affect one another ([complex system](https://en.wikipedia.org/wiki/Complex_system)).

Barabási explains where that complexity lives. In a complex system "it is difficult to derive their collective behavior
from a knowledge of the system's components", and "behind each complex system there is an intricate network that encodes
the interactions between the system's components". Understanding the system takes "a map of the system's wiring
diagram". Dense coupling has a cost: "a local failure shifts loads to other nodes", and if the neighbors can't absorb
it, the failure cascades ([Network Science, ch. 1](https://networksciencebook.com/chapter/1),
`.harness/research/2026-12-14/network-science-chapter-1-introduction-barab-si.md`). For skills, the parts are the skills
and their rules, and the wiring diagram is the links between them. One job per skill (above) is the same concept applied
to the parts.

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| A14 | Each part is simple on its own terms: it can be stated in one sentence and checked without reading any other part | Read the part alone: can you say what it does and whether it held? |
| A15 | Complexity lives only in composition: links, order, routing, and pipelines. Never inside a part | No part holds branches for several jobs or modes |
| A16 | Parts meet through narrow, explicit interfaces (`[[name]]` links, a `Handoff:` line, a function signature, a numbered step's input and output) | Removing one part breaks only the links to it |
| A17 | When a part becomes complex, split it into simple parts before building on it. Never add a layer to manage complexity underneath | No wrapper, flag, or "meta" rule exists only to tame another part |
| A18 | The whole can be explained by tracing its simple parts. If an explanation needs a part's internals, that part is too complex | Explain the result in terms of part names only |
| A19 | Keep the wiring diagram as a map, and update it with every change: the ownership table in `~/.config/harnesses/README.md`, the routing table in `AGENTS.md`, and the dependency graph a split produces | Every `[[name]]` edge added or removed in the diff shows up in a map |
| A20 | A part's failure stays local. Skills form a **network, not necessarily a tree or a DAG**: cycles are allowed. Locality comes from links that target a stable node name or rule ID, never another part's internals, so a rename shows up as a broken link the checker reports | Every link names a node or a rule ID; deleting a part needs edits only in its direct linkers |
<!-- prettier-ignore-end -->

<!-- prettier-ignore-start -->
| Rule | In (complexity emerges from simple parts) | Out (complexity built on complexity) |
| --- | --- | --- |
| A14 | `instructions` rule I9: "replace a vague amount with a number plus what it looks like" | One reference file holding four rule sets and a test method, which had to be split |
| A15 | A guide that recovers from mistakes emerges from about 25 one-line rules applied step by step | One "be kind to users" rule with a paragraph of exceptions |
| A16 | `readme` links to [[writing/instructions]] for recovery rules and copies none of them | `readme` copies the recovery list, then the two copies drift apart |
| A17 | A function that grew a `mode=` flag is split into two functions | A wrapper adding a `strict=` flag on top of the `mode=` flag |
| A18 | A cellular automaton: one local rule per cell, and complex global patterns (Mitchell 2006, §5) | A config system whose behavior can only be predicted by reading every plugin's source |
| A19 | Adding `ui-messages` also adds its row to the ownership table and the `discouraged-patterns → ui-messages` edge | A new skill that other skills link to, appearing in no map |
| A20 | `writing/instructions` ↔ `writing/readme` link both ways, each to the other's node name: renaming either is caught by the checker | A link to "the third table in readme's SKILL.md", which silently points at the wrong table after an edit |
| A20 | A power grid with spare capacity near each node absorbs one failure (Barabási ch. 1) | A grid whose neighbors are already at capacity: one failure cascades |
| A14 | A numbered step that does one action (I21) | "Configure X and then, if Y, also Z, unless W" |
<!-- prettier-ignore-end -->

## Hierarchical skills

**Concept.** A skill **is** a concept: the space of output it accepts. Its sub-skills **regularize** that space: each
one narrows it for one artifact, pass, or setting, the way a regularizer narrows a model's solution space. Examples mark
the edges, and each example records where its edge comes from. A sub-skill is either a node (it holds rules) or a router
to finer sub-skills. The whole is a network: [[writing]] is the reference case, and [[code]] nests routers inside it
([[code/python]], whose nodes still await rule tables).

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| A21 | The concept skill states **axioms that bind every node**, a routing table, and a map of its nodes. It holds no node's rules | Every rule table in the concept is axioms; node rules live in nodes |
| A22 | **A node narrows and never widens.** It may add constraints, never relax an axiom. A node that needs an exception means the axiom changes, with the user | No node contains "except" against a concept axiom |
| A23 | **Matching nodes intersect.** When several apply, the output satisfies all of them | The routing table says "use every row that applies" |
| A24 | **Sibling conflicts go to the node more specific to the artifact**, and the resolution is recorded as an example in both nodes | Each known conflict appears as an example in both nodes |
| A25 | **Examples carry a source**: U (user preference), L (a limit of the space: reader, medium, device), E (evidence). A **hard cutoff** is an out example marked "never" | Every example row has a Source cell |
| A26 | **Node or reference?** Content with its own rule set is a node (`<parent>/<name>/SKILL.md`, `name: <parent>/<name>`). Templates for someone else's rules are a reference | Each `references/*.md` defines no rule IDs |
| A27 | **Only top-level skills reach the Skill tool**, so the concept's `keywords:` are the union of its nodes' keywords, and nodes load through `[[parent/name]]` links | A task phrased with a node's keyword loads the concept, which routes to it |
| A28 | **Rule IDs are unique across the network** (prefixes: W, P, I, V, PR, M, T, R, RP, C, A, CO, PK, EN, TB, CD, SE, BG, HY, DP, AK, DB, TD, PY, PT, TG, CF, MK, AS, PP, NM, ST, PS, PL, RI, MT, PX, RS, RC, RR, RT, RY, TY, RN, RU, ER, RO, SR, RV, TR, RG, RQ, CP, BS, WN, PW, BA, DN, BW, CV, MO, HO, CI, CQ). A new node takes an unused prefix that isn't a Source code (U, L, E) and adds it to this list | The checker finds no ID defined twice |
| A29 | **The network stays connected when any one node is lost.** Every node links directly to its concept, and the concept routes to every node | `llm-skills-network build --graph --connectivity <concept>` exits 0 |
| A30 | **Rule tables are machine-readable**: the first header cell is `#` and each row's first cell is a rule ID. That is the shape `llm-skills-network brief` parses into subagent briefs (`handoff-contract.md`, "Skill priming and briefs"). Example tables keep `Rule` as their first header cell | `llm-skills-network brief <node>` lists every rule ID the node defines |
<!-- prettier-ignore-end -->

**Connectivity (A29).** An agent reaches a node only by following links, one file at a time, so a node it can't reach
doesn't exist for it, and a node with no path back cuts it off from the axioms. The graph terms come from
[connectivity](<https://en.wikipedia.org/wiki/Connectivity_(graph_theory)>)
(`.harness/research/2026-12-14/connectivity-graph-theory-wikipedia.md`). A directed network is **strongly connected**
when it "contains a directed path from u to v and a directed path from v to u for every pair of vertices". A **cut
vertex** is one whose removal disconnects the rest. Strong connectivity alone isn't enough. A node whose only way back
runs through one sibling loses the axioms when that sibling is renamed or deleted, so the failure doesn't stay local
(A20). A direct link from every node to its concept makes the concept the only node whose loss matters, and losing the
concept is losing the network.

<!-- prettier-ignore-start -->
| Rule | In | Out | Source |
| --- | --- | --- | --- |
| A22 | `writing/chat` bans words that `writing/prose` only watches: narrower | A node that allows invented examples "for clarity" (widens W1) | U |
| A24 | Chat vs prose on watch words: chat wins in a reply; recorded in both | The conflict resolved silently in one node, so the other still says the opposite | U |
| A25 | "Never 'the red dot'" (L: a red/green color-blind reader can't tell the colors apart) | "Avoid color words" with no source, so nobody knows whether it is a preference or a limit | L |
| A26 | `writing/instructions/visuals` (rules V1–V5) is a node; `instructions/references/recovery.md` (templates) is not | A references file defining rule IDs, invisible to routing | U |
| A28 | Report rules renamed RP1–RP7 because R1–R9 belong to `reader-test` | Two "R3" rules, so a link to R3 is ambiguous | U |
| A29 | `writing/instructions/print` links to `writing/instructions` and to `writing` | `print` links only to `instructions`: strongly connected, but renaming `instructions` strands `print` (the checker reported this before the fix) | E |
| A29 | A road network where every town has a road to the capital and the capital to every town | Towns reachable only through one junction town: close the junction and they're cut off | L |
| A30 | `conda/packaging` heads its pin rules `\| # \| Rule \|`, and `brief` lists PK1–PK6 | The same rules headed `\| ID \| Rule \|`, or written as bullets: the brief shows no node rules, and the orchestrator has nothing to verify against | E |
| A30 | A barcode printed in the spot the scanner reads | The same barcode printed sideways on the back: the code is correct, but the scanner can't read it | L |
<!-- prettier-ignore-end -->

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

1. Run A1–A6, A14–A20, and (for a concept with nodes) A21–A30 on every skill the change touches, including the ones a
   split takes content from.
2. Grep every rule ID that was moved: one definition, and links everywhere else.
3. Check that every `[[name]]` resolves to `skills/<name>/SKILL.md`, and that every relative link to a file resolves.
4. Update the ownership table in `~/.config/harnesses/README.md`, and the routing table in `AGENTS.md` if a skill was
   added.
5. Prose review with [[writing]].
