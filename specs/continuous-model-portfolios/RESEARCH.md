# Continuous Model Portfolios — Measurement Notes (2026-12-14)

Read-only probes against the live archive DB + repo at main HEAD 235377bd.

## Owner ids today (43 portfolios)
LLM books (5): `claude-haiku-5-5`, `gpt-6-luna`, `gemini-3.5-flash-lite`, `deepseek-flash`,
`MiniMax-M3.1-Flash`.

Model-driven `sys-*` books active (with version tokens): `sys-daily-spy-MiniMax-M3.1-Flash`,
`sys-daily-spy-close-MiniMax-M3.1-Flash`, `sys-picks-MiniMax-M3.1-Flash`, `sys-picks-gpt-6-luna`,
`sys-daily-tlt-close-gpt-6-luna`. Already slot-shaped: four `sys-*-deepseek-flash` books.
Jev books: `sys-daily-spy-close-~typesafe/jev-latest`, `sys-daily-tlt-close-~typesafe/jev-latest`.

Archived (11, from `ARCHIVED_PORTFOLIO_OWNER_IDS`): `sys-daily-spy-MiniMax-M3`,
`sys-daily-spy-close-MiniMax-M3`, `sys-daily-spy-deepseek-v4-flash`,
`sys-daily-spy-close-deepseek-v4-flash`, `sys-daily-tlt-close-deepseek-v4-flash`,
`sys-daily-tlt-close-gpt-5.6-luna`, `sys-daily-spy-close-jev-local-autoresearched`,
`sys-daily-spy-close-jev-four-regime-champion`, `gpt-5.6-luna`, `MiniMax-M3`, `deepseek-v4-flash`.

## Trade stamping coverage
- `trades`: 2,203 rows. `decision_id` NULL on 1,590; all `sys-daily-spy-*` books have 0 decisions
  (122 trades each) — a decisions-only stamp would leave them NULL, hence the epoch fallback.
- Trades with decision (top owners): `gemini-3.5-flash-lite` 41/42, `deepseek-flash` 37/40,
  `MiniMax-M3.1-Flash` 32/33, `gpt-6-luna` 15/15, `claude-haiku-5-5` 16/16; `sys-picks-*`
  108/108 each; `sys-picks-consensus` 108/108.
- `decisions.model_name` distinct (1,365 rows): `gemini-3.5-flash-lite` 331, `claude-haiku-5-5` 286,
  `deepseek-flash` 282, `gpt-6-luna` 125, `gpt-5.6-luna` 119, `MiniMax-M3.1-Flash` 99,
  `MiniMax-M3` 97, `deepseek-v4-flash` 25, `sys-frontier-tech` 1.
- 9 direct trade insert sites: `execution/sector_ledger.py:242`, `execution/daily_trading.py:309,
  325`, `execution/system_shorts.py:259,319`, `execution/picks_legs.py:127,179,242`,
  `execution/sector_execution.py:241`; plus RPC `execute_portfolio_trade`
  (`db/migrations/20261126150000_execute_portfolio_trade_reasoning_trace.sql:174-205`), called from
  `execution/portfolio.py:364-425`.

## Owner-id derivation sites (engine)
- `core/config.py:271-319`: prefixes + `ALLOWED_DAILY_SPY_MODELS` + `is_allowed_daily_spy_owner`
  + `resolve_daily_spy_owners` (builds `sys-daily-spy-{model}` / `sys-daily-spy-close-{model}`).
- `analysis/analyze.py:18-24` MODELS list (model ids) → `Portfolio(owner_id=model)` at `:158`
  (dict keyed `portfolios[model]` used at `:295`, `:420`).
- `pipeline/stages.py:84-86` dust cleanup `Portfolio(owner_id=model)`.
- `pipeline/decision_processor.py:551` `Portfolio(owner_id=d.model_name)`.
- `execution/daily_trading.py:180` `owner_id = f"{owner_prefix}{model_name}"`.
- `execution/picks_legs.py:30-32` `picks_owner_id(model_name)` (callers: `picks_entry.py:91`,
  `picks_settlement.py:69,264`, `picks_legs.py:304,332`, `stock_picks_trading.py:125`).
- `execution/daily_session_orders.py:95-100` `Lane.owners(model_name, ...)` default
  `f"{self.owner_prefix}{model_name}"`; `SPY_LANE.owners_for=resolve_daily_spy_owners`;
  `TLT_LANE.owner_prefix=SYS_DAILY_TLT_CLOSE_OWNER_PREFIX`.
- `scripts/picks_close_check.py:37-40` hardcodes the four `sys-picks-*` owner ids.
- `execution/system_shorts.py:26` short-enabled prefixes; no model in owner ids.

## SQL
- Latest `get_llm_leaderboard_metrics`: `db/migrations/20261211224500_leaderboard_exclude_user_bots.sql:58-141`
  (`active_llm_owners`, `archived_owners`, `active_portfolios`, `model_decisions`,
  `model_conviction`) and `:249-311` (`portfolio_metrics`, joins at `:306-307`
  `mdec.m_name = ap.owner_id`, `mconv.m_name = ap.owner_id`).
- Latest `get_leaderboard_page`: `db/migrations/20261212003000_leaderboard_sort_trust.sql` wraps
  the metrics RPC; no model-id comparisons.
- `is_anchored_benchmark_owner` in `db/migrations/20261214000000_onchain_ledger_anchors.sql:230-271`
  lists the 5 model ids as `p_owner` (plus `live-spy-trader` and `sys-*` LIKE) and the 11 archived
  ids with `anchor_archived_owner_ids_begin/end` markers; parity test
  `apps/engine/anchoring/test_canonical.py:24-32` pins that exact path.
- `apps/engine/tests/test_archived_portfolios.py:140-159` expects the newest
  `get_llm_leaderboard_metrics` SQL to contain the five `*_MODEL` values (a `portfolio_models`
  map CTE keeps those strings present) and every archived id.

## Web
- `apps/web/src/features/leaderboard/lib/model-helper.ts:15-46` `modelDisplayConfig` keyed by
  `MODELS.*` (versioned). `getModelDisplayInfo` exact-matches normalized owner.
- `apps/web/src/features/portfolios/lib/config.ts:22-38` `getActiveOwnerIds()` = every string
  value in models.json (normalized); `isActiveOwnerId` = not archived && (sys || in active list).
- `apps/web/src/config/models.ts` = the 5 versioned model ids (mirror pinned by
  `tests/test_model_registry_currency.py:123-138`). `how-it-works.tsx:161-173` prints them.
- No web code constructs `sys-*` owner ids from model names (prefix checks only in
  `StrategyExplainer.tsx:561-567`, `portfolios/lib/config.ts:203-213`).

## Bump history precedent
- `e140f26a` (2026-11-17) renamed `gpt-5.6-luna→gpt-6-luna`, `deepseek-v4-flash→deepseek-flash`,
  `MiniMax-M3→MiniMax-M3.1-Flash`; the new ids started fresh $10k books and the old ones kept
  marking until liquidation on 2026-12-09. That is the split this spec removes going forward.
