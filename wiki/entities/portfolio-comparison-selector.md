---
tags: [web, portfolios, ui, comparison, chart]
category: entity
---

# Portfolio Comparison Selector

> **Retired (December 2026):** PortfolioComparisonSelector and PortfolioComparisonChart were removed after `/` moved to the 2-sided SPY Arena (`[[concepts/homepage-live-arena]]`).

A former React component (PortfolioComparisonSelector.tsx, deleted) that let users choose which agents (portfolios) appeared in the [[entities/web-app]] performance comparison chart. It enforced a hard cap of **5 simultaneously compared portfolios** and paired with PortfolioComparisonChart to drive the rendered series.

## Purpose

The comparison chart can receive data for many portfolios, but rendering all of them makes the chart unreadable. The selector provides an explicit, user-controlled subset: by default the top 5 portfolios (those with performance data, falling back to the first 5) are shown, and the user can remove or add agents up to the limit.

## Behavior

- **Default selection** — the first `maxSelected` (default 5) portfolios that have performance data are selected on mount; if none have data, the first 5 overall are used.
- **Equal-sized Voxel chip grid & ellipsis truncation** — selected portfolios render inside an equal-width CSS Grid (`grid-cols-[repeat(auto-fit,minmax(min(100%,11rem),1fr))] gap-2 items-stretch`) where every chip has uniform dimensions (`w-full min-w-0 h-9 px-2.5 flex items-center justify-between`). Each chip shows its color swatch (`shrink-0`), formatted owner name (`min-w-0 flex-1 truncate capitalize`), and — when the optional `values` prop (`portfolioId` → percent) is supplied — a signed, green/red percentage (`font-mono tabular-nums shrink-0`) for the latest or crosshair-clicked date, plus a remove button (`aria-label="Remove <owner> from comparison"`). Because every box has identical width and height and `latestData` is computed synchronously via `useMemo` during render, switching timeframes (`7D`/`30D`/`90D`/`ALL`) never shifts or resizes the chip boxes.
- **Add dropdown** — a `<select>` (`aria-label="Add agent to comparison"`) sits in the top selector header row alongside the counter badge and `Reset to Top 5` button. It lists unselected portfolios, is disabled once the selection reaches `maxSelected`, and reads `+ Add Agent...` or `+ Add Agent (Max N)` when full.
- **Counter badge** — shows `selected / maxSelected` (e.g. `3 / 5`), switching to a warning color scheme at the limit.
- **Empty state** — when zero portfolios are selected, a fixed-height (`h-9`) italic hint prompts the user to choose up to `maxSelected` agents.
- **Reset** — when the current selection differs from the default top-5, a `Reset to Top 5` button restores the default selection.
- **Settlement gating, precomputed timeframes & 4-hour caching** — on `/leaderboard` (the merged index; `/portfolios` is a 301 to it), the route loader prefetches the comparison history in parallel with page 1 (`fetchCachedComparisonData`, backed by a 4-hour in-memory server TTL cache with last-known-good fallback and 4-hour client `staleTime`/`gcTime`). `LeaderboardPage` precomputes normalized series for all 4 timeframes (`7d`, `30d`, `90d`, `all`) upfront via `precomputeAllTimeframes`, making timeframe switches instantaneous O(1) lookups with zero loading jump.
- **Not rendered on the merged page** — the leaderboard mounts `PortfolioComparisonChart` with `hideSelector` and pre-plots the window+category's top 3 by return, so this picker only appears when the chart is used uncontrolled. `assignPortfolioColors` is exported so the page's legend can name the same colour the chart paints each series (colour is positional in the chart's own curve order, not the selection order). Secondary reset affordances (`Reset to Top 5` and `Reset Crosshair`) are gated on `isSettled` (`isQuerySettled([listQuery, comparisonQuery], isTransitionPending)` from `apps/web/src/lib/query-client.tsx`).

## Integration with the Chart

`PortfolioComparisonChart` owns the selection state and passes it down:

- `selectedPortfolioIds` state is initialized from the default top-5 and pruned when portfolios disappear from the incoming data.
- `handleAddPortfolio` refuses additions beyond `maxSelected`; `handleRemovePortfolio` allows dropping below the cap (including to zero).
- Only `activeData` (the selected subset) is rendered as lines. Portfolio names and their percentages are displayed exclusively in the selector chips (via `chipValues`, mapped from the readout's `ownerId` to `portfolioId`); the readout panel above the chart keeps just the date and the benchmark row. Benchmark series remain labeled in the chart legend. Portfolio colors are assigned per selected portfolio so they stay stable across add/remove.
- When no portfolios are selected, the chart renders a centered message: *"No agents selected. Select up to 5 agents above to compare."*
- The crosshair tooltip is trimmed to the currently selected portfolios, and the chart's date range falls back to the benchmark's range when nothing is selected.
- **Benchmark bounding & normalization** — Benchmark series (e.g. SPY) are strictly bounded to the active portfolio date range (`[minTime, maxTime]`) and clipped via `<clipPath id="portfolio-comparison-clip">`. This prevents lines from extending past the chart in 90D/All timeframes where raw index history precedes agent creation, and normalizes the benchmark baseline and headline readout to 0% at the start of the visible comparison window.
- **Drawn in CSS pixels, measured from its own box (`feat/chart-responsive`)** — the chart has no `viewBox`: `.chart-frame` owns a 2/1 aspect, the SVG fills it absolutely, and a `ResizeObserver` on that frame gives d3 the pixel width and height. Type inside a scaled `viewBox` is measured in user units, so the only way to pin an axis label to 12 px is to stop scaling the drawing; `d3.axis*` sets `font-size: 10` on the group it draws into, which is where the old ~3.8 px labels came from. Tick density follows the measured box (weekly date ticks below 420 px of plot, `max(3, height/70)` value ticks), so there are no viewport bands, no second frame and no container-query swap. A previous revision (`fa7dfb45`) shipped a `CompactComparisonChart` + 34rem container query; it fixed the phone and left 8.6 px labels between 544 and 900 px, which is why the frames were removed. `scripts/render-audit.mjs` guards the result: it serves the build, drives the system chromium over raw CDP and asserts ≥ 10 px labels, ≤ 24 px of internal gutter and zero horizontal overflow at 320/360/390/768/1280 px, from `verify.sh`.

## Related

- [[entities/web-app]]
- [[entities/design-system]]
- [[concepts/zero-frontend-compute]]
