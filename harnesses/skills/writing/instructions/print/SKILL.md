---
name: writing/instructions/print
description:
  Printed or PDF instructions - page numbers, one section per page, large type, blanks to fill, self-contained, render
  and look (PR1-PR7)
keywords: print, pdf, page, paper, handout, large type
---

# Printed instructions

Handoff: `next: done`.

Node under [[writing/instructions]] in [[writing]], for instructions printed or handed over as a PDF. The parent's rules
and the concept's axioms (W1–W9) still apply. This node covers the ways paper fails.

## Concept

A printed page can't be scrolled, searched, or updated. Pages get shuffled, prints fade, copies come out in grayscale,
and the reader may hold the page at arm's length with poor eyesight. The layout has to keep every rule working on paper.

| #   | Rule                                                                                                 | Check                                        |
| --- | ---------------------------------------------------------------------------------------------------- | -------------------------------------------- |
| PR1 | **Page numbers in the footer**, because cross-references cite a section name plus a page (I3)        | Each "see …" cites a page that exists        |
| PR2 | **One section per page**, boxed, never split across pages                                            | No section continues onto the next page      |
| PR3 | **Large type** (body at least 15 pt, headings at least 19 pt for low vision) and **heavy lines**     | Measure in the rendered PDF                  |
| PR4 | **Captions that repeat the step's text are hidden.** The reader doesn't need the same words twice    | No caption duplicates text on the same page  |
| PR5 | **Blanks to fill in** (alarm time, a contact) go on the first page, as lines long enough to write on | The helper checklist lists every blank       |
| PR6 | **Self-contained**: no links, repo paths, or "see the README" (I24)                                  | No URL, `.md` path, or `assets/` in the text |
| PR7 | **Render and look** at every page before handing it over                                             | Each page was viewed as an image             |

Examples. Source: L = a limit of paper or of the reader.

| Rule | Source | In                                                   | Out                                                            |
| ---- | ------ | ---------------------------------------------------- | -------------------------------------------------------------- |
| PR1  | L      | "See TO SET THE TIME, page 9", with "Page 9" printed | Never "see the next page" on unnumbered sheets                 |
| PR2  | L      | Part 2 of 4 starts on a fresh page                   | Step 4 at the bottom of one page, its picture on the next      |
| PR6  | L      | The phone number is written into a blank on page 1   | Never "photos are in the assets/ folder": paper has no folders |

## Build

Markdown → HTML (pandoc) → PDF (headless Chromium), styled by a print stylesheet. Each section is one `>` blockquote, so
it becomes one boxed page.

Worked example, at the root of the dotfiles repo: `alarm-clock/build.sh` and `alarm-clock/print.css`. In the stylesheet:

- `blockquote { break-inside: avoid; break-after: page; border: 3px solid #000; font-size: 15pt }` gives PR2 and PR3.
- `@page { @bottom-center { content: "Page " counter(page) } }` gives PR1.
- `figcaption { display: none }` gives PR4.
- Size classes on images (`{.large}`, `{.pair}`) let an important picture print bigger.
