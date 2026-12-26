# Homepage Header 32-Portfolio Cohort

## Objective
Make `get_homepage_header_stats()` use the same 32 active non-archived traded portfolios as the cohort dot plot, adding `live-spy-trader` and `lin-renko-agent-deepseek-flash` that `get_llm_leaderboard_metrics(30)` drops.

## Metric
- `./scripts/test_leaderboard_rpc.sh` passes with updated `015_homepage_header_stats_test.sql`.
- Live RPC returns `cohort_size = 32` for 1D/7D/30D/All and 11 for 90D after apply.

## Invariants
- Archived owners stay excluded (including fixture `deepseek-v4-flash`).
- Portfolios with no trade or no `portfolio_performance` mark at/before the window anchor stay out (never the `10000.00` fallback).
- Window formulas unchanged: 7D/30D/90D = rounded book return minus SPY close-to-close; 1D = session open→close minus SPY open→close; All = first positive mark→latest equity minus SPY close-to-close.
- `get_llm_leaderboard_metrics`, dot plot, and UI untouched.

## Simplest Acceptable Version
New migration replaces `get_homepage_header_stats()`: cohort = non-archived portfolios with at least one trade (per-window anchors require a performance mark); trailing returns computed inline from `portfolio_performance` + `portfolios.total_equity` using the leaderboard RPC's rounding.

## Non-goals
- Adding the two books to `get_llm_leaderboard_metrics` or the public leaderboard.
- Switching All to the audit's daily-compounded `excess_return_pct` (header All stays endpoint-based).

## Acceptance Criteria
- WHEN the function runs, THE SYSTEM SHALL count the two non-leaderboard active books in 1D/7D/30D/All.
- WHEN an owner is archived, THE SYSTEM SHALL exclude it even when it has trades and marks.
- WHEN a portfolio has no trade or no mark at/before a window anchor, THE SYSTEM SHALL exclude it from that window.
- WHEN trust audit rows are deleted, THE SYSTEM SHALL keep the cohort unchanged.

## Permitted Paths
- `specs/header-32-cohort/SPEC.md`
- `db/migrations/20261226020000_homepage_header_stats_32_cohort.sql`
- `db/tests/015_homepage_header_stats_test.sql`
- `scripts/test_leaderboard_rpc.sh`
- `wiki/entities/leaderboard.md`
- `wiki/entities/database.md`
- `wiki/entities/web-app.md`
- `wiki/concepts/homepage-live-arena.md`

## Forbidden Red-Line Paths
- `apps/engine/autoresearch/evaluator.py`
- `.github/workflows/*`

## Verification Commands
- `cd .worktrees/header-32-cohort && ./scripts/test_leaderboard_rpc.sh`

## Prior Art
- `wiki/entities/leaderboard.md`, `wiki/entities/database.md`
- `specs/all-portfolios-arena-header/SPEC.md`, `specs/cohort-distribution-dotplot/SPEC.md`
