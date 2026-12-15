---
name: accessibility
description: Accessibility guidelines for TUI, CLI, and web interfaces
invocation: auto
keywords: ["accessibility", "a11y", "data table", "html table"]
---

# Accessibility Guidelines

Handoff: `next: done`.

## Color Contrast (WCAG AA)

| Content             | Min Ratio |
| ------------------- | --------- |
| Normal text (<18pt) | **4.5:1** |
| Large text (18pt+)  | **3:1**   |
| UI components       | **3:1**   |

**Don't rely on color alone** — add icons, text labels, or patterns: `● Running` not just yellow.

## Theme Variables

```css
.widget {
  background: $surface;
  color: $text;
} /* Auto-contrasting */
.status-running {
  background: $surface;
  color: $warning;
  text-style: bold;
}
```

`$text` (primary) | `$text-muted` (secondary) | `$text-disabled` (inactive)

## Focus & Keyboard

```python
class MyWidget(Static, can_focus=True):
    def on_focus(self) -> None: self.add_class("focused")
```

| Key           | Action             |
| ------------- | ------------------ |
| Tab/Shift+Tab | Navigate focusable |
| Enter/Space   | Activate           |
| Escape        | Close/cancel       |
| Arrows        | Navigate within    |
| q             | Quit (CLI)         |

**Mouse events need keyboard equivalents**: `on_click` → focus + Enter

## Screen Readers

- Text labels, not symbols alone: `"● Running"` not `"●"`
- Content order = visual reading order
- `display: none` hides from readers; off-screen doesn't

## Data tables

**Concept.** A table exists so a reader can find a row and compare cells side by side. It stays readable when every word
stays whole, the table scrolls inside its own region instead of squeezing columns, and its structure (header cells,
their direction, a name) reaches screen readers too. Evidence: `~/Development/personal/research/readable-data-tables`
(findings F1–F8, with snapshotted sources).

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| TB1 | Never break inside a word to fit a column. Long text wraps at spaces (CSS `overflow-wrap: break-word`, never `anywhere`, which lets a column shrink to one letter). Short codes (IDs, one-letter sources) never wrap. Paths break after `/` only | Narrow the window: no cell shows a word split across lines |
| TB2 | A table wider than its container scrolls sideways inside a wrapper with `role="region"`, an accessible name, `tabindex="0"`, and `overflow-x: auto`. The page or panel itself never scrolls sideways | The panel's `scrollWidth` equals its `clientWidth`; the wrapper takes keyboard focus and shows a focus ring |
| TB3 | Keep native table semantics: `<th>` for headers, `scope="col"` on the header row, `scope="row"` on the first column when it names the row. Never change `display` on `table`, `tr`, or `td` (it strips the semantics) unless ARIA table roles are added back | Accessibility tree shows a table with column and row headers |
| TB4 | Every table has a name, from a `<caption>`, the heading right before it, or the region's label. Names of regions on one page are unique | No two regions share an `aria-label` |
| TB5 | Numbers that readers compare are right-aligned in tabular figures (`font-variant-numeric: tabular-nums`) | Digits of the same place line up down the column |
| TB6 | Abbreviated headers and codes are expanded once: an `<abbr title>` plus a visible key below the table. A table taller than one screen keeps its header row visible. Text-spacing overrides (WCAG 1.4.12) must not clip cells: no fixed row heights | Every code in the table appears in the key; raising word spacing to 0.16em clips nothing |
<!-- prettier-ignore-end -->

<!-- prettier-ignore-start -->
| Rule | In | Out | Source |
| --- | --- | --- | --- |
| TB1 | Concept-map side panel: the ID column holds `EN1` on one line, the rule text wraps between words | The same panel with `overflow-wrap: anywhere`: "EN1" and "Source" stacked one letter per line (never) | E |
| TB1 | A terminal table truncates a long cell with an ellipsis and shows the full text on selection | A terminal table hard-wraps a package name mid-word at the column edge | L |
| TB2 | Four-column examples table in a 330 px panel scrolls inside its focusable region; the panel does not move | `display: block; overflow: auto` on the `<table>` itself: it scrolls, but screen readers lose the table (TB3) | E |
| TB3 | First cell of each row is `<th scope="row">` holding the rule ID | Every cell is `<td>`, the first row styled bold to look like headers | E |
| TB4 | Three tables under one heading are labeled "…, table 1 of 3", "…, table 2 of 3", "…, table 3 of 3" | Three regions all named after the shared heading | E |
| TB5 | A size column of `1.2`, `14.0`, `128.5` right-aligned so decimals line up | The same column left-aligned in proportional digits | E |
| TB6 | Source column shows `U` with a dotted underline, and "Source: U = user preference" below the table | A column of `U`/`L`/`E` with no key, readable only by people who know the convention | U |
<!-- prettier-ignore-end -->

## Checklist

- [ ] Text: 4.5:1 (3:1 large)
- [ ] UI: 3:1
- [ ] Status not color-only
- [ ] All interactive keyboard accessible
- [ ] Focus visible
- [ ] Tab order = visual
- [ ] Data tables pass TB1–TB6; check at the narrowest width the layout allows
- [ ] Complex images (graphs, maps, charts) must have a text description of all relevant information.
- [ ] Landmarks present on the page are used to organize the correct type of content. If landmarks are given names, they
      need to be uniquely named.
