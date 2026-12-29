---
name: writing/instructions
description:
  Steps a person follows by hand (README section, printed card, PDF, wiki page, chat reply) - so they finish the task
  and can recover from any mistake or misreading
invocation: auto
keywords: ["how-to", "step-by-step", "instructions", "walkthrough", "setup steps", "troubleshooting", "guide", "manual"]
---

# Instructions a person follows

Handoff: `next: done`. Node of [[writing]]: its axioms (W1–W9) bind every rule here.

A person following steps is in the middle of a task, often stuck, and may blame themselves when a step goes wrong.
Software and vendors are often hostile (vague errors, hidden settings, flows that dead-end). The instructions absorb
that difficulty; the reader never pays for it. Evidence: a printed alarm-clock guide for a 94-year-old color-blind
reader, where every persona stop became a rule (chat provenance 2026-12-03, `alarm-clock/`), and a networked-speaker
setup in which the vendor app gave no reasons (2026-12-13). The same rules held for both readers.

Rules use the concept → rule → example layout from [[skill-authoring]]. Templates (error table, symptom index, branch
and return): [references/recovery.md](references/recovery.md). Pictures: [[writing/instructions/visuals]]. Printed
output: [[writing/instructions/print]].

## Contract

1. **Audience block**: a short description of the reader (who they are, what they know, the task, the conditions they
   read in), in the format of [[writing/audience]], including `limits` (eyesight, color vision, hands, tech comfort,
   tools they lack). Each of the five `limits` is known, or written as `unknown`. Don't guess.
2. **The reader's goal and setup.** Their setup (an isolated network, an old device, no camera) is the requirement, not
   an obstacle.
3. **Medium**: README ([[writing/readme]]), printed or PDF ([[writing/instructions/print]]), web page, or chat.

When an input is missing or a limit is `unknown`, ask the user. An agent that can't ask (a subagent) follows this table,
then ends its report with the questions still open and every assumption it made.

<!-- prettier-ignore-start -->
| Missing | Strictest case to draft for |
| --- | --- |
| A limit | Assume the limit is present: low vision · color blind · stiff hands · new to the tool · no smartphone, camera, or admin rights |
| Setup | The most constrained common setup (for software: Windows, no admin rights, no package manager; for a device: no access to the router's admin page, and possibly a separate network for devices, whose name goes in a blank for the helper to fill in), with a branch only where the steps differ (I15). Assume there may be custom settings the task could erase or bypass (an isolated network, firewall rules, changed passwords) |
| Other audience fields (situation, knows, conditions) | At home, alone, no time pressure, knows nothing about the tool. Defaults fill only fields the brief leaves empty; a stated role ("junior developer") wins. This table is how [[writing/audience]] fills a block while drafting steps, so drafting never stops on `needs: audience` |
| Model, version, or product within a known kind | A generic stand-in, labeled as one (V5). Describe messages in general terms rather than quoting them. Example: "a password manager" with no product named |
| Medium | Print |
| Goal, or even what kind of thing it is | Stop and return `needs: goal`. There is nothing to draft against. Example: "write setup steps" with no device or software named |
<!-- prettier-ignore-end -->

Tie-breaks for these defaults:

1. **System-level work goes to the helper.** A step that needs admin rights, a gateway or firewall rule, or recording
   and restoring settings goes in the helper doc's checklist (I24). The reader's copy gets one line in its place: "Your
   helper has set up the network for the printer." When there is no helper, the step stays in the reader's copy, with
   its own visual and recovery.
2. **`conditions` sets the length and `limits` sets the wording.** A rushed reader with low vision gets few steps in
   plain words (large type where the medium allows it), not long text.
3. **Any change the task makes, the doc records, and it says where the reader ends up** (I11). Network settings are one
   case. Turning off a browser's own password saving after moving the passwords elsewhere is another.
4. **If the strict defaults make the task impossible, relax the fewest of them.** Draft for the simplest setup where the
   task works, keep the stricter setup as a branch (I15), and list the conflict as an open question. Example: "no
   smartphone" against a thermostat whose app is optional. Draft the setup on the thermostat's own screen, and give the
   app as a branch.

A subagent's draft covers workflow steps 1–5, including rendering and viewing a PDF when the medium is print. The caller
runs steps 6–8.

## Foundation: don't assume

**Concept.** Kindness, for a reader unfamiliar with the tool, means not assuming how they should do things or how they
feel about it. An assumed workflow leaves them with no way forward, or quietly undoes the safety they set up. An assumed
feeling ("this part is scary") is the same mistake made about the reader instead of the setup.

| #   | Rule                                                                                                         |
| --- | ------------------------------------------------------------------------------------------------------------ |
| I0a | Fit the steps to the reader's stated goal and setup. When one path won't work for them, give the alternative |
| I0b | Describe what happens and why. Never name a feeling for the reader ("unfamiliar", not "scary")               |
| I0c | Offer choices with what each leads to. The reader decides                                                    |

<!-- prettier-ignore-start -->
| Rule | In | Out |
| --- | --- | --- |
| I0a | "Your phone stays on your home Wi-Fi; the speaker joins the device network over Bluetooth" | "Connect your phone to the same network as the speaker" (one flat network assumed) |
| I0b | "The whole display flashes. That happens after any power cut; the time needs setting again" | "Don't panic if the display flashes!" |
| I0b | "The command prints about 40 warnings; they are expected on first run" | "Scary-looking warnings will appear" |
<!-- prettier-ignore-end -->

## A. Orientation: the reader can always tell where they are

**Concept.** At every step the reader can name the thing in front of them, its state, and where they are in the task,
using only what they can see and the words on the page.

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| I1 | Name a state by **presence, position, shape, count, or rhythm** (steady vs. blinking), never by degree (shade, brightness, color, size). When the device tells states apart only by color, add a timed wait or a check on another device | No state is told apart by a color or intensity word alone |
| I2 | **One name per thing**, the one printed on the device or screen, spelled as shown and glossed once. Use the reader's own words when they report back | Each control has one name throughout; the glossary line comes first |
| I3 | **Every reference resolves from where the reader stands.** Set the orientation before left and right; use the section name plus the page, not "next page" | No bare "left", "next page", or "step 5" when there are two lists |
| I4 | **List the normal variations** a reader may see, so that none is read as a fault | Each indicator or output with several states has a table of them |
| I5 | Use one numbering scheme, or say why there are two | Two lists of steps either share a scheme or explain why they don't |
<!-- prettier-ignore-end -->

<!-- prettier-ignore-start -->
| Rule | In | Out |
| --- | --- | --- |
| I1 | "On: a dot shows. Off: no dot." ![In](assets/state-presence-in.svg) | "Dark when off, lit when on" (the reader took these as two shades of red) ![Out](assets/state-degree-out.svg) |
| I1 | "A ✓ appears next to the file name when it has synced" | "The file name turns green when synced" |
| I1 | A light that differs only by color: "The light on the far left blinks about once a second while it starts. Wait 3 minutes, then check that a web page loads on your phone." (rhythm, a timed wait, and a check on another device) | "Wait until the light turns from orange to green" |
| I2 | "Press **drowse** (this is the snooze)." Afterwards, always "drowse" | "drowse" on one page, "snooze" on the next |
| I2 | "Click **Add Product**", as the app spells it | "Click 'Add a device'" (paraphrased) |
| I3 | "Turn the clock so its back faces you. The **left** switch …" | "Slide the left switch" with no orientation (left and right swap when the device turns) |
| I3 | "See TO SET THE TIME, page 9" | "See the next page" (the pages get shuffled) |
| I4 | "No dot, one dot, or both: all normal" plus a table of the four states | "The dots may vary" |
| I4 | "`npm install` prints `deprecated` warnings; these are normal" | Silence, and the reader stops at the first warning |
| I5 | "These steps use letters, A to E, so they don't get mixed up with the alarm steps 1 to 7" | Steps 1–7, then A–E with no reason given |
<!-- prettier-ignore-end -->

## B. Foresight: nothing arrives unannounced

**Concept.** The reader learns about every unfamiliar moment, wait, effort, and likely failure before it happens, so
nothing in front of them is new and unexplained.

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| I6 | Explain an unfamiliar moment **before** it happens | The explanation comes before the step that triggers it |
| I7 | Say **why** a step exists when it looks backwards | A step that turns something off or undoes work gives a reason |
| I8 | State the **physical and environmental preconditions** (posture, grip, force, space, time, tools) before the step that needs them | Holds, two-hand actions, and setup space are named first |
| I9 | Replace a vague amount with **a number plus what it looks like** ("about 2 minutes; the light turns solid") | No "soon", "a while", or "a few" without a number |
| I10 | **Warn of likely failures at the step where they happen**, with the way past them | Each failable step has its recovery under it (section C) |
| I11 | A change the reader must undo later **names both ends**: the step that turns something off points to the step that restores it | Every disable has a pointer to the step that re-enables it |
| I12 | Steps where something could cross a trust boundary follow [[trust-boundaries]] | The warning comes one step before the prompt |
<!-- prettier-ignore-end -->

| Rule | In                                                                                   | Out                                                                          |
| ---- | ------------------------------------------------------------------------------------ | ---------------------------------------------------------------------------- |
| I6   | "The light flashes green. That's normal: it's ready to be set up." Then the step     | The step, then a flashing light with no explanation                          |
| I7   | "Turn the alarm OFF first. This keeps it quiet while you set it."                    | "Turn the alarm OFF." (the reader is setting the alarm)                      |
| I8   | "Sit down. Put the clock on a table. Press both together, firmly, and keep holding." | "Press both buttons."                                                        |
| I8   | "You'll need a paperclip and about 10 minutes near the router."                      | A paperclip first mentioned at step 6                                        |
| I9   | "The alarm rings again about 10 minutes later." / "every day, weekends too"          | "Rings again soon." / "every day" (weekends?)                                |
| I11  | "Step A turns the alarm off. Step E turns it back on. Don't skip step E."            | Step A switches the alarm off; step E switches it on, and nothing links them |
| I11  | "`git stash` puts your changes aside; step 6 (`git stash pop`) brings them back"     | `git stash` in step 2, with no mention of getting the changes back           |

## C. Recovery: every mistake has a way back

**Concept.** Wherever a reader can go wrong (overshooting, being interrupted, taking the wrong branch, misreading a
state, or meeting an error), the way back is written at that spot, costs as little as possible, and never blames them.

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| I13 | Put a **recovery line at the step where the mistake happens**: overshooting, interruption, wrong branch | No recovery is only on a separate troubleshooting page |
| I14 | Say whether it's **safe to retry or pause**, when it is | "Nothing will break" / "the numbers stay where they are" wherever it's true |
| I15 | A branch says **where to go, what to redo, and where to come back** | Every "go back to" has a "then come back here" |
| I16 | Every step that can fail gets **what you see → why → fix**, using the literal message | The table is under the step, and messages are quoted exactly |
| I17 | **Cheapest fix first; destructive fixes last**, with what they erase | A reset is never the first row; it says what it erases |
| I18 | **Never blame the reader.** A vendor's quirk is named as the vendor's | No "you didn't", "you forgot" |
| I19 | A **symptom index** in the reader's words, ending at a person: "Still stuck? Phone …" with the contact filled in | The last line of recovery is a person, not "contact support" |
| I20 | When a reader reports a failure the doc didn't cover, **add it in their words** before any other change | The reported symptom appears verbatim in the symptom index |
<!-- prettier-ignore-end -->

<!-- prettier-ignore-start -->
| Rule | In | Out |
| --- | --- | --- |
| I13 | "Went past the time? Keep holding; the numbers go all the way round and come back." | A troubleshooting page, 6 pages later, says how to fix overshooting |
| I14 | "Hands tired? Let go and rest. The numbers stay where they are." | Silence: the reader doesn't know whether letting go undoes the work |
| I14 | "Ctrl-C is safe here; rerun the command and it resumes from the last file." | "Don't interrupt the process." |
| I15 | "Not right? Go back to step 3 on page 4. Hold until the dot changes. Then do step 4 again, and come back here." | "Not right? Go back to step 3." |
| I17 | Restart → move closer → wired → factory reset ("erases all its settings") | "Factory reset it" as the first fix |
| I18 | "The app can't see the speaker yet." / "The app hides this option until it can't find the speaker. That's odd, but it's how it works." | "You didn't enable Bluetooth." |
| I19 | Heading "Small numbers counting up 1, 2, 3?" (what they see) | Heading "SEC mode enabled" (what the manual calls it) |
<!-- prettier-ignore-end -->

## D. Load: the reader carries only what they need

**Concept.** Every word, picture, and step costs the reader attention. They get exactly what they need to act, and
anything meant for someone else goes in another document.

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| I21 | **One action per step**, in order | No step joins two actions with "and then" |
| I22 | **Plain words for what happens** | No jargon or alarm words ("fatal", "bricked", "no backup battery") |
| I23 | Include what the reader acts on or will notice. Something they will notice but can ignore gets **one line** | Each item that can be ignored has exactly one sentence |
| I24 | **Separate readers get separate documents.** Helper notes, sources, and evidence (documented or inferred) go in a helper doc | The reader's copy names no repo paths, sources, or build steps |
<!-- prettier-ignore-end -->

| Rule | In                                                                                               | Out                                                                                |
| ---- | ------------------------------------------------------------------------------------------------ | ---------------------------------------------------------------------------------- |
| I22  | "Needs setting again after a power cut"                                                          | "No backup battery"                                                                |
| I23  | "The middle switch has three spots: ON, SEC and OFF. You never need SEC."                        | SEC unexplained (the reader stops) / a paragraph explaining SEC (the reader stops) |
| I23  | "Ignore the `--verbose` lines; the last line says OK or FAILED"                                  | A walkthrough of every log line                                                    |
| I24  | The reader's PDF, plus `helper-notes.md` with sources, a test plan, and which facts are inferred | "Photos are in the assets/ folder" in the reader's PDF                             |

## E. Show: a picture beside every step

Owned by [[writing/instructions/visuals]] (V1–V5): each step has a visual, marks don't depend on color and never cover
what they point to, the marks get a legend, images show states the same way the text names them, and images match the
reader's exact model.

## Workflow

1. Get the audience block with `limits`, and the goal, setup, and medium (Contract).
2. If there is a helper, or background the reader doesn't need, write the helper doc first: what the reader will operate
   (a device's controls, an app's screens, a CLI's commands, flags, and outputs), the states each can show, what's
   documented and what's inferred, and sources (I24). In a repo, it goes next to the reader's doc (`CONTRIBUTING.md`,
   `docs/maintainers.md`), never inside it.
3. Draft the steps against A–D. Add a visual to each step (E).
4. Recovery pass: walk each step and ask what goes wrong there. Add I13–I17 at the step and build the symptom index
   (I19) from [references/recovery.md](references/recovery.md).
5. Build the medium (print: [[writing/instructions/print]]; README: [[writing/readme]]; web page or chat: the same
   markdown, with no page-based rules: cross-references use section links instead of page numbers).
6. Structure and prose passes: [[writing/structure]], [[writing/prose]].
7. [[writing/reader-test]] with personas built from `limits`, until 2 in a round finish. It runs last, so no later edit
   goes untested.
8. With a real reader: the helper fills in the blanks (contacts, times), runs a test, and watches the reader try once in
   silence ([[writing/reader-test]] R9).

## Checks

- Every rule I1–I24 checked against the draft. Every failable step has its table or line.
- No state word that depends on color or shade alone. No bare left or right without an orientation.
- Every "go back to" has a "come back here"; every disable has a step that restores it.
- The reader's copy has no helper material; every blank to fill in is listed in the helper doc.
- [[writing/reader-test]] log: at least 2 personas finished.
