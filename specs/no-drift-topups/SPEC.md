# Disable Drift Top-Ups While Already Positioned

## Objective
Treat `BUY` while already `LONG` and `SHORT` while already `SHORT` as `HOLD` across `live-spy-trader`, `live-btc-trader`, and `live-btc-jev` so price drift never triggers dust top-up trades, duplicate Base anchors, or extra `COVER`/`SELL` broadcast lots.

## Metric
- `cd apps/engine && ./.venv/bin/python3 -m pytest trading/test_intraday_portfolio.py trading/test_intraday_portfolio_shorts.py trading/test_live_prompt_store.py trading/test_live_btc_agent.py trading/test_live_intraday_agent.py -q` passes.
- `ruff check` and `ruff format --check` pass on touched files.
- Independent cold reviewer approves with `VERDICT: PASS` and `BLOCKING: 0`.

## Invariants
- Auto-flatten flips (`SHORT` while `LONG` -> `SELL` then `SHORT`; `BUY` while `SHORT` -> `COVER` then `BUY`) continue to work unchanged.
- Initial entries when flat still size up to +/-25% of total equity.
- Multi-lot `COVER` of pre-existing open short rows still closes 100% of open lots atomically.

## Simplest Acceptable Version
Short-circuit `BUY` when `held_qty > 0` and `SHORT` when `short_qty > 0` to `HOLD` inside `compute_intraday_trade_sizing`, and update the default strategy/Jev wording to match.

## Non-goals
- Rewriting or deleting historical dust trade rows already anchored on Base.
- Modifying `MIN_FRACTIONAL_ORDER_USD` (still guards initial flat entries).

## Acceptance Criteria
- WHEN `BUY` arrives and `current_shares > 0` (at any exposure level, e.g. 10% or 25%), THE SYSTEM SHALL return `HOLD` with `shares == 0`.
- WHEN `SHORT` arrives and `short_shares > 0` (at any exposure level, e.g. 10% or 25%), THE SYSTEM SHALL return `HOLD` with `shares == 0`.
- WHEN `execute_intraday_portfolio_turn` receives `SHORT` while holding an open fractional BTC short below 25% equity (e.g. after a price drop), THE SYSTEM SHALL emit `NO_OP` with zero RPC calls and zero Alpaca calls.
- WHEN `execute_intraday_portfolio_turn` receives `BUY` while holding an open long below 25% equity (integer SPY or fractional BTC), THE SYSTEM SHALL emit `NO_OP` with zero RPC calls and zero Alpaca calls.
- WHEN `SHORT` arrives while `LONG` or `BUY` arrives while `SHORT`, THE SYSTEM SHALL still auto-flatten the opposite leg and open a single fresh 25% entry.

## Permitted Paths
- `specs/no-drift-topups/SPEC.md`
- `apps/engine/trading/intraday_portfolio.py`
- `apps/engine/trading/live_prompt_store.py`
- `apps/engine/trading/live_intraday_agent.py`
- `apps/engine/trading/live_btc_agent.py`
- `apps/engine/trading/test_intraday_portfolio.py`
- `apps/engine/trading/test_intraday_portfolio_shorts.py`

## Forbidden Red-Line Paths
- `db/migrations/*`, `apps/engine/autoresearch/evaluator.py`, `apps/engine/local_autoresearch/single_prompt_ratchet.py`, `.github/workflows/*`

## Verification Commands
- `cd apps/engine && ./.venv/bin/python3 -m pytest trading/test_intraday_portfolio.py trading/test_intraday_portfolio_shorts.py trading/test_live_prompt_store.py trading/test_live_btc_agent.py trading/test_live_intraday_agent.py -q`
