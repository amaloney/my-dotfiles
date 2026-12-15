---
name: writing/readme
description:
  README mechanics - getting screenshots from the user into the repo, the screenshot request that ends every README
  change, image link checks, and form-field tables
invocation: auto
keywords: ["readme", "README.md", "screenshot"]
---

# README

Handoff: `next: done`. Node of [[writing]]: its axioms (W1–W9) bind every rule here.

**Concept.** A README is often where the reader follows steps, and its pictures have to come from the user's own
screens. This skill gets those pictures into the repo and keeps the links working. What the steps say, how the reader
recovers, and which visual each step gets belong to [[writing/instructions]]. Prompts that could cross a trust boundary:
[[trust-boundaries]]. Prose: [[writing/prose]]. Mermaid style: [[artifacts]].

## Form-field tables

| #   | Rule                                                                                                                                    |
| --- | --------------------------------------------------------------------------------------------------------------------------------------- |
| F1  | A form with many fields gets a section → field → value table, in the order of the panel, plus a screenshot                              |
| F2  | When a field name appears in two sections, every row names its section, and the text says what goes wrong if the other one is filled in |

<!-- prettier-ignore-start -->
| Rule | In | Out |
| --- | --- | --- |
| F2 | "Destination → **Port**: 1400. Leave Source → Port empty: a port there quietly allows every port." | "Port: 1400" (a firewall policy was built with the port under Source, allowing all ports) |
| F2 | "`ports: \"8080:80\"`: host port first, container port second. Swapped, the app answers on the wrong port." | "Set the port to 8080 and 80" |
<!-- prettier-ignore-end -->

## Screenshots

| #   | Rule                                                                                                                                                  |
| --- | ----------------------------------------------------------------------------------------------------------------------------------------------------- |
| S1  | Prefer the user's own screenshots: third-party ones hide real differences (another version, another configuration)                                    |
| S2  | A third-party screenshot is a stopgap: credit it in the caption (`Source: [site (author, date)](url)`) and say how the user's screen differs          |
| S3  | Phone steps: ask for screenshots taken **on the phone**. Desktop or web steps: a desktop screenshot. Both go to `~/Pictures/Screenshots/`             |
| S4  | Read them from `~/Pictures/Screenshots/`, copy them into the repo's `assets/` with a descriptive kebab-case name, and embed each one next to its step |
| S5  | Images pasted into chat aren't on disk: ask the user to save them to `~/Pictures/Screenshots/`                                                        |
| S6  | Never link an image that doesn't exist (check below)                                                                                                  |
| S7  | Each image gets an italic caption: what it shows, the date taken, and which field holds which of our values                                           |

```sh
grep -o '\.\./assets/[^)]*' docs/page.md | sort -u | while read -r p; do [ -f "docs/$p" ] || echo "MISSING $p"; done
```

## Screenshot request (required)

End every README write or update with a numbered list of the screenshots the user still needs to take, most valuable
first:

```text
1. **Create Policy panel, empty** (desktop): Internal → Internal cell › Create Policy, whole right panel scrolled to
   Source/Destination/Port (→ `policy-create.png`).
```

Each item gives a bold short name, the device (**phone** or desktop), where to navigate, what must be visible, and the
target filename under `assets/`. Say which item matters most. Skip the list only when every step already has a visual
from the user. A terminal step's code block plus its expected output counts as one, so a README with only terminal steps
needs no list.

## Checks

- Every image link resolves (S6).
- Steps that moved: diagrams and cross-references ("step 6") updated too.
- No placeholder images or TODO captions left in the file.
- This list doesn't cover step wording, recovery, or the choice of visual. Those are checked by whoever writes the
  steps, following [[writing/instructions]].
