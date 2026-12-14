---
name: readme
description:
  Writing or updating READMEs and step-by-step docs - visuals beside every step, screenshot requests to the user
invocation: auto
keywords: ["readme", "README.md", "how-to", "walkthrough", "setup steps", "screenshot"]
---

# README

Handoff: `next: done`.

People take in a picture faster than a paragraph. Any README step that touches a UI or a flow gets a visual next to the
prose, and every README write or update ends with a request to the user for the screenshots still missing.

Prose quality: [[writing]]. Mermaid style and image handling: [[artifacts]].

## Visual per step

| Step kind                    | Visual                                                                  |
| ---------------------------- | ----------------------------------------------------------------------- |
| Click path in a UI           | user's screenshot of that screen, caption maps its fields to our values |
| Form with many fields        | section → field → value table, in panel order, **plus** a screenshot    |
| Order of steps, branches     | mermaid `flowchart TD`                                                  |
| What talks to what (network) | mermaid `flowchart LR`, subgraphs per network/host                      |
| Terminal command             | the command in a code block, then the expected output                   |
| No screenshot exists yet     | a rough sketch: mermaid, ASCII, or a stick figure; rough beats none     |

When a form repeats a field name in two sections (a gateway firewall form's **Port** under both Source and Destination),
the table names the section on every row and the text says what goes wrong if the other one is filled. Reference case: a
speaker callbacks policy built with its ports under Source, which quietly allowed every port
(`home-lab/network/README.md`, 2026-12-13).

## Never hostile: errors and recovery

The reader follows these steps mid-task, often stuck. Follow [[writing]]'s
[guiding-humans](../writing/references/guiding-humans.md) rules G1–G14; in a README that means:

1. Every step that can fail gets a **What you see → Why → Fix** table directly under it, using the literal on-screen
   message. Cheapest fix first; destructive fixes (factory reset) last, with what they erase.
2. Reassure before the moment that looks wrong ("the light flashes green: that's normal, it's ready").
3. Vendor quirks are named as the vendor's ("the app hides this option until…"), never as the reader's mistake.
4. Say how long each wait takes and what "done" looks like.
5. When the reader reports a failure the doc didn't cover, add that symptom to the table before anything else.
6. Trust boundaries: any step where a vendor app may ask for a credential the device must not have (a trusted Wi-Fi, an
   admin account) gets a warning **before** that step, the exact tap to take instead, and a link to the system rule that
   blocks the device even if the wrong thing is typed. Rules T1–T6 in
   [guiding-humans](../writing/references/guiding-humans.md#trust-boundaries-vendor-flows-that-cross-them-are-hostile).

## Screenshots

1. Prefer the user's own screenshots: third-party ones hide real differences (other versions, other config).
2. A third-party screenshot is a stopgap only: credit it in the caption (`Source: [site (author, date)](url)`) and say
   how the user's screen differs.
3. Phone steps (iPhone settings, phone apps): ask the user to take the screenshots **on the iPhone** and upload them to
   `~/Pictures/Screenshots/`. Desktop/web UI steps: a desktop screenshot, same folder.
4. Screenshots the user takes land in `~/Pictures/Screenshots/`. Read them there, copy into the repo's `assets/` with a
   descriptive kebab-case name, embed next to the step.
5. Images pasted into chat are not on disk; ask the user to save them to `~/Pictures/Screenshots/`.
6. Never link an image that doesn't exist. Check after editing:

   ```sh
   grep -o '\.\./assets/[^)]*' docs/page.md | sort -u | while read -r p; do [ -f "docs/$p" ] || echo "MISSING $p"; done
   ```

7. Caption under each image, italic: what it shows, the date taken, and which field holds which of our values.

## Screenshot request (required)

End every README write or update with a numbered list of screenshots for the user to take, most valuable first:

```text
1. **Create Policy panel, empty**: Internal → Internal cell › Create Policy, whole right panel scrolled to
   Source/Destination/Port (→ `unifi-policy-create.png`).
```

Each item: bold short name, device (**iPhone** or desktop), where to navigate, what must be visible, target filename
under `assets/`. Say which item matters most. Skip the list only when every step already has a visual from the user.

## Checks

- Every image link resolves (command above).
- Steps that changed order: diagrams and cross-references ("step 6") updated too.
- No placeholder images or TODO captions left in the file.
- Every failable step has its error table; no "contact support" as the only fix.
- Every step where a vendor could ask for a trusted credential has its warning, alternative tap, and enforcing rule.
