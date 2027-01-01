---
name: system-portfolio-execution
description: Build, audit, or fix mechanical sys-* portfolio execution lanes and exits. Invoke with /system-portfolio-execution.
disable-model-invocation: true
---

# System Portfolio Execution (`sys-*`)

Invariants and procedure for mechanical `sys-*` portfolios (daily SPY/TLT, picks, sector, PEAD, horizon). For LLM-agent prompt loops use `autoresearch-loop-audit`; for single-trade alert forensics use `trade-alert-forensics`.

## Core Invariants

1. **Idempotent writes & deterministic IDs**: Key entry/exit rows deterministically so manual CLI runs racing daemon ticks cannot double-book.
2. **Long-only `portfolio_positions`**: Never write negative quantities into `portfolio_positions` (`CHECK (quantity >= 0)`). Open `SHORT` legs live in `trades` (`signal='SHORT'`, `realized_pnl IS NULL`) and are valued from the ledger across `update_prices`, `pipeline/stages`, and `apps/engine/execution/mtm_loop.py`.
3. **Crash-window safety on multi-write closes**: Order writes `SELL`/`COVER` -> credit cash -> delete position, or prefer an atomic Postgres RPC. Record expected post-credit balance and compare with strict equality + compare-and-set (`eq("cash_balance", expected)`). Never clamp cash to zero. See `references/crash-window-ledger.md`.
4. **Fresh quotes for fills**: Price orders via `MarketDataManager.get_fresh_quote`, never `get_quote` (which falls back up to 24h).
5. **Lock & calendar hygiene**: Re-read the clock after acquiring `strategy_lock`; gate entries on exchange calendar (`is_trading_stamp`); gate only entries — never exits — on `is_allowed_daily_spy_owner` so delisted/archived books can still close.
6. **Re-read cash after settling prior legs**: Settlement updates the `portfolios` row directly; cached objects size new cycles on stale cash.
7. **Honest error status**: Return `error` (not `success`) on full or partial exit failures; put `if dry_run` above recovery branches and alert inserts, using read-only selects instead of `get_or_create`.
8. **Per-portfolio isolation**: Wrap each portfolio in `try/except` so one bad row cannot strand sibling books.
9. **Performance snapshots**: Upsert `portfolio_performance` keyed on `(portfolio_id, date)` on exit paths as well as marks cycles.
10. **Owner IDs are slots, not versions**: Use `PORTFOLIO_MODELS` slot IDs (`sys-picks-*`); model versions live in `trades.model_version`. Retirement is declared once in `ARCHIVED_PORTFOLIO_OWNER_IDS` (`packages/config/models.json`); SQL views/RPCs must mirror it explicitly with parity tests (`references/owner-rename-duplicates.md`).
11. **Latched lanes**: Fresh marks + fresh signals + zero trades signals a latched lane (missed close left open legs while entry refuses prior open dates). Separate tradable open legs (settle) from non-trading-day phantom stamps (void with user approval and drift gate) per `references/latched-lane-recovery.md`.
12. **Audit linkage & alerts**: Stamp originating basket/prediction UUIDs in `trades.decision_id`. System alerts require UUID `source_id` (dedupe on `title` + `status = OPEN`), rendered `audit_type` (`DB_ANOMALY | DATA_QUALITY | CODE_ERROR | SYSTEM_LOG`), and auto-resolution before early returns when scans return empty.
13. **Web labels**: Add new `sys-*` IDs to `SYSTEM_PORTFOLIO_SUBTITLES` and `StrategyExplainer` with colocated tests.

## Implementation Procedure

1. Confirm signal table, owner-id convention, and existing grading price basis (official RTH open/close).
2. Read the closest sibling slice (daily SPY, sector, or picks) and reuse existing helpers (`get_or_create_system_portfolio`, slippage/cash math, performance upsert).
3. Write hermetic failing tests first covering entry, entry idempotency, pre-inception skip, exit PnL + snapshot, exit idempotency, and failure/deferred branches.
4. Implement `apps/engine/execution/<strategy>_trading.py` with `run_<strategy>_trade(action, target_date, dry_run)`.
5. Wire CLI command (`core/config.py`, `apps/engine/cli/parser.py`, `apps/engine/cli/router.py`), daemon hook, marks prefix, web labels, and auditor check.
6. Verify with `./.agents/skills/verify/scripts/verify.sh --engine` (plus `--web` for label edits), run Tier 7 cold reviewer on the complete diff (including untracked files via `git add -N`), and mutation-check every new guard.
7. Before live deploys, state MiniPC rollout steps (`./docker/archive/deploy_secondary.sh cv-minipc@minipc`) separately. Update affected `wiki/` pages in place and run `apps/engine/wiki_lint.py`.

## Key References

- `references/wiring.md` — table columns, hook chain, DST notes, MiniPC rollout, live-DB & Max Pain probes.
- `references/crash-window-ledger.md` — marker format, CAS cash updates, recovery sweep invariants.
- `references/latched-lane-recovery.md` — diagnosing and safely unlatching blocked lanes.
- `references/equity-mark-forensics.md` — diagnosing/repairing corrupted equity marks with control + step bounds.
- `references/owner-rename-duplicates.md` — slot IDs and avoiding duplicate forks during renames.
- `references/picks-entry-and-pead-exit.md` — picks entry planning and PEAD exit holding context.
- `references/holding-exit-context.md` — holding days and peak/trough derivation.
- `references/stranded-leg-settlement.md` — scoped dry-run settlement of stranded legs.
- `references/venue-receipts.md` — one-share broker receipts and wash-trade handling.
- `wiki/concepts/trade-broadcast-feed.md` — outbox + relay design for trade feeds (canonical; supersedes old reference draft).
- `references/weekly-lane-open-readiness.md` — weekly lane readiness checklist.
