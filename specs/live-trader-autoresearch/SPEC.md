# Live Trader Monthly Autoresearch & Weekly Rollback (SPY + BTC)

## Objective
Add monthly prompt/criteria autoresearch with a weekly underperformance auto-rollback circuit breaker for `live-spy-trader`, `live-btc-trader`, and `live-btc-jev` using the existing `prompt_experiments` table.

## Metric
Hermetic pytest suite covers prompt split/cache, exposure-matched scoring, weekly rollback triggers, monthly ratchet/mutation, agent hot-path loading, and CLI/runner wiring; `main.py live-trader-autoresearch --dry-run` succeeds cleanly against live DB; `./.agents/skills/verify/scripts/verify.sh --engine` passes with 0 regressions.

## Invariants
- Zero DDL migrations (`prompt_experiments` schema unchanged); zero edits to Red-Line files (`evaluator.py`, `single_prompt_ratchet.py`, `.github/workflows/*`).
- Frozen identity, `STALE_TAPE_SYSTEM_RULE`, and JSON output schema remain engine-managed; autoresearch mutates only the analytical strategy block (LLM tracks) or `BUY`/`SELL`/`HOLD` criteria JSON (`live-btc-jev`).
- `live_intraday_agent.py` and `live_btc_agent.py` fail soft to exact current hardcoded defaults on missing rows or DB read errors, preserving existing live behavior.
- Existing portfolio/daily/sector autoresearch tracks remain unaffected (`run_all()` isolates failures with `logger.exception`).

## Simplest Acceptable Version
A cached runtime loader (`trading/live_prompt_store.py`) feeds active variants to `live_intraday_agent.py` and `live_btc_agent.py`, while `autoresearch/live_trader_metrics.py` + `autoresearch/live_trader_autoresearch.py` run weekly rollback checks and monthly (days 1–7) LLM ratchets via `main.py autoresearch` and `main.py live-trader-autoresearch`.

## Non-goals
- Frontend `/autoresearch` or `/live-trader` prompt-diff UI panels.
- Historical 1m-bar backtest replay simulator for intraday SPY/BTC prompts.
- Modifying `live-spy-trader` / `live-btc-trader` 20% sizing or Alpaca execution mechanics.

## Acceptance Criteria
- WHEN `live_intraday_agent.py` or `live_btc_agent.py` runs a turn, THE SYSTEM SHALL load the active variant from `prompt_experiments` (60s TTL cache) and fall back cleanly to hardcoded defaults if absent or unreadable.
- WHEN `live_trader_autoresearch` runs a weekly check-in on an active non-baseline variant, THE SYSTEM SHALL roll back to the highest-scoring baseline (marking the variant `crashed` or `discarded`) if trailing 7d turns `< 3`, OR 7d max drawdown exceeds cap (`1.5%` SPY / `3.0%` BTC), OR 7d return lags both exposure-matched (`0.20x`) benchmark and baseline weekly pace by `>= 0.75%` (SPY) / `>= 1.5%` (BTC) with `>= 3` executed trades, and record a rollback memory.
- WHEN `live_trader_autoresearch` runs in days 1–7 of a month (or `--force`) with `>= 18` SPY / `>= 25` BTC daily performance snapshots and no mutation yet that month, THE SYSTEM SHALL score the active variant (`return_pct - 0.5*max_drawdown_pct + 0.25*alpha_pct`), ratchet against baseline, generate a mutated strategy/criteria via `AUTORESEARCH_MODEL`, and persist it as `active` in `prompt_experiments` (or make zero writes under `--dry-run`).
- WHEN `main.py autoresearch` (`run_all()`) or `main.py live-trader-autoresearch` executes, THE SYSTEM SHALL run all 3 live trader tracks without blocking existing weekly tracks.

## Permitted Paths
- `specs/live-trader-autoresearch/SPEC.md`
- `apps/engine/trading/live_prompt_store.py`, `apps/engine/trading/test_live_prompt_store.py`
- `apps/engine/trading/live_intraday_agent.py`, `apps/engine/trading/live_btc_agent.py`, `apps/engine/trading/test_live_intraday_agent.py`, `apps/engine/trading/test_live_btc_agent.py`
- `apps/engine/autoresearch/live_trader_metrics.py`, `apps/engine/autoresearch/live_trader_autoresearch.py`, `apps/engine/autoresearch/test_live_trader_autoresearch.py`, `apps/engine/autoresearch/runner.py`
- `apps/engine/core/config.py`, `apps/engine/cli/parser.py`, `apps/engine/cli/autoresearch.py`, `apps/engine/cli/router.py`, `apps/engine/cli/test_cli.py`
- `wiki/entities/live-agent-trader.md`

## Forbidden Red-Line Paths
- `db/migrations/*.sql`, `apps/engine/autoresearch/evaluator.py`, `apps/engine/local_autoresearch/single_prompt_ratchet.py`, `.github/workflows/*`, `apps/engine/agent_pre_tool_gate.py`, `.pi/extensions/finish-gate.ts`

## Verification Commands
- `cd apps/engine && ./.venv/bin/python3 -m pytest trading/test_live_prompt_store.py trading/test_live_intraday_agent.py trading/test_live_btc_agent.py autoresearch/test_live_trader_autoresearch.py cli/test_cli.py -q`
- `./apps/engine/.venv/bin/ruff check apps/engine/ && ./apps/engine/.venv/bin/ruff format --check apps/engine/`
- `./.agents/skills/verify/scripts/verify.sh --engine`
