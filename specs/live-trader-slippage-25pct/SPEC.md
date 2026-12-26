# Live-trader 3-cent slippage and 25% sizing

## Objective
Charge live-trader paper fills a fixed $0.03/unit adverse slippage and raise the shared target allocation from 20% to 25% equity.

## Metric
`cd apps/engine && ./.venv/bin/python3 -m pytest trading/test_intraday_portfolio.py` passes with BUY fills at reference + $0.03, SELL fills at reference - $0.03, and default sizing at 25%; web label test expects `Target: 25% BTC Cap`.

## Invariants
- Sizing still uses reference `current_price` and target `TARGET_ALLOCATION_PCT`; no change to Alpaca receipt quantities or mirror payload.
- Mark-to-market equity uses reference `current_price`; realized P&L reflects slipped entry/exit.
- No DB migration or RPC signature change; no retroactive edits to existing trades.
- Chart marker logic and page structure unchanged; no badges added.

## Simplest Acceptable Version
Add one slippage helper next to `compute_intraday_trade_sizing`, apply it to `p_price` for BUY/SELL while keeping `p_mark_prices` at the reference price, cap BUY quantity to cash at the slipped price, and change the sizing constant plus prompt/UI copy to 25%.

## Non-goals
- Fees/commissions, bps or asset-specific slippage models, Alpaca fill-price reconciliation.
- Backfilling historical trades or resizing existing positions outside the next BUY turn.

## Acceptance Criteria
- WHEN a BUY executes at reference $500.00, THE SYSTEM SHALL record trade price $500.03, debit cash using $500.03, and mark the position at $500.00.
- WHEN a SELL executes at reference $500.00, THE SYSTEM SHALL record trade price $499.97 and credit cash using $499.97.
- WHEN the default target is used on $10,000 cash at $500.00, THE SYSTEM SHALL size 5 shares (25%, $2,500) rather than 4 shares (20%, $2,000).
- WHEN the live-trader UI shows the target caption, THE SYSTEM SHALL read `Target: 25% <unit> Cap`.

## Permitted Paths
- `apps/engine/trading/intraday_portfolio.py`
- `apps/engine/trading/test_intraday_portfolio.py`
- `apps/engine/trading/live_intraday_agent.py`
- `apps/engine/trading/live_btc_agent.py`
- `apps/engine/trading/live_prompt_store.py`
- `apps/web/src/features/home/components/ConsolePortfolioStrip.tsx`
- `apps/web/src/features/home/components/ConsolePortfolioStrip.test.tsx`
- `wiki/entities/live-agent-trader.md`, `wiki/entities/intraday-portfolio.md`, `wiki/index.md`
- `specs/live-trader-slippage-25pct/SPEC.md`

## Forbidden Red-Line Paths
- `db/migrations/*`, `apps/engine/autoresearch/evaluator.py`

## Verification Commands
- `cd apps/engine && ./.venv/bin/python3 -m pytest trading/test_intraday_portfolio.py trading/test_live_intraday_agent.py trading/test_live_btc_agent.py`
- `cd apps/engine && ./.venv/bin/ruff check trading/`
- `cd apps/web && pnpm vitest run src/features/home/components/ConsolePortfolioStrip.test.tsx`
- `./.agents/skills/verify/scripts/verify.sh --engine --web`
