# SPEC — responsive comparison chart + render audit

Status: implemented on `feat/chart-responsive`; two edits await approval (below).
Owner: web

## Problem

The leaderboard's comparison chart drew in a fixed 800x400 coordinate space and
was scaled down into whatever box the card gave it. At 360 px that meant a 0.345
scale: 12-unit axis labels rendered at ~3.8 px, a 150-unit right gutter held one
benchmark key the legend chips already printed, and 131 px of the 400 px element
was dead space above and below the drawing.

A previous change (`fa7dfb45`) papered over it with a second frame and a
container-query swap at 34rem, which fixed the phone and left 8.6 px labels
between 544 and 900 px. Two frames, two thresholds and two sets of constants is
manual coding for viewports: the defect moved to the width nobody tested instead
of disappearing.

The reason the bands were needed at all: text inside a `viewBox` is measured in
user units, so no CSS unit, token, `clamp()` or grid track can pin an axis label
to 12 px. That is the root cause, and it is why the fix is to stop drawing in a
scaled space.

## Decisions

1. **The chart draws in CSS pixels.** The `viewBox` and `preserveAspectRatio`
   are gone; the SVG is `width="100%" height="100%"` inside `.chart-frame`,
   which owns a `2 / 1` aspect and positions the drawing absolutely. d3 receives
   the measured box and computes scales, clip and paths in pixels.
2. **One measurement, on a drawing surface.** A `ResizeObserver` on the chart's
   own frame supplies width and height; nothing else in the app reads layout.
   design-spec §1.1 already exempts `<canvas>`/WebGL pixel buffers from its
   measurement ban — this is the same job in SVG, and the clause is amended
   rather than quietly violated.
3. **Tick density follows the box, not a breakpoint.** The x axis uses weekly
   ticks below 420 px of plot width and 3–6 ticks above; the y axis takes
   `max(3, height / 70)`. No `sm:`/`md:`, no container query, no frame variants.
4. **The compact frame and the geometry module are deleted**, along with the
   container-query block in `app.css`. `fa7dfb45`'s outcome survives; its
   mechanism does not.
5. **A render audit joins `verify.sh`.** `scripts/render-audit.mjs` serves the
   build, drives the system chromium over raw CDP (zero dependencies) and
   asserts measured invariants at 320/360/390/768/1280. Source-level gates
   cannot see a 4 px label: jsdom has no layout engine, so `tsc`, biome, 1801
   tests and Lighthouse all passed the broken chart.
6. **Thresholds are invariants, not baselines.** No golden screenshots: a
   snapshot taken from the broken page blesses the bug. The audit asserts
   `overflowX === 0`, smallest rendered SVG label ≥ 10 px, and the chart's own
   right gutter ≤ 24 px, with per-route exceptions allowed only through
   `scripts/render-audit.baseline.json` (each entry carrying a note).

## Verified facts

- Pre-fix at 360 px: card 312, svg 276, plot 204, right gutter 70 (card
  relative), y labels 11 px wide (~3.8 px type), 131 px letterbox top and bottom.
- Post-fix, measured by the audit against a local build:

  | width | frame | labels | min label | gutter | overflow |
  |---|---|---|---|---|---|
  | 320 | 236x118 | 8 | 12.0 px | 16 px | 0 |
  | 360 | 276x138 | 8 | 12.0 px | 16 px | 0 |
  | 390 | 306x153 | 8 | 12.0 px | 16 px | 0 |
  | 768 | 684x342 | 8 | 12.0 px | 16 px | 0 |
  | 1280 | 1196x598 | 14 | 12.0 px | 16 px | 0 |

- `d3.axisBottom`/`axisLeft` set `font-size: 10` on the axis group; that
  attribute (not the component's own text) is where the 3.8 px label came from,
  and it is now overridden to 12 on every axis, including the grid axis whose
  empty ticks previously fooled the measurement into reporting 10 px.
- `PortfolioComparisonChart` has exactly one consumer, `LeaderboardPage`;
  `/portfolios` 301s to `/leaderboard` (`routes/portfolios/index.tsx`).
- `pnpm-lock.yaml` contains no Playwright or Puppeteer; the host has
  `/usr/sbin/chromium-browser`.

## Acceptance criteria

- WHEN the leaderboard renders at any width from 320 to 1280 px THE SYSTEM SHALL
  draw the chart with no `viewBox` and no per-viewport frame variant.
- WHEN any SVG label is rendered THE SYSTEM SHALL render it at ≥ 10 px,
  measured from the live computed style times the viewBox scale.
- WHEN the page is rendered at 320–1280 px THE SYSTEM SHALL scroll horizontally
  by 0 px.
- WHEN the chart is plotted THE SYSTEM SHALL keep ≤ 24 px between its last point
  and its own right edge.
- WHEN the render audit runs THE SYSTEM SHALL exit non-zero on any violation
  outside `render-audit.baseline.json`.

## Tests

- `PortfolioComparisonChart.test.tsx` — no `viewBox`, `width="100%"`, no
  `preserveAspectRatio`, `chart-frame` wrapper, axis groups carry `font-size 12`,
  and the in-SVG benchmark key stays absent when a legend is passed.
- `src/test/setup.ts` — a `ResizeObserver` stub (jsdom has none) reporting
  800x400, so drawing code runs in tests instead of silently no-oping.
- The audit is the behaviour test: it is the only thing that fails if a future
  change re-introduces a scaled drawing.

## Non-goals

- Judging design intent, colour or typography quality — the audit measures
  geometry only.
- Widths beyond 320–1280 px, and the home page's SPY candlestick chart, which
  sizes itself from JS and is out of scope by decision.
- A CI workflow step: CI has no database, so a live render cannot run there.
  `verify.sh` is where this gate lives.

## Awaiting approval

1. `.agents/skills/verify/scripts/verify.sh` — the hook that runs the audit
   after the build. The edit was blocked by an unanswered approval prompt.
2. `.agents/rules/design-spec.md` §1.1 — extending the canvas/WebGL exemption to
   SVG chart drawing surfaces.

## Rollback

`git revert` of the branch restores the two-frame version and removes the audit;
no migrations, no data.
