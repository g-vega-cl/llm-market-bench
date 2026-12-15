---
tags: [web, database, ai-performance, analytics]
category: entity
---

# LLM Leaderboard & Screening Tool

Historically documented the unified leaderboard RPCs (`get_leaderboard_page` and `get_llm_leaderboard_metrics`) when user bots (`strategy_recipes`) were included. Since December 2026, user bots are excluded (`20261211224500_leaderboard_exclude_user_bots.sql`), `/leaderboard` 301-redirects to `/`, and `/` defaults to `p_sort_by = 'trust'` joining `portfolio_trust_audits` (`20261212003000_leaderboard_sort_trust.sql`).

See [[entities/leaderboard]] for the current front-door architecture and [[entities/strategy-trust]] for the statistical trust verdicts.

## RPC Query & Caching Rules (Still Active)

- Read requests call the `STABLE` `GET`-routable RPCs (`get_leaderboard_page`, `get_llm_leaderboard_metrics`) via PostgREST HTTP `GET` for numeric `7`, `30`, and `90` day windows so reads execute locally on the MiniPC read-replica (`[[concepts/zero-frontend-compute]]`).
- **All-Time (`null`) uses `POST`**: Passing `null` in a query string serializes as `"null"` and fails `p_time_window_days INT` with `22P02`, so `fetchLeaderboardPage` uses `{ get: typeof timeWindowDays === 'number' }`.
- **Competitor Population**: Strictly enforces the 5 `active_llm_owners` version-free family slots (`claude-haiku`, `gpt-luna`, `gemini-flash-lite`, `deepseek-flash`, `minimax-flash`; each mapped to its current model id from `PORTFOLIO_MODELS` when joining decisions/predictions) plus active `sys-*` / `sys_*` portfolios (excluding archived owners). `user_bot` rows are excluded in SQL; `live-spy-trader` (`/live-trader`) and `lin-renko-*` (`/renko`) live outside the RPC filter.
- **Open Shorts & Up Days**: `portfolio_open_positions` counts both `position_pnl` longs and open `SHORT` rows in `trades` (`realized_pnl IS NULL`), while `up_days` / `active_days` come from `portfolio_performance`.

## Related

- [[entities/leaderboard]]
- [[entities/strategy-trust]]
- [[entities/database]]
- [[concepts/conviction-points]]
- [[concepts/zero-frontend-compute]]
