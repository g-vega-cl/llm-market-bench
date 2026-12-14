---
tags: [leaderboard, performance, analytics, trust]
category: entity
---

# Leaderboard (Audited Strategies Front Door)

The leaderboard at `/` ranks active LLM portfolios and systematic portfolios (`sys-*`) across `7D`, `30D`, `90D`, and `ALL` windows, defaulting to statistical trustworthiness (`p_sort_by = 'trust'`) rather than raw lucky returns (`specs/strip-bot-builder/SPEC.md`, `specs/trust-first-leaderboard/SPEC.md`). `/leaderboard` and `/portfolios` both 301-redirect to `/`.

## Competitor Population

- **Active LLMs (`llm`)**: Strictly the 5 models in `active_llm_owners` (`gpt-6-luna`, `claude-haiku-5-5`, `gemini-3.5-flash-lite`, `deepseek-flash`, `MiniMax-M3.1-Flash`). (`live-spy-trader` is a separate dedicated console at `/live-trader` and is not in `active_llm_owners`.)
- **System Portfolios (`system`)**: Active `sys-*` / `sys_*` portfolios in `portfolios`, excluding `ARCHIVED_PORTFOLIO_OWNER_IDS`. (`lin-renko-agent-deepseek-flash` has its own `/renko` route and is not included in the `sys-*` SQL filter.)
- **User Bots excluded**: Migration `20261211224500_leaderboard_exclude_user_bots.sql` excludes `user_bot` rows from `get_llm_leaderboard_metrics` and `get_leaderboard_page` (`all_count = llm_count + system_count`). The legacy `user_bot_leaderboard_stats` table remains non-destructively in Postgres, and the `recipes` stats materializer was removed.

## Trust Ranking & Composite Scoring

### Default Sort: Trust (`p_sort_by = 'trust'`)
Added in `db/migrations/20261212003000_leaderboard_sort_trust.sql`, left-joining `portfolio_trust_audits`:
1. **Verdict tier**: `PROMOTED` > `COLLECTING DATA` > `NO EDGE` > `DECAYING` > unaudited.
2. **Tie-breakers**: Lower always-valid `p_seq`, higher `excess_return_pct`, higher `alpaca_match_pct`, more `live_days`, and active portfolios before idle rows.

### Composite Score Components (RPC output)
- **Trading Performance (50% LLM / 70% System)**: Linear return mapping (`-15%` to `+15%`) blended (`0.7 / 0.3`) with combined win rate across closed exits (`SELL`/`COVER` with `realized_pnl IS NOT NULL`) and open positions (longs in `position_pnl` + open `SHORT` rows in `trades`).
- **Reasoning Quality (30% LLM only)**: Normalized [[concepts/conviction-points]] over evaluated `daily_predictions` rows (`NULL` for system portfolios; second-step verifier scoring removed).
- **Consistency (20% LLM / 30% System)**: Laplace-smoothed daily return consistency `((up_days + 2) * 100) / (active_days + 4)` from `portfolio_performance`.

## Implementation

- **Database migrations**: `20261210120000_leaderboard_active_first_rank.sql` (active-first ranking, `is_active` flag), `20261211224500_leaderboard_exclude_user_bots.sql` (drops `user_bot` cohort), `20261211231000_create_portfolio_trust_audits.sql` (`portfolio_trust_audits`), and `20261212003000_leaderboard_sort_trust.sql` (`p_sort_by = 'trust'`). Contract tests live in `db/tests/011_leaderboard_sort_test.sql`.
- **Types (`packages/database/index.ts`)**: `LeaderboardEntityType = 'llm' | 'system'`, `LeaderboardCategoryCounts = { all, llm, system }`, and `PortfolioTrustAudit`. Display names for `sys-*` slugs resolve through `getLeaderboardDisplayInfo`.
- **Fetcher (`apps/web/src/features/leaderboard/api/fetch-leaderboard.ts`, `fetch-trust-audits.ts`)**: Calls `get_leaderboard_page` via HTTP `GET` for numeric windows (`7`, `30`, `90`) and `POST` for `null` (`ALL`) so JSON `null` reaches SQL cleanly.
- **Route & Page (`apps/web/src/routes/index.tsx`, `LeaderboardPage.tsx`)**:
  - Prehydrates page 1 (`pageSize = 10`, `sortBy = 'trust'`), `resolveAtmospherePhase(new Date(), 'market-et')`, `trustAudits`, and the 4-hour comparison payload in the SSR loader.
  - **Receipts hero strip**: Summarizes audited strategy count, total verified fills, aggregate Alpaca match %, and `as_of_date`, linking to `/audits`.
  - **Significance strip (`LeaderboardSignificanceStrip`)**: Beside the receipts strip in the same evidence band, states how many audited strategies clear the promotion bar (`PROMOTED`) and the strongest candidate by lowest `p_seq` — excess vs SPY, beta, `p_seq`, `q_bh`, and `live_days/days_needed` sessions — read verbatim from `portfolio_trust_audits` (no frontend statistics; see `specs/hero-significance/SPEC.md`).
  - **Chart & Equal-Width Legend**: Pre-plots the window+category top 3 trustworthy portfolios (`getLeaderboardTopPlotsFn`) against `SPY` (cap 5 series, 16 selectable benchmarks) with `LeaderboardPlotLegend` using `repeat(auto-fit, minmax(min(100%, 12rem), 1fr))` and in-flow `.voxel-trough` crosshair inspection.
  - **Full-Width Standings Cards (`LeaderboardCards`)**: Stacked `grid-cols-1` cards displaying rank, verdict badge, return, excess vs. `SPY`, realized P&L, `p_seq`, `q_bh`, Alpaca match %, live days, and max drawdown inside aligned `.voxel-trough` slots. Idle rows sort at the bottom with `rank = NULL` and `"No trades this window"`.

## Related
- [[entities/strategy-trust]] — `portfolio_trust_audits` math and verdicts
- [[entities/database]] — Postgres schema and RPCs
- [[entities/web-app]] — Dashboard routing
- [[concepts/system-portfolios]] — Mechanical `sys-*` portfolios
- [[entities/design-system]] — Voxel primitives and in-flow rules
- [[concepts/zero-frontend-compute]] — Pre-materialization architecture
- [[entities/recipe-studio]] — Retired user-bot builder
