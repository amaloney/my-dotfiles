---
name: writing/instructions/visuals
description:
  Visuals beside every step - marks that survive color blindness and degraded copies, states drawn as the text names
  them (V1-V5)
keywords: screenshot, diagram, drawing, marks, arrow, svg, color blind
---

# Visuals beside every step

Handoff: `next: done`.

Node under [[writing/instructions]] (its section E) in [[writing]], whose axioms (W1–W9) bind every rule here. People
take in a picture faster than a paragraph, and a rough picture beats none.

## Concept

Each picture shows the reader the same thing the step's text tells them, in a way that survives their eyesight, their
color vision, and the copy they hold (a faded print, a grayscale copy, a phone screen). A picture that disagrees with
its text, or that only works in color, is worse than no picture: the reader trusts it.

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| V1 | **Every step has a visual** of the kind the table below gives | Count steps and count visuals |
| V2 | **Marks work without color and on a degraded copy**, and **never cover the thing they point to** | View the image in grayscale; every label is readable |
| V3 | **Explain the marks once**, before their first use ("a dashed box shows what to press; an arrow shows which way to slide") | One legend line, on the first page with marks |
| V4 | **Show each state the way the text names it** (I1), with no symbol that could be read as the other state | "Off" isn't drawn as an empty circle; it's drawn as nothing, with an arrow pointing to the spot |
| V5 | **Match the reader's exact model or version**; say how a stand-in differs | The source and how it differs, in the caption or the helper doc |
<!-- prettier-ignore-end -->

House mark style: magenta `#B000B0` (never red or green, which blend for red/green color-blind readers and blend with
red lights on a device), a thick dashed rounded square around the target, and thick arrows. An element that is on is
drawn filled with a thick black outline.

<!-- prettier-ignore-start -->
| Rule | In | Out |
| --- | --- | --- |
| V2 | ![In](../assets/marks-in.svg) Dashed magenta square around the button, label readable | ![Out](../assets/marks-out.svg) Thin red ring, label covered |
| V2 | A UI screenshot with a thick dashed box around **Save**, the button text visible | A translucent red highlight painted over **Save** |
| V4 | ![In](../assets/state-presence-in.svg) Off: nothing drawn, with an arrow pointing at the empty spot | ![Out](../assets/state-degree-out.svg) Off drawn as a hollow circle (read as a dot) |
| V5 | Line drawings traced from photos of the reader's exact model | The manual's picture of a newer model whose buttons differ |
<!-- prettier-ignore-end -->

## Which visual for which step

| Step kind                        | Visual                                                                                |
| -------------------------------- | ------------------------------------------------------------------------------------- |
| Press, slide, or turn a control  | a line drawing of the device with the control marked (V2), and an arrow for direction |
| Click path in a UI               | a screenshot of that screen; the caption maps its fields to our values                |
| Form with many fields            | a section → field → value table, in panel order, **plus** a screenshot                |
| Order of steps, branches         | mermaid `flowchart TD`                                                                |
| What talks to what (network)     | mermaid `flowchart LR`, a subgraph per network or host                                |
| Terminal command                 | the command in a code block, then the expected output                                 |
| An indicator with several states | one picture per state, side by side (I4)                                              |
| No picture exists yet            | a rough sketch: mermaid, ASCII, or a stick figure. A rough one beats none             |

Getting screenshots from the user into a repo, and asking for the ones still missing: [[writing/readme]]. Mermaid style:
[[artifacts]]. Contrast ratios: [[accessibility]].

## Drawings generated from code

When no screenshot fits, generate SVG line drawings from a script, so marks stay consistent and the drawings can be
rebuilt. Worked example, at the root of the dotfiles repo: `alarm-clock/make_drawings.py`. It has one function for each
view of the device and parameters for the mark and arrow, and it writes `drawings/*.svg`.
