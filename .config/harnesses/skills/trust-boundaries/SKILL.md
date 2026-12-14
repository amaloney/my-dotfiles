---
name: trust-boundaries
description:
  Any flow (an app prompt, a doc step, or an agent action) that could move a secret or a device across an isolation
  boundary - warn first, name the safe choice, enforce it in the system
invocation: auto
keywords: ["trust boundary", "isolated network", "IoT", "VLAN", "credential", "password prompt", "secret"]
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
