---
tags: [leaderboard, performance, analytics, trust]
category: entity
---

# Leaderboard (Audited Strategies Front Door)

The leaderboard at `/` ranks active LLM portfolios and systematic portfolios (`sys-*`) across `7D`, `30D`, `90D`, and `ALL` windows, defaulting to statistical trustworthiness (`p_sort_by = 'trust'`) rather than raw lucky returns (`specs/strip-bot-builder/SPEC.md`, `specs/trust-first-leaderboard/SPEC.md`). `/leaderboard` and `/portfolios` both 301-redirect to `/`.

## Competitor Population

- **Active LLMs (`llm`)**: Strictly the 5 version-free family slots in `active_llm_owners` (`claude-haiku`, `gpt-luna`, `gemini-flash-lite`, `deepseek-flash`, `minimax-flash`). The RPC maps each slot to its current model id from `portfolio_models` when joining `decisions.model_name` / `daily_predictions.model_name`, so one book carries all versions of the family. (`live-spy-trader` is a separate dedicated console at `/live-trader` and is not in `active_llm_owners`.)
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

- **Database migrations**: `20261210120000_leaderboard_active_first_rank.sql` (active-first ranking, `is_active` flag), `20261211224500_leaderboard_exclude_user_bots.sql` (drops `user_bot` cohort), `20261211231000_create_portfolio_trust_audits.sql` (`portfolio_trust_audits`), `20261212003000_leaderboard_sort_trust.sql` (`p_sort_by = 'trust'`), `20261214170000_portfolio_trust_audit_history.sql` (`portfolio_trust_audit_history` for point-in-time daily Top-5 Trustworthy snapshots, backfilled over 180 days by `backfill_trust_history`), `20261215120000_purge_archived_trust_history.sql` (deletes derived history rows of archived owners), `20261215130000_rename_model_portfolios.sql` (active model books renamed to family slot owner ids), `20261215140000_model_epochs_and_trade_version.sql` (`portfolio_model_epochs` + `trades.model_version`), `20261215150000_leaderboard_metrics_portfolio_slots.sql` (RPC ranks the five slots and maps them to model ids), and `20261217005600_homepage_header_stats.sql` (`get_homepage_header_stats()` for the homepage micro-bar), `20261217131000_homepage_header_stats_arena_cohort.sql` (Arena-eligible cohort revision of the header RPC, dropping no-anchor books from 7D/30D). Contract tests live in `db/tests/011_leaderboard_sort_test.sql` and `db/tests/015_homepage_header_stats_test.sql`.
- **Types (`packages/database/index.ts`)**: `LeaderboardEntityType = 'llm' | 'system'`, `LeaderboardCategoryCounts = { all, llm, system }`, `PortfolioTrustAudit`, `PortfolioTrustHistoryRow`, `ArenaTradeReceipt`, `ArenaPayload`, and `HomepageHeaderStat`. Display names for `sys-*` slugs resolve through `getLeaderboardDisplayInfo`.
- **Fetchers (`apps/web/src/features/leaderboard/api/fetch-leaderboard.ts`, `fetch-trust-audits.ts`, `fetch-arena-data.ts`, `fetch-homepage-header-stats.ts`)**: `fetchTrustAudits()` joins `portfolios(id, owner_id)` and returns only non-archived owners (owner-lookup failure returns `{}`); `fetchArenaPayload` filters `portfolio_trust_audits` through the arena eligibility gate (`>=60` live days, `>=10` trades, `>=95%` Alpaca match, auditor not failed, verdict not `COLLECTING DATA` or `DECAYING`), reads up to 180 calendar days of daily Top-5 history for those ids from `portfolio_trust_audit_history` (falling back to current `portfolio_trust_audits` top 5 when empty), drops archived ids from eligibility/meta/series/trades, covers every active audit in `payload.portfolios`, and fetches trimmed trade receipts (`trades` + `decisions` + `ledger_anchor_items`) only for portfolios entering the Top-5 union. `fetchHomepageHeaderStats()` calls `get_homepage_header_stats()` and normalises the reply — snake→camel, numeric strings coerced, missing/malformed fields → null, missing windows filled, RPC error → `[]` (the header renders `—`).
- **Route & Page (`apps/web/src/routes/index.tsx`, `LeaderboardPage.tsx`)**:
  - **Header micro-bar (`HomepageHeaderBar`)**: the h1 `Can AI outperform the market?` plus one Voxel trough bar holding the `1D / 7D / 30D` `Button` segment, `vs SPY` Best/Avg/Med excess returns for the Arena-eligible ranked cohort (the same `isArenaEligible` gate the 180D chart uses: 60+ live days, 10+ trades, 95%+ Alpaca match, auditor passed, verdict not `COLLECTING DATA`/`DECAYING`), the cohort count (`{cohortSize} books`, sr-only `Arena-eligible cohort: `), the SPY benchmark return, and `Inspect books →` (in-page `#trust-audits`). All three windows arrive precomputed from `get_homepage_header_stats()` via `fetchHomepageHeaderStats()`; 30D is the default tab, 1D reads `—` until a session open exists, and no refetch happens on toggle. The bar wraps inside itself (`flex-wrap`, no viewport breakpoints): one row at desktop, three stacked rows at 340px.
  - **Two-Sided Live Arena (`ArenaChartPanel`, `ArenaReceiptsTape`)**: Left panel renders an inline cohort statistical gate bar (`promoted/audited`, `cleared/audited`, leader `p_seq`, `live/needed`), a scrubbable 180D active excess-return SVG race vs `SPY` (`0.0%` baseline) with a synchronized SPY sub-strip — the SVG mounts only after `useChartFrameSize` reports the frame's own content width via `ResizeObserver`, with a height-matched `Skeleton` (`h-84`) holding the chart box on SSR and the first render so no guessed 600-unit viewBox is ever painted — opening settled on the latest live session with zero mount RAF work; clicking `Replay 180D` runs the 16s one-shot RAF sweep with `900ms` Top-5 swap dwells and settles on the final session, SVG drag scrubbing captures the pointer across bounds, and mouse hover over a legend item isolates that curve via `.arena-curve-fade`; right panel pairs a height-locked `Playhead | Latest` Trade Receipts tape (with inline active-model filter clear inside the header) scoped to the active Top 5 with AI reasoning excerpts, Alpaca receipts, and BaseScan `tx` links.
  - **Portfolio Trust Audits Table (`PortfolioTrustAuditsTable`)**: High-density Voxel `Table` of all active audited portfolios — archived owners are hidden from live surfaces (still on `/retired-agents` and `/portfolios/<id>`) and only the five `PORTFOLIO_MODELS` slot owner ids classify as `LLM` (every other active owner, e.g. `live-spy-trader` and `lin-renko-agent-deepseek-flash`, is `System`) — with `Live / Needed` sample-power bar, `Excess vs SPY`, `p_seq`, `q_bh`, `Alpaca Match (since Dec 14)` (the cell also shows `all-time` receipt coverage), `Verdict Gate`, a single verdict-gate `Select` alongside `All / LLMs / System` and `Trustworthy | Excess Return` controls, and row navigation to `/portfolios/$portfolioId`.
  - **Footer Ledger Band (`CedarRidgeBackdrop`, `LeaderboardReceiptsStrip`)**: Subtle Cedar Ridge diorama footer with Base + BTC seal status, `/audits`, `/how-it-works`, and `SceneHudControls`. See `specs/homepage-live-arena/SPEC.md`.

## Related
- [[entities/strategy-trust]] — `portfolio_trust_audits` math and verdicts
- [[entities/database]] — Postgres schema and RPCs
- [[entities/web-app]] — Dashboard routing
- [[concepts/system-portfolios]] — Mechanical `sys-*` portfolios
- [[entities/design-system]] — Voxel primitives and in-flow rules
- [[concepts/zero-frontend-compute]] — Pre-materialization architecture
