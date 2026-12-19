# Trade reasoning snapshot and ops-marker separation

## Objective

`trades.reasoning` mixes human rationale, crash-recovery markers (`session-*`), and `NULL`s across LLM and picks flows, forcing triggers and readers to branch, fuzzy-match, or hash `NULL`/ops markers on-chain. Make every new trade row a self-contained, write-once audit snapshot without breaking existing on-chain proofs.

## Simplest Acceptable Version

Add `reasoning_source` (`CHECK`-constrained provenance tag alongside existing `decision_id`) and `ledger_note` (crash-recovery markers isolated from `reasoning`) to `public.trades`. Stamp `trades.reasoning` and `reasoning_source` at `INSERT` across all trade writers (including a short rule description for mechanical trades), backfill unanchored historical rows only, expose `daily_stock_picks` and prediction rationale fields in chat read tools, and simplify read paths/triggers to read `trades.reasoning` directly (falling back to upstream only for pre-cutoff anchored rows where `reasoning IS NULL`).

## Non-goals

- No deletion or renaming of `trades.decision_id`, `trades.reasoning_trace`, or upstream tables (`decisions`, `daily_stock_picks`, `daily_predictions`, `sector_predictions`, `llm_reasoning_logs`).
- No mutation of `trades.reasoning` on rows already covered by `ledger_anchor_items` or `daily_ledger_seals` (preserves committed `reasoning_sha256` proofs).
- No changes to trading logic, sizing, or execution timing.

## Acceptance Criteria

- WHEN migrating `public.trades`, THE SYSTEM SHALL add `ledger_note TEXT` and `reasoning_source TEXT CHECK (reasoning_source IN ('decision','stock_pick','daily_prediction','sector_prediction','live_intraday','mechanical','system_op'))`.
- WHEN a daily session leg opens or closes (`open_daily_session_leg`, `close_daily_session_leg`, `daily_session_ledger.py`, `daily_session_reads.py`, `daily_session_orders.py`, `daily_session_reconcile.py`), THE SYSTEM SHALL store and read `session-*` markers in `trades.ledger_note` (dual-reading `reasoning` only for legacy rows) and stamp the forecast `daily_predictions.rationale` into `trades.reasoning` with `reasoning_source = 'daily_prediction'`.
- WHEN `execute_portfolio_trade` or any direct `trades` insert runs, THE SYSTEM SHALL accept/write `p_reasoning_source` (default `NULL` for caller compat) and populate `trades.reasoning` at `INSERT` across: LLM portfolios (`decision.reasoning`, `'decision'`), picks entry/exit (`pick.reasoning`, `'stock_pick'`), live intraday (`thought`, `'live_intraday'`), sector entries/exits/rebalances (forecast rationale + `'sector_prediction'`, or short rule string + `'mechanical'`), and task flows (`max_pain`, `pead_drift`, `smid_compounder`, `frontier_tech`, `sentiment_fader`, `future_forces`, `lin_renko`, dust cleanup).
- WHEN running the one-time backfill, THE SYSTEM SHALL skip any row present in `public.ledger_anchor_items` or sealed prior to cutoff, populating `reasoning` and `reasoning_source` only on unanchored rows and moving `session-*` markers to `ledger_note` only on unanchored rows.
- WHEN `enqueue_ledger_anchor` or `daily_seal.py` hashes a new trade, THE SYSTEM SHALL hash the real `trades.reasoning` write-once at `INSERT` with zero joins.
- WHEN `trade_broadcast` trigger fires, THE SYSTEM SHALL prefer `NEW.reasoning` when `NEW.reasoning_source IS NOT NULL` (keeping the legacy branch only for `NULL` pre-cutoff rows, and dropping `ledger_note` ops markers from rationale).
- WHEN `fetchTrades` (`apps/web/src/features/portfolios/api/fetch-trades.ts`) runs, THE SYSTEM SHALL display `trade.reasoning` directly (falling back to `decisions` / `daily_stock_picks` by exact id only when `trade.reasoning` is `NULL`).
- WHEN `ALLOWED_READ_TABLES` (`apps/web/src/features/chat/chat-tool-defs.ts`) is queried, THE SYSTEM SHALL expose `trades.reasoning_source` and `decision_id`, add `daily_stock_picks`, and include `sector_predictions.reasoning` and `daily_predictions.rationale`.

## Permitted Paths

- `db/migrations/*` (new migration for columns, RPC signatures, trigger update, guarded backfill)
- `apps/engine/execution/{portfolio,picks_legs,picks_entry,picks_fakes,daily_session_ledger,daily_session_reads,daily_session_orders,daily_session_reconcile,daily_trading,sector_ledger,sector_execution,sector_exit,system_portfolios,system_shorts,future_forces}.py`
- `apps/engine/pipeline/decision_processor.py`
- `apps/engine/trading/intraday_portfolio.py`
- `apps/engine/tasks/{max_pain_task,pead_drift_task,smid_compounder_task,frontier_tech_task,sentiment_fader_task,future_forces_task,lin_renko_task}.py`
- `apps/engine/tests/*`, `apps/engine/execution/test_*.py`, `apps/engine/trading/test_*.py`
- `apps/web/src/features/portfolios/api/fetch-trades.ts` and its tests
- `apps/web/src/features/chat/chat-tool-defs.ts` and its tests
- `specs/trade-reasoning-snapshot/SPEC.md`

## Verification Commands

- `cd apps/engine && ./.venv/bin/python3 -m pytest -n 4 -q`
- `./apps/engine/.venv/bin/ruff check apps/engine/ && ./apps/engine/.venv/bin/ruff format --check apps/engine/`
- `pnpm biome check && pnpm --filter web typecheck && pnpm build:web`
- `cd apps/web && pnpm test --maxWorkers=4`
- `./apps/engine/.venv/bin/python3 apps/engine/wiki_lint.py`
