# Guiding humans through a task

Instructions a person follows with their hands (set a clock, join a Wi-Fi network, add a speaker) fail differently from
prose they read. The reader is mid-task, often stuck, and may blame themselves when a step goes wrong. Don't guess how
they feel: a step is unfamiliar, not "scary"; describe what happens and why, and leave the feelings to them. The doc
must never add to that. Vendors are often hostile (vague errors, hidden settings, flows that dead-end); our docs absorb
that hostility instead of passing it on.

Evidence: the alarm-clock guide for a nonagenarian (`alarm-clock/`, chat provenance 2026-12-03), where reviewer personas
quit at every unexplained or unfamiliar line, and the smart-speaker setup in `home-lab/network/README.md` (2026-12-13),
where a factory-reset speaker silently refused to join and the vendor app gave no reason. The principles held for a
94-year-old and for an engineer; they apply to every reader.

## Kindness: don't assume the workflow

Kindness, for a person unfamiliar with software, means not assuming how they should do things. An assumed workflow
pushed onto a user (a speaker vendor's app demanding the private Wi-Fi password because it assumed one flat network;
screenshots in `home-lab/network/README.md`) can harm their wellbeing: it leaves them without a way forward, blocks
their goal, or quietly undoes the safety they set up. This is hard to do, and it matters most when writing code: every
default, single path and error message encodes an assumption. So whoever writes the doc or the software, the user and
their agents included:

1. **Ask what the person is trying to achieve, and fit to it.** Their setup (isolated networks, an old clock, no camera)
   is the requirement, not an obstacle.
2. **Say what can go wrong before it does.** Name the likely failures at the step they happen and how to get past them
   (G6, G7). Don't wait for the person to hit them.
3. **Log, and show what was logged.** Software records what it saw and decided (which device, which network, which
   address) and tells the person in plain words, so they and their helpers can see what happened (S6).
4. **Show, don't only tell.** A picture beats a paragraph, and a rough one beats none: a stick figure, a box-and-arrow
   sketch, an ASCII diagram or a mermaid chart is enough when no screenshot exists.
5. **Never force the path.** Offer the choices with their consequences; the person decides (S2, S5, S7).
6. **Don't assume feelings either.** A moment is unfamiliar, not "scary" or "frightening". Labeling it is the same
   mistake as assuming the workflow. Describe what happens, why, and what comes next.

## Rules

<!-- prettier-ignore-start -->
| # | Rule | Do | Not |
| --- | --- | --- | --- |
| G1 | Explain the unfamiliar moment first | "The light flashes green. That's normal: it's ready to be set up." | silence, then a flashing light |
| G2 | Never blame the reader | "The app can't see the speaker yet." | "You didn't enable Bluetooth." |
| G3 | Plain words for what happens | "needs setting again after a power cut" | "no backup battery", "fatal", "bricked" |
| G4 | Say why a step exists | "Turn the alarm OFF first. This keeps it quiet while you set it." | a bare step that looks backwards |
| G5 | Say how long, and what waiting looks like | "Wait about 2 minutes. The light turns solid white when it's done." | "wait", "soon", "a while" |
| G6 | Recovery line at the step it's needed | "Went past the time? Keep holding; it goes round and comes back." | a troubleshooting page 6 pages later |
| G7 | Every error: what you see → why → fix | see the error table pattern below | "if it fails, contact support" |
| G8 | Use the words on the screen exactly | **Add Product**, as the app spells it | paraphrased menu names |
| G9 | Describe by place and shape, not color | "the dot on the left, up high" | "the red dot" (color-blind readers) |
| G10 | One action per step, in order | numbered steps; a branch says where to go and where to come back | two actions joined by "and then" |
| G11 | "Nothing will break" when it's true | "Got muddled? No harm done. Start again at step 1." | leaving it unclear whether retry is safe |
| G12 | Cheapest fix first, destructive last | restart → move closer → wired → reset, and warn what a reset erases | "factory reset it" as step 1 |
| G13 | Name the vendor's quirk as the vendor's | "The speaker app hides this option until it can't find the speaker. That's odd, but it's how it works." | presenting a quirk as the reader's mistake |
| G14 | Keep helper notes out of the reader's doc | setup notes for a helper in a separate file | "photos in assets/" in the reader's PDF |
<!-- prettier-ignore-end -->

## Trust boundaries: vendor flows that cross them are hostile

A vendor app that asks for credentials to a network, account, or system the device must not reach is treated as a
**hostile attempt to breach that boundary**, whatever the vendor intended. The reader is never the line of defense
alone.

Reference case (2026-12-13, `home-lab/network/README.md`): smart speakers set up on the isolated `[network] IoT network,
and the vendor's app then asked "Enter the password for [network]." (the trusted Personal Wi-Fi). Typing it would have
put an IoT device on the trusted network and voided the isolation the whole setup exists for. Minutes later it tried
again in a second form: "Your mobile device is connected to [network]. Do you want to use this network for your
[speaker]?" with the unsafe choice as the big **Yes** button and the safe one as small text, **Use different network**.
Expect repeat attempts in new wording; the doc lists every form seen, each with its safe button.

| #   | Rule                                     | Do                                                                                                                |
| --- | ---------------------------------------- | ----------------------------------------------------------------------------------------------------------------- |
| T1  | Warn before the moment, not after        | At the step before the prompt: "The app may ask for the `[network]` password. Never type it."                     |
| T2  | Say exactly what to tap instead          | "Tap **Change network** and pick `[network]                                                                       |
| T3  | Call it what it is, without blaming      | "This is the app trying to move the speaker onto your private network. It's not something you did."               |
| T4  | Enforce in the system, not just the text | A network or account rule that makes the wrong tap harmless (block the device on that network, rotate the secret) |
| T5  | Assume leaked secrets stay leaked        | If the vendor ever held the credential, treat it as known to the vendor until rotated                             |
| T6  | Give a way to check                      | Where to look to confirm no device crossed (client list filtered by network)                                      |

Agents apply the same rule to themselves: never enter, forward, or suggest entering a trusted network's or account's
secret into a device or service that belongs on the other side of the boundary.

## How not to: a speaker app's setup screens

Five screens from one smart-speaker setup (2026-12-13, iOS app, screenshots in `home-lab/network/README.md`). Each is a
lesson in what not to write in a doc, a dialog, an error message, or a CLI.

<!-- prettier-ignore-start -->
| What the app showed| What's wrong | What it should have said |
| --- | --- | --- |
| "Searching for nearby products…" forever | No reason, no time limit, no next step. The reader can't tell waiting from failing | "Still looking after 60 s. Usual causes: Bluetooth off, speaker over 3 m away, speaker not flashing green. [Try again] [What do these mean?]" |
| "Enter the password for **[network]**." [**Connect**] / Change network | Asks for a credential to a network the user didn't choose, without saying why, where it's stored, or who gets it. The safe option is small text | "Which Wi-Fi should this speaker use? Your phone is on [network]." [List of networks, none preselected] — and the password stored only on the speaker, stated as such |
| "Your mobile device is connected to **[network]**. Do you want to use this network for your [speaker]?" [**Yes**] / Use different network | The boundary-crossing choice is the big default button. Assumes the phone's network is the right one | Equal-weight buttons, or the speaker's current network first: "Keep [network] |
| "Your system was not found on [network]. … If you have made any changes to your router, update the network settings on your product." | Guesses a cause and pushes a fix that changes the speaker, when the system is elsewhere on purpose. "Changes to your router" is vague | "No speakers answered on [network] (192.168.10.x). Your speakers were last seen on [network] |
| "You'll need to make sure your mobile device and [speaker] are on the same WiFi network to see your product in the app." [**Continue**] | A demand with no how, no why, a single button that doesn't say what it continues to, and no way out. Presents a design limit as the user's job | "Setup needs your phone and the speaker on the same network for a few minutes. Afterwards they can be on different networks if your router allows it. [Switch phone's Wi-Fi] [Cancel]" |
<!-- prettier-ignore-end -->

## Software messages

Software never works against a user who is protecting themselves and their family. A person who isolates devices so they
reach only what they need is using the product well, not misusing it. Software that only works if the user gives up that
isolation (and keeps pushing them to) is user-hostile, however polished it looks: it stops the owner using hardware they
paid for in a safe way. Code we write supports least-access setups, or says plainly what it can't do and how to work
around it without widening access.

When writing software (dialogs, error messages, CLI output, logs a person reads), the same rules hold, plus:

| #   | Rule                                                                                     | The app broke it with                       |
| --- | ---------------------------------------------------------------------------------------- | ------------------------------------------- |
| S1  | Say what happened, why, and what to do; each option a specific action ("Switch Wi-Fi")   | "Continue"                                  |
| S2  | The safe choice is the primary button; crossing a boundary takes an explicit second step | **Yes** to put the speaker on [network]     |
| S3  | Never ask for a credential without saying who gets it and where it's kept                | "Enter the password for [network]."         |
| S4  | Support the user's setup or state the limit honestly; don't assume one flat network      | "Make sure … are on the same WiFi network"  |
| S5  | Every dialog has a way out that changes nothing                                          | the "same WiFi" sheet: Continue only        |
| S6  | Name the observed state: which device, which network, which address                      | "Your system was not found"                 |
| S7  | A fallback never widens access on its own                                                | offering the phone's network as the default |
| S8  | Waiting screens give a time bound and what happens after                                 | endless "Searching…"                        |

## Error table pattern

Every step that can fail gets a table (or a short list) right under it:

```markdown
| What you see                  | Why                                         | Fix                                                    |
| ----------------------------- | ------------------------------------------- | ------------------------------------------------------ |
| App keeps saying "Searching…" | The phone and speaker can't hear each other | Stand within 3 m of the speaker; check Bluetooth is on |
```

- **What you see**: the literal message or symptom, quoted as the screen shows it.
- **Why**: one plain sentence, no blame.
- **Fix**: the cheapest thing first; if it doesn't work, the next row or "go to <section>".

## Test with personas who quit

Before handing a guide over, run reviewer personas (subagents) who match the reader and are told to **quit the moment
they're confused or unsure what to do next, and say where and why**. Any quit is a failure of the guide, not the reader:
fix, rebuild, and run a fresh round until at least two personas finish the whole guide without quitting.
