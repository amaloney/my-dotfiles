---
name: writing/ui-messages
description:
  Text software shows a person - dialogs, error messages, CLI output, waiting screens, logs a person reads - so they
  know what happened, why, and what they can do
invocation: auto
keywords: ["error message", "dialog", "CLI output", "user-facing", "UX copy", "prompt text", "log message"]
---

# Messages software shows a person

Handoff: `next: done`. Node of [[writing]]: its axioms (W1–W9) bind every rule here.

## Software never works against the person using it

**Concept.** Every default, single path, and error message encodes an assumption about the user's setup. When the
assumption is wrong, the message is all they have to go on. Some software only works if the user gives up a safe setup
(isolated networks, least-access accounts), and keeps pushing them to give it up. That software is hostile however
polished it looks, because it stops people from using what they paid for in a safe way. Code we write supports a
least-access setup, or says plainly what it can't do and how to work around it without widening access.

Before writing a message, ask what the person is trying to achieve and what their setup might be. Log what the code saw
and decided (which device, which network, which address), and show the person that record in plain words.

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| M1 | Say what happened, why, and what to do. Each option is a specific action ("Switch Wi-Fi"), never "Continue" or "OK" | Every button label is a verb phrase naming its result |
| M2 | The safe choice is the primary button. Crossing a boundary takes an explicit second step | The default action changes no access |
| M3 | Never ask for a credential without saying who receives it and where it is kept | The prompt names who receives the secret and where it's stored |
| M4 | Support the user's setup, or state the limit honestly. Don't assume one flat network, one device, one path | The message names the limit and a workaround |
| M5 | Every dialog has a way out that changes nothing | A Cancel or Back that leaves the state as it was |
| M6 | Name the observed state: which device, which network, which address, what was tried | The message carries at least one observed value |
| M7 | A fallback never widens access on its own | The retry path asks before it adds access |
| M8 | A waiting screen gives a time bound and says what happens after it | "Still looking after 60 s…" plus the next step |
<!-- prettier-ignore-end -->

Prose rules for the words themselves (plain words, no blame, no labeled feelings): [[writing/instructions]] concepts B
and D. Secrets and isolation in prompts: [[trust-boundaries]].

## Examples

The out column is one speaker vendor's iOS setup app (2026-12-13; screenshots are in a home-lab network README). The in
column is the rewrite. Rows marked _(CLI)_ show the same rule in a second domain.

<!-- prettier-ignore-start -->
| Rule | Out (what the app or tool showed) | In (what it should have said) |
| --- | --- | --- |
| M8, M6 | "Searching for nearby products…" with no end | "Still looking after 60 s. Usual causes: Bluetooth off, speaker more than 3 m away, speaker light not flashing. [Try again] [What do these mean?]" |
| M3, M2 | "Enter the password for **[trusted network]**." [**Connect**] / small text: Change network | "Which Wi-Fi should this speaker use? Your phone is on [trusted network]." A list of networks with none preselected; "The password is stored only on the speaker." |
| M2, M7 | "Your mobile device is connected to **[trusted network]**. Do you want to use this network for your [speaker]?" [**Yes**] / small text: Use different network | Equal-weight buttons, the speaker's current network first: [Keep [isolated network]] [Choose another network] |
| M6, M4 | "Your system was not found on [trusted network]. … If you have made any changes to your router, update the network settings on your product." | "No speakers answered on [trusted network] (192.168.10.x). Your speakers were last seen on [isolated network] (192.168.20.x). If your router lets these networks talk, allow it; otherwise switch the phone to [isolated network]." |
| M1, M5, M4 | "You'll need to make sure your mobile device and [speaker] are on the same WiFi network to see your product in the app." [**Continue**] | "Setup needs your phone and the speaker on the same network for a few minutes. Afterwards they can be on different networks if your router allows it. [Switch phone's Wi-Fi] [Cancel]" |
| M1, M6 _(CLI)_ | `Error: connection failed` | `Can't reach db.internal:5432 (timed out after 10 s). Check the VPN is up: run 'vpn status'.` |
| M8 _(CLI)_ | A spinner with no text for a five-minute download | `Downloading model (1.2 GB, about 3 min on this connection)… 34%` |
| M5 _(CLI)_ | `Overwrite 214 files? [Y/n]` (Enter means yes) | `Overwrite 214 files? [y/N]` (Enter changes nothing), with `--dry-run` listing them first |
<!-- prettier-ignore-end -->
