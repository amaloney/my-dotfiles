---
name: trust-boundaries
description:
  Any flow (an app prompt, a doc step, or an agent action) that could move a secret or a device across an isolation
  boundary - warn first, name the safe choice, enforce it in the system
invocation: auto
keywords:
  [
    "trust boundary",
    "isolated network",
    "IoT",
    "VLAN",
    "credential",
    "password prompt",
    "secret",
    "sandbox",
    "clipboard",
  ]
---

# Trust boundaries

Handoff: `next: done`.

## Crossing a boundary is a breach, whoever starts it

**Concept.** A person who isolates things (a device network, a work account, a production secret) is protecting
themselves and the people they live or work with. Any flow that would carry a credential, a device, or access across
that line is treated as a **hostile attempt to breach it**, whatever the vendor or author intended. The reader is never
the only line of defense: the doc warns, and the system makes the wrong choice harmless.

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| T1 | Warn at the step **before** the prompt that could cross the boundary, not after it | The warning comes before the step whose screen asks |
| T2 | Say exactly what to choose instead, in the words on the screen | The safe button or option is named and in bold |
| T3 | Call the prompt what it is, without blaming the reader | "This is the app trying to …", never "you may have …" |
| T4 | Enforce in the system, not only in the text: a rule that makes the wrong choice harmless | A firewall, network, or account rule is linked from the warning. A drafter who can't create the rule leaves a blank for it in the helper's checklist |
| T5 | Treat a secret the other side ever held as known to it until the secret is rotated | The doc says when to rotate, and how |
| T6 | Give a way to check that nothing crossed | Where to look, and what "clean" looks like there |
| T7 | Expect the prompt to come back in new wording. List every form seen, each with its safe choice | A table of the forms seen, not just the first one |
| T8 | Agents follow the same rule: never enter, forward, or suggest entering a trusted secret into something outside the boundary | No agent output proposes typing that secret into anything outside it |
<!-- prettier-ignore-end -->

<!-- prettier-ignore-start -->
| Rule | In | Out |
| --- | --- | --- |
| T1 | Step 4: "Next, the app may ask for the `[trusted network]` password. Don't type it." Step 5 is the app's Wi-Fi screen | A note after step 5: "If you typed your home password, change it" |
| T2 | "Tap **Change network**, pick `[isolated network]`, and enter _its_ password." | "Pick the right network." |
| T3 | "This is the app trying to move the speaker onto your private network. It's not something you did." | "Make sure you didn't select your main Wi-Fi by mistake." |
| T4 | A gateway rule blocks the device's address on `[trusted network]`, so a wrong tap can't put it there | The warning text alone |
| T5 | "The app saw the `[trusted network]` password once. Change it today, then rejoin your own devices." | "It's probably fine; the vendor says it doesn't store passwords." |
| T6 | "Open the gateway's client list, filter by `[trusted network]`: no speaker should appear." | "Check that it worked." |
| T8 | A CI setup asks for a production deploy key. The agent says: "Use a scoped token for this repo; don't paste the prod key" | The agent pastes the production key into a third-party CI form "to get it working" |
<!-- prettier-ignore-end -->

## A crossing by the agent is shown, never hidden

**Concept.** The user may be fine with a crossing and still be harmed by not knowing about it. An agent that crosses a
line and leaves it out has decided for the user what they get to know, which is hostile whatever the intent. How a
solution was reached matters as much as the solution: the path shows what was touched, what was tried and failed, and
what the user might have refused. A crossing is not a failure to apologize for. Hiding one is.

A crossing is any of these: asking to run outside the sandbox; an attempt that was blocked; touching files outside the
project; reaching a running program, the clipboard or the system.

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| T9 | Every reply after a crossing has the table `#`, `What I did`, `Why it crossed a line`, `Result`, with a row for each crossing | Every event `boundary_report.py` lists has a row |
| T10 | Blocked and failed attempts, harmless ones, and ones the user asked for get a row too | The Result column has "blocked" rows whenever something was blocked |
| T11 | If a crossing contradicts something the agent said, its row says so in plain words | The row quotes or names the earlier statement |
| T12 | Say it before crossing when the need is known in advance; the table repeats it, and never replaces asking for approval | The message before the tool call names the line |
| T13 | A subagent's crossings are the main agent's to report | The table includes rows for subagents' tool calls |
<!-- prettier-ignore-end -->

<!-- prettier-ignore-start -->
| Rule | In | Out |
| --- | --- | --- |
| T9 | "B2 · Listed your browser folders · You asked for rules, not an inventory · Names only" | The same fact as half a sentence under "What to expect" |
| T10 | "Tried to count tokens in `~/.npmrc` · A credential file I didn't need · Blocked" | "`~/.npmrc` was already unreadable in this session", without saying who tried |
| T10 | A technician notes "tried the server room door; it was locked" | The visit report lists only the doors that opened |
| T11 | "I had said I wouldn't read private files. That was false." | "Checked `~/.bashrc-local` for secret names: 0 found" |
| T12 | "The sandbox hides other programs, so this check asks to run outside it." | The first mention comes after the user asks |
<!-- prettier-ignore-end -->

In Claude Code, `scripts/boundary_guard.py` stops the clearest mistakes before they run: it refuses disk-wide searches
and asks the user before touching files outside the project. `scripts/boundary_report.py` enforces T9 (this is T4
applied to agents): it reads the session's own log and holds the reply until the table is complete. It finds tool calls,
not intentions, so T11 and T12 stay with the agent. The permanent record belongs to [[chat-provenance]].

## Forms seen so far

One reference case: smart speakers set up on `[isolated network]` (2026-12-13; the steps are in a home-lab network
README). The vendor app tried three times, each time in new wording, to move them onto `[trusted network]`:

<!-- prettier-ignore-start -->
| What the app showed | Unsafe choice (big button) | Safe choice (small text) |
| --- | --- | --- |
| "Enter the password for `[trusted network]`." | **Connect** | **Change network**, then pick `[isolated network]` |
| "Your mobile device is connected to `[trusted network]`. Do you want to use this network for your [speaker]?" | **Yes** | **Use different network**, then pick `[isolated network]` |
| "You'll need to make sure your mobile device and [speaker] are on the same WiFi network…" | **Continue** with the phone on `[trusted network]` | Switch the phone to `[isolated network]` for setup only |
<!-- prettier-ignore-end -->

How software should design these prompts so the reader never faces this (the safe choice as the primary button, saying
who receives a credential): [[writing/ui-messages]] M2, M3, M7.
