# Live 24/7 Bitcoin Trader (auto-go + Jev)

## Objective
Run 24/7 intraday paper trading on spot `BTC/USD` via `live-btc-trader` (`auto-go`) and `live-btc-jev` (Jev classifier), backed by Alpaca 1m crypto candles, Jev-vetted BTC news, fractional `NUMERIC` ledger execution, and a `SPY | BTC` switcher on `/live-trader`.

## Metric
Hermetic engine + web unit suites pass, DDL migration applies cleanly preserving `position_pnl` and integer SPY hashes, MiniPC edge deploy + `/api/tape/health` returns `200 OK` with live BTC tape/agent lanes healthy, and `/live-trader` renders both SPY and BTC at 360px and desktop with zero console errors.

## Invariants
- Existing `live-spy-trader` 5m loop, SPY integer sizing, NYSE calendar gating, and on-chain anchor hashes stay byte-for-byte unchanged.
- No live real-money orders, no BTC shorting/leverage, and no silent exception swallowing.
- Core Web Vitals (`LCP <= 2.5s`, `INP <= 200ms`, `CLS <= 0.1`) and Voxel UI rules (no tooltips/modals/accordions) hold.

## Simplest Acceptable Version
Extend the existing `live-spy-trader` MiniPC daemon with a 24/7 BTC tape poller (`CryptoHistoricalDataClient`), a 5m dual-trader turn (`live-btc-trader` + `live-btc-jev`) writing fractional `NUMERIC` trades (20% target, 100% sell, Alpaca `GTC` mirror), a BTC news lane (FMP crypto + Polygon `BTC` + Monid/Firecrawl BTC queries), and a `SPY | BTC` toggle on `/live-trader`.

## Non-goals
- Phase 2 monthly autoresearch + weekly underperformance rollback check-in (tracked in `RESEARCH.md`).
- Dedicated `/live-btc` route, multi-coin expansion (ETH/SOL), or BTC shorting/margin.

## Acceptance Criteria
- WHEN `execute_portfolio_trade` runs with fractional `p_quantity` (e.g. `0.0404`), THE SYSTEM SHALL persist exact `NUMERIC(18,8)` quantities in `trades`, `portfolio_positions`, and `trade_broadcast_outbox` while keeping integer SPY trades identical.
- WHEN the BTC tape loop ticks (24/7, including weekends/holidays), THE SYSTEM SHALL fetch 60x 1m `BTC/USD` bars from Alpaca Crypto and stream them over `/api/tape/stream?ticker=BTC/USD` without gating on NYSE hours.
- WHEN the 5m BTC agent loop ticks, THE SYSTEM SHALL run both `live-btc-trader` (`auto-go`) and `live-btc-jev` (`~typesafe/jev-latest` `BUY`/`SELL`/`HOLD` classifier), mirror fills to Alpaca with `TimeInForce.GTC`, and persist ticker/owner-scoped `market_feeling` rows.
- WHEN BTC news aggregates, THE SYSTEM SHALL fetch FMP `/stable/news/crypto`, Polygon `ticker=BTC`, and BTC Monid/Firecrawl queries, dedupe, and vet through Jev into `intraday_market_news`.
- WHEN a visitor switches `/live-trader` between `SPY` and `BTC`, THE SYSTEM SHALL display that asset's 1m candlestick chart, fractional/integer holdings, trade markers, and live `auto-go` + Jev stances.

## Permitted Paths
- `db/migrations/20261226000000_fractional_crypto_and_market_feeling_ticker.sql` (explicit DDL gate)
- `packages/config/models.json`, `packages/database/database-types.ts`
- `apps/engine/anchoring/canonical.py`, `apps/engine/execution/alpaca_broker.py`, `apps/engine/execution/attestation.py`
- `apps/engine/analysis/intraday_news_aggregator.py`, `apps/engine/ingest/monid_news.py`, `apps/engine/ingest/firecrawl_news.py`
- `apps/engine/trading/intraday_tape.py`, `apps/engine/trading/intraday_portfolio.py`, `apps/engine/trading/live_intraday_agent.py`, `apps/engine/trading/live_btc_agent.py`, `apps/engine/trading/tape_stream.py`, `apps/engine/trading/runner.py`, `apps/engine/trading/daemon_loops.py` (and colocated `test_*.py`)
- `apps/web/src/routes/live-trader.tsx`, `apps/web/src/features/home/**` (and colocated `*.test.ts*`)
- `wiki/entities/live-agent-trader.md`, `wiki/entities/intraday-news.md`

## Forbidden Red-Line Paths
- `apps/engine/autoresearch/evaluator.py`, `apps/engine/local_autoresearch/single_prompt_ratchet.py`, `.github/workflows/*`, `apps/engine/agent_pre_tool_gate.py`, `.pi/extensions/finish-gate.ts`

## Verification Commands
- `cd apps/engine && ./.venv/bin/python3 -m pytest trading/ analysis/test_intraday_news*.py tests/test_monid_ingest.py -q`
- `pnpm biome check && pnpm --filter web typecheck && pnpm build:web`
- `cd apps/web && pnpm test --maxWorkers=4`
- `./.agents/skills/verify/scripts/verify.sh`
