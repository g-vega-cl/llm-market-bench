> **Status: SUPERSEDED** — historical contract; see newer specs and `wiki/` for current behavior.

# Leaderboard Cards (`/leaderboard`)

## Objective

The standings table on `/leaderboard` is unreadable on a phone — at 360 px the
table body is 894 px wide inside a 256 px scroll box, so Return, Win Rate and
Realized P&L all sit past the screen edge — and the comparison chart opens with
no series at all because the page drives it with an empty selection. This change
replaces the table with reflowing voxel cards, pre-plots the window's top three
by return so the page is useful on first paint, and moves the plotted series'
numbers into a legend strip under the chart.

Design source: the developer's mobile mock (`leaderboard_mobile.html`) —
placement and information order are taken from it; surface (palette, radii, type
ramp, icon font) is rewritten in the Voxel design system.

## Prior Art

- [[specs/unified-leaderboard/SPEC.md]] — the merge that created this page;
  its decision 7 (checkbox-only plotting, "Plot Top 5") is superseded here.
- [[wiki/entities/leaderboard]] — page contract, metric definitions.
- [[wiki/concepts/comparison-timeframe-precompute]] — the 4-hour payload and
  the client-side timeframe slices this page renders.

## Verified Facts (measured 2026-12-10, primary database + deployed page)

- 30D population: 41 rows = llm 5 / system 25 / user_bot 11; **30 carry a
  `portfolio_id`, 11 (user bots) carry none**, so 11 rows can never be plotted.
- All 30 portfolio-backed rows have `portfolio_performance` points inside the
  30D window, so a top-3 pre-plot always resolves to three real series.
- Top 3 by return: 30D `5.84 / 3.65 / 3.56`; 7D `7.05 / 6.34 / 6.15`;
  90D and ALL `4.33 / 3.65 / 3.14` (the current #2 has 23 days of history, so
  its 90D and ALL returns coincide).
- SPY 30D, chart-normalized from 2026-11-10 to 2026-12-10: **−6.18 %**.
- `/leaderboard` at 360×900: `document.scrollWidth` 360, `scrollHeight` 3 005;
  `table` rect 894 px wide, wrapper `clientWidth` 256 / `scrollWidth` 894
  (638 px hidden); `Realized P&L` header starts at x = 802.
- Same page: the chart SVG is 276×400 inside a 312 px card (no overflow); the
  only series drawn is the benchmark, because `LeaderboardPage` passes
  `selectedIds={[]}` to the controlled chart while the chart's own uncontrolled
  default is the top 5 by curve return.
- `computeTimeframeSlice` sorts each slice by **curve** return (normalized at
  each series' own first point), so its order can differ from the RPC's row
  return: #2 Deepseek curve +4.04 % vs row +3.65 %, #5 curve +0.96 % vs row
  +3.14 %, #8 curve +0.60 % vs row +2.19 %.
- `PortfolioComparisonChart` colours series by index in its own `activeData`
  (curve order), not by selection order (`PortfolioComparisonChart.tsx:222-229`).

## Decisions (grill rounds, 2026-12-10)

1. Standings become reflowing cards at **every** width (no breakpoints), inside
   the existing scene hero block, chart block and standings block — still the
   three-block page budget. The table is deleted.
2. The chart opens pre-plotted with the **top 3 by return for the selected
   window + category**, plus the benchmark. `sort` does not move the chart;
   only window and category do.
3. Switching window or category re-plots that window/category's own top 3 and
   clears manual picks. All four windows (7D/30D/90D/ALL) stay, each with its
   own ranking.
4. Card statistics are **Return · vs SPY · Realized P&L**. Win rate leaves the
   index (design-spec §6 caps three data points per row).
5. A legend chip prints the **standings** return (the row's `return_pct`), and
   one caveat line under the chart states that curves normalize at each bot's
   first data point. This is why a chip's number can differ from where its
   curve ends.
6. Sorting moves from table headers to three trough buttons — Return / Win /
   P&L — each toggling asc/desc. `win_rate` is still sortable even though it is
   no longer printed on the card.
7. Cap stays 5 plotted series (`MAX_PLOTTED_SERIES`); the default is 3 and the
   toolbar buttons are "Top 3" (restore default set) and "Clear".
8. The card's plot affordance is its own button, not the whole card — the name
   has to stay a navigation link.
9. `vs SPY` is measured over the full window slice against the selected
   benchmark (all 16 `BENCHMARK_OPTIONS` still selectable) and the label names
   the ticker. It does not change when unrelated series are toggled.
10. Chip swatches read the chart's own colour map (exported pure helper) so a
    chip can never show another series' colour.

## Acceptance Criteria

- WHEN `/leaderboard` renders at 360 px, THE SYSTEM SHALL show each row's
  return, vs-benchmark delta and realized P&L without horizontal scrolling and
  `document.documentElement.scrollWidth` SHALL equal `clientWidth`.
- WHEN the page first paints with no user interaction, THE SYSTEM SHALL plot
  the window+category's top three portfolio-backed rows plus the benchmark, or
  every plottable row when fewer than three exist.
- WHEN the window or category changes, THE SYSTEM SHALL re-plot that
  window+category's top three and discard manual picks.
- WHEN the sort changes, THE SYSTEM SHALL NOT change the plotted set.
- WHEN a row has no `portfolio_id`, THE SYSTEM SHALL render it without a plot
  control and never offer to plot it.
- WHEN five series are plotted, THE SYSTEM SHALL refuse a sixth and say so
  in-flow.
- WHEN a legend chip is clicked, THE SYSTEM SHALL toggle that series and the
  chip SHALL keep the colour of the series it names.
- WHEN the feature is scanned, THE SYSTEM SHALL contain zero `rounded-*` other
  than `rounded-none`, zero viewport breakpoints, zero raw `<button>` elements,
  and at most the two typography combos already used on the page.

## Red Tests (must fail today)

- `LeaderboardPage.test.tsx` — first paint passes three portfolio ids to the
  chart (today it passes an empty selection).
- `LeaderboardPage.test.tsx` — switching the window re-plots the new top three
  and clears a manual pick.
- `LeaderboardPage.test.tsx` — changing the sort leaves the plotted set alone.
- `LeaderboardPage.test.tsx` — a card shows Return, vs SPY and Realized P&L,
  and does not print Win Rate.
- `LeaderboardCards.test.tsx` — a row without `portfolio_id` has no plot
  control; idle rows stay unranked and labelled.
- `LeaderboardCards.test.tsx` — the sixth plot request is refused at the cap.

## Non-Goals

- No RPC, view, migration or engine change; no new dependency.
- No change to `/portfolios/$id`, `/recipes/$id`, or the benchmark list.
- No breakpoint, no second layout for desktop, no card grid of columns.
- Does not touch the mock's fixed ±6 % axis: the live axis stays data-driven.

## Permitted Paths

- `apps/web/src/routes/leaderboard/index.tsx`
- `apps/web/src/features/leaderboard/**` (page, cards, legend, constants, tests;
  `LeaderboardTable.tsx` deleted)
- `apps/web/src/features/portfolios/components/PortfolioComparisonChart.tsx`
  (export the colour helper only)
- `apps/web/src/test/design-standardization.test.tsx` (swap the table case for
  the cards case)
- `wiki/entities/leaderboard.md`, `wiki/entities/portfolio-comparison-selector.md`,
  `wiki/concepts/comparison-timeframe-precompute.md`, `wiki/entities/design-system.md`
  (only if the rendered surface description changes)
- `specs/leaderboard-cards/**`

## Forbidden Red-Line Paths

- `db/**`, `apps/engine/**`, `packages/ui-design-system/**`, `.github/**`,
  `apps/web/src/features/portfolios/api/**`, `package.json` files.

## Verification Commands

- `cd apps/web && NODE_OPTIONS=--no-warnings npx vitest run src/features/leaderboard src/test/design-standardization.test.tsx src/test/hydration.test.tsx`
- `cd apps/web && pnpm typecheck`
- `pnpm biome check --write .` (repo root)
- `pnpm build:web`, then `TERM=xterm PORT=3111 pnpm start` and read 360/1280
- `./apps/engine/.venv/bin/python3 apps/engine/wiki_lint.py`

## Rollback

Revert the branch; `LeaderboardTable.tsx` returns with the page's table render
path. No data changes, so nothing to un-write.

## Changelog (v1 → v2, from the grill rounds)

- Superseded unified-leaderboard decision 7: plotting is no longer
  checkbox-only, and "Plot Top 5" becomes "Top 3" restoring the derived set.
- Added decision 9 because the card's `vs SPY` had no previously stated anchor;
  it is the window slice, not the plotted series' date range.
- Added decision 10 after finding the chart colours by curve order, which would
  have let a chip carry another series' swatch.

## Changelog (v4 → v5, revision review)

A second cold review of the fixes found three more defects; all were re-checked
against the code and the built bundle before fixing.

- **Fixed — re-clicking the active window/category wiped a fresh pick.** The
  pills look like toggles, so `30D` while 30D is active reset the chart to the
  derived set. Both handlers now ignore a click for the value already selected.
- **Fixed — `Top 3` could pin an empty set.** Pressed while the derived set was
  still loading, it wrote `ids: []`, which is byte-identical to `Clear` and then
  suppressed the top three that landed a second later. It now falls back to the
  derived state when there is nothing to plot.
- **Fixed — the plotted-card highlight still did not paint.** `.voxel-card` sets
  its background inside the same `@layer utilities` and is emitted after the
  generated utility, so swapping to `bg-voxel-elevated` was inert. Measured on
  the built bundle: plotted `rgb(38, 54, 46)` vs unplotted `rgb(29, 40, 34)`
  only after adding `.voxel-card.is-plotted` in `app.css`; a test now reads
  `app.css` and asserts the modifier exists.
- **Fixed — the empty-state copy invited the suppressing path** in a cohort with
  nothing plottable. The legend now distinguishes "nothing to plot here" from
  "you cleared the chart", and the chart's d3 fallback says "cards" instead of
  "rows in the standings table".
- **Coverage added**: `api/fetch-top-plots.test.ts` (4) pins `return_pct`,
  `desc`, `page 1` and a full page — the pageSize fix previously had no test
  because the page mock never calls `queryFn`. Leaderboard suite: 52 tests.
- **Accepted, not fixed**: a cohort with fewer than three portfolio-backed rows
  (LLMs when idle rows sit on top; User Bots always) plots what exists and says
  so; the per-window defaults cache is never pruned (16 keys, bounded); the cap
  still counts a plotted id that has no series in the 4-hour payload.

## Changelog (v3 → v4, cold-review findings)

Three cold reviewers (facts / design-adversarial / tests) read the change; each
finding below was re-checked against the code before it was fixed.

- **Fixed — a top-3 could become a top-2.** The top-plots read asked for 3 rows
  and `pickDefaultPlots` then dropped rows with no `portfolio_id`, so a window
  whose top three included a user bot plotted two curves. It now reads a full
  page (`LEADERBOARD_PAGE_SIZE`) and lets `pickDefaultPlots` cut to three.
- **Fixed — `Clear` resurrected after a window round trip.** The manual
  selection was only *masked* by the selection key, never cleared, so
  30D → Clear → 7D → 30D came back empty. Window and category changes now null
  the manual selection outright.
- **Fixed — a window switch blanked the chart until the read landed.** The
  derived set is now cached per window+category in a ref, so returning to a
  window re-plots its top three on the first paint.
- **Fixed — the legend was a fourth page block.** It renders inside the chart
  card through a new optional `legend` slot on `PortfolioComparisonChart`; the
  page measures 3 blocks at 360 px and 1280 px.
- **Fixed — the plotted-card highlight never painted.** `.voxel-card`'s own
  background beat the conditional `bg-voxel-elevated` utility; the two
  backgrounds are now exclusive (and asserted).
- **Fixed — 5/5 plotted still said "tap Plot to add a curve".** The footer now
  says "remove a curve to plot another".
- **Fixed — a long chip label clipped at 360 px.** The chip name is capped and
  truncated instead of `whitespace-nowrap`.
- **Added tests**: `LeaderboardPlotLegend.test.tsx` (7), `constants.test.ts` (4,
  including an unplottable row inside the first three), and page cases for
  category re-plot, sort-with-active-pick, the window round trip, pagination,
  and a benchmark switch. Cards gain cap-copy, asc-arrow and highlight cases.
  Leaderboard suite: 46 tests.
- **Quarantined as pre-existing drift, not fixed here**: `wiki/entities/llm-leaderboard.md`
  still describes a 60d window, `LeaderboardPodium` and `ModelComparison` — none
  exist in `apps/web/src` today and this branch removed none of them.

## Changelog (v2 → v3, implementation)

- The card list is an auto-fit grid (`minmax(min(100%,20rem),1fr)`), not one
  column: at 1280 px it renders three cards per row (400 px each, four rows of
  tops), and at 360 px it is still one column. Ordered DOM, so rank order is
  preserved.
- Legend names come from `getLeaderboardDisplayInfo(row).name`, not
  `row.display_name`: the RPC returns `display_name = NULL` for every system
  row, so the raw fallback printed slugs.
- The card's plot button is `aria-pressed` with a "Plot"/"Plotted" label and is
  disabled (not silently ignored) at the cap; `LeaderboardCards` was split into
  `CompetitorName` / `StandingStats` / `PlotControl` to clear biome's
  `noExcessiveCognitiveComplexity` (26 → under 15).
- `role="group"` on the sort trough was dropped: biome requires `<fieldset>`
  for that role, and the buttons each carry their own `aria-label`.
