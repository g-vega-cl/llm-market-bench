# Homepage header: static metric-rows table

## Goal
Replace the `/` homepage header toggle bar with a static one-table header headed
`{cohort_size} portfolios vs SPY`: columns `1D / 7D / 30D / 90D / All`, rows
`Best / Avg / Median` excess vs SPY for all active ranked portfolios.

## Done when
- `get_homepage_header_stats()` returns five ordered rows (`window_days` 1, 7, 30, 90, 0)
  over all active portfolios in `get_llm_leaderboard_metrics(30)`.
- `HomepageHeaderBar` renders the table with one-decimal signed values, `—` for missing
  data, a neutral `0.0%`, and no toggle or `30 books` link.
- The table fits without horizontal overflow from 320px through 1280px.
- Contract tests, web tests, typecheck, build and wiki lint are green.

## Invariants
- 90D uses `get_llm_leaderboard_metrics(90)` minus SPY close-to-close at the same anchor.
- All (`0`) is per-book latest equity vs its first positive `portfolio_performance` mark,
  minus SPY close-to-close from the last close on/before that mark to the latest close.
- 7D/30D/90D exclude books with no `portfolio_performance` mark at/before the anchor.
- `spy_pct` stays in the RPC payload but is not rendered in the header table.
- `>= 640px`: the title is the table's first header cell; below that it sits above the
  table so all five numeric columns remain legible.

## Not doing
- No historical equity backfill, no new trust-audit filtering, no changes to the arena
  chart, receipts tape, audit table, or non-homepage routes.
