# Live Trader Weekly Autoresearch & History Context (SPY + BTC)

## Objective
Switch `live-spy-trader`, `live-btc-trader`, and `live-btc-jev` prompt/criteria autoresearch from monthly to weekly cadence on the existing Sunday run, passing 7d + 30d metrics, past prompt lineage, and trade reasons/outcomes to the mutator, and stamping `prompt_variant_tag` on live turns.

## Metric
Hermetic pytest suite covers weekly gating, 7d+30d scoring/ratchet, rollback-to-baseline mutation, past prompt & trade history formatting, and `prompt_variant_tag` persistence; `main.py live-trader-autoresearch --dry-run` succeeds; `./.agents/skills/verify/scripts/verify.sh --engine` passes with 0 regressions.

## Prior Art (QMD Wiki)
- `wiki/entities/live-agent-trader.md` (live SPY/BTC/Jev prompt store, 5m turn persistence, `prompt_experiments` integration)
- `wiki/entities/cron-dispatcher.md` (Sunday 20:00 ET local `autoresearch` lane runs `main.py autoresearch`)

## Invariants
- Zero DDL migrations (`prompt_experiments`, `trades`, and `market_feeling` schemas unchanged).
- Frozen identity headers, `STALE_TAPE_SYSTEM_RULE`, and JSON output schemas remain engine-managed; `live_prompt_store` fails soft to hardcoded defaults on missing rows or DB errors.
- Active-row write ordering never leaves zero active variants on insert or LLM failure; rollback restores baseline before attempting mutation.
- Forbidden Red-Line files remain untouched.

## Simplest Acceptable Version
Replace the monthly day 1-7 gate in `live_trader_metrics.py` with a 7-day weekly gate (`>= 3` SPY / `>= 5` BTC snapshots, 7-day cooldown anchored in `America/New_York`), extract history/receipt prompt builders into `live_trader_context.py`, wire 7d+30d evaluation and rollback-then-mutate into `live_trader_autoresearch.py`, and stamp atomic `prompt_variant_tag` onto `market_feeling.trades_summary`.

## Non-goals
- New systemd timers or GitHub Actions workflows.
- Changing 25% live sizing, slippage, or `exposure_cap` (`0.20`) mechanics.
- Frontend `/autoresearch` or `/live-trader` UI changes.

## Acceptance Criteria
- WHEN `live_intraday_agent.py` or `live_btc_agent.py` persists a turn, THE SYSTEM SHALL stamp `prompt_variant_tag` from the cached active `prompt_experiments` row (or `None` on default fallback) onto `market_feeling.trades_summary` without extra DB queries.
- WHEN `live_trader_autoresearch` runs in `auto` or `weekly` mode with `>= 3` SPY / `>= 5` BTC trailing 7d snapshots and no mutation in the last 7 days (or `--force`), THE SYSTEM SHALL evaluate 7d + 30d metrics, ratchet against the weekly-normalized baseline score, and persist a weekly mutated variant (`week_end = today + 7d`).
- WHEN an active mutated variant trips the 7d rollback circuit breaker in `auto` or `weekly` mode, THE SYSTEM SHALL restore the best baseline, mark the variant `crashed`/`discarded` with rollback metadata, and mutate from that baseline when the weekly gate is open (or stop after rollback in `health_check` mode or when history is insufficient).
- WHEN `_generate_live_mutation` calls the autoresearch LLM, THE PROMPT SHALL include trailing 7d metrics, rolling 30d metrics, past prompt experiment history (tags, statuses, scores, insights, strategy/criteria excerpts), executed trades with `realized_pnl` and `reasoning`, and recent `market_feeling` turn summaries.

## Permitted Paths
- `specs/live-trader-weekly-autoresearch/SPEC.md`
- `apps/engine/trading/live_prompt_store.py`, `apps/engine/trading/test_live_prompt_store.py`
- `apps/engine/trading/live_intraday_agent.py`, `apps/engine/trading/test_live_intraday_agent.py`
- `apps/engine/trading/live_btc_agent.py`, `apps/engine/trading/test_live_btc_agent.py`
- `apps/engine/autoresearch/live_trader_metrics.py`, `apps/engine/autoresearch/test_live_trader_metrics.py`
- `apps/engine/autoresearch/live_trader_context.py`, `apps/engine/autoresearch/test_live_trader_context.py`
- `apps/engine/autoresearch/live_trader_autoresearch.py`, `apps/engine/autoresearch/test_live_trader_autoresearch.py`
- `apps/engine/cli/autoresearch.py`, `apps/engine/cli/test_cli.py`, `apps/engine/tests/test_remaining_live_fixes.py`
- `wiki/entities/live-agent-trader.md`

## Forbidden Red-Line Paths
- `db/migrations/*.sql`, `apps/engine/autoresearch/evaluator.py`, `apps/engine/local_autoresearch/single_prompt_ratchet.py`, `.github/workflows/*`, `apps/engine/agent_pre_tool_gate.py`, `.pi/extensions/finish-gate.ts`

## Verification Commands
- `cd apps/engine && ./.venv/bin/python3 -m pytest trading/test_live_prompt_store.py trading/test_live_intraday_agent.py trading/test_live_btc_agent.py autoresearch/test_live_trader_metrics.py autoresearch/test_live_trader_context.py autoresearch/test_live_trader_autoresearch.py cli/test_cli.py tests/test_remaining_live_fixes.py -q`
- `./.agents/skills/verify/scripts/verify.sh --engine`
- `cd apps/engine && ./.venv/bin/python3 wiki_lint.py`
