# SPEC — comparison chart, narrow frames

Status: implemented (`feat/chart-compact`)
Owner: web

## Problem

On a 360 px phone the leaderboard's comparison chart wasted most of its card:

- `viewBox="0 0 800 400"` with `preserveAspectRatio="xMidYMid meet"` inside a
  276 px-wide box drew 276 × 138 of content and letterboxed it into a 400 px-tall
  element — 131 px of dead space above and below.
- `margin = { left: 60, right: 150 }` reserved 26 % of the viewBox width as
  gutter; the whole 150-unit right gutter held one dashed line and the
  benchmark label that the legend chips already print.
- Everything inside was scaled by 0.345, so the 13/11-unit axis labels rendered
  at roughly 4 px: measured `-10.0%` as 11 px wide.

Measured before: card 312 px, plot band 204 px, right whitespace 70 px (23 % of
the card), axis labels ~4 px.

## Decisions

1. **No fixed pixel height.** The wide frame drops `width="100%" height="400"`
   and lets the viewBox own the aspect (`w-full h-auto block`), which removes
   the vertical letterbox.
2. **The in-SVG benchmark key collapses when the caller passes `legend`.** The
   right gutter is 150 units for the built-in key and 16 units when chips
   outside the plot carry the same information.
3. **A second frame for narrow cards, not a measurement.** `PortfolioComparisonChart`
   renders both frames inside `.chart-swap`; `app.css` declares
   `container-type: inline-size` and swaps them at `34rem` of *card* width. No
   `matchMedia`, no `ResizeObserver`, no viewport breakpoint — the design spec
   bans all three for sizing, and a container query is the sanctioned tool
   (`app.css` already uses one for the quiz card).
4. **One geometry module.** `lib/chart-geometry.ts` computes scales, paths,
   ticks and the benchmark rebase for the compact frame with the same rules the
   d3 frame uses (10 % domain padding, `nice()`, rebase to the first in-range
   point, drop out-of-window points), so the two frames cannot disagree about
   where a line goes.
5. **Compact axis labels are whole percent** (`+5%`, `0%`, `-10%`) at 14/13
   units in a 300-unit viewBox, which lands on the 12 px tier at 360 px instead
   of 4 px. The wide frame keeps its one-decimal labels: at 1280 px they render
   at 15-16 px.

## Acceptance criteria

- At 360 px: the compact frame is the one displayed; axis labels render at
  ≥ 12 px; no label is clipped by the SVG edge; the right gap between the last
  plot point and the card edge is ≤ 30 px; `scrollWidth === clientWidth`.
- At 1280 px: the d3 frame is displayed with the same series, colours and
  benchmark as before, and the right gutter shrank from 150 to 16 units when an
  external legend is present.
- The wide frame's `height` is no longer a fixed 400 px.
- `container-type: inline-size` and the swap rule exist in `app.css` and a test
  reads the stylesheet to prove it (a utility class alone would be inert here,
  as it was for `.voxel-card.is-plotted`).

## Out of scope

- The chart's hover/scrub readout: the compact frame is display-only (there is
  no pointer on a phone), and the "Click on chart…" hint lives in the wide
  frame only.
- Tablet widths (600-900 px) still use the d3 frame and still render its axis
  labels near 9 px. That predates this change; fixing it needs a third frame or
  a measurement, both bigger decisions than this spec.
