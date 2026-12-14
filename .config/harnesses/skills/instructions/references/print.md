# Printed instructions

For instructions printed or handed over as a PDF. The rules in [../SKILL.md](../SKILL.md) still apply. This file covers
the ways paper fails.

## Concept

A printed page can't be scrolled, searched, or updated. Pages get shuffled, prints fade, copies come out in grayscale,
and the reader may hold the page at arm's length with poor eyesight. The layout has to keep every rule working on paper.

| #   | Rule                                                                                                 | Check                                        |
| --- | ---------------------------------------------------------------------------------------------------- | -------------------------------------------- |
| P1  | **Page numbers in the footer**, because cross-references cite a section name plus a page (I3)        | Each "see …" cites a page that exists        |
| P2  | **One section per page**, boxed, never split across pages                                            | No section continues onto the next page      |
| P3  | **Large type** (body at least 15 pt, headings at least 19 pt for low vision) and **heavy lines**     | Measure in the rendered PDF                  |
| P4  | **Captions that repeat the step's text are hidden.** The reader doesn't need the same words twice    | No caption duplicates text on the same page  |
| P5  | **Blanks to fill in** (alarm time, a contact) go on the first page, as lines long enough to write on | The helper checklist lists every blank       |
| P6  | **Self-contained**: no links, repo paths, or "see the README" (I24)                                  | No URL, `.md` path, or `assets/` in the text |
| P7  | **Render and look** at every page before handing it over                                             | Each page was viewed as an image             |

| Rule | In                                                   | Out                                                       |
| ---- | ---------------------------------------------------- | --------------------------------------------------------- |
| P1   | "See TO SET THE TIME, page 9", with "Page 9" printed | "See the next page" on unnumbered sheets                  |
| P2   | Part 2 of 4 starts on a fresh page                   | Step 4 at the bottom of one page, its picture on the next |
| P6   | The phone number is written into a blank on page 1   | "Photos are in the assets/ folder"                        |

## Build

Markdown → HTML (pandoc) → PDF (headless Chromium), styled by a print stylesheet. Each section is one `>` blockquote, so
it becomes one boxed page.

Worked example: `alarm-clock/build.sh` and `alarm-clock/print.css`. In the stylesheet:

- `blockquote { break-inside: avoid; break-after: page; border: 3px solid #000; font-size: 15pt }` gives P2 and P3.
- `@page { @bottom-center { content: "Page " counter(page) } }` gives P1.
- `figcaption { display: none }` gives P4.
- Size classes on images (`{.large}`, `{.pair}`) let an important picture print bigger.
