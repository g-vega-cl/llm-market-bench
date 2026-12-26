# Live Bitcoin Trader — Research & Measurement Notes (2026-12-25)

## Live API Probes (Verified 2026-12-26 03:01–03:15 UTC)

| Feed / Endpoint | Result | Notes |
| --- | --- | --- |
| Alpaca `CryptoHistoricalDataClient` (`BTC/USD`, 1m bars) | **OK (193ms)** | Returned 60 live 1m bars (`latest c=49337.585`, 24/7). No key required for data. |
| Alpaca `TradingClient.get_asset("BTC/USD")` (paper) | **OK (222ms)** | `ACTIVE`, `tradable=True`, `fractionable=True`, `min_order_size=2.0194e-05` (~\$1), `min_trade_increment=1e-09`. Crypto market orders require `TimeInForce.GTC` or `IOC` (not `DAY`). |
| FMP `/stable/quote?symbol=BTCUSD` | **HTTP 200 (205ms)** | Real-time spot (\$49,522.14), `1hour` (200), `eod` (200). `1min` and `batch-crypto-quotes` return `402`. |
| FMP `/stable/news/crypto?symbols=BTCUSD` | **HTTP 200 (1151ms)** | 5 BTC-specific articles returned. `/stable/news/crypto-latest` also `200`. |
| Polygon `/v2/reference/news?ticker=BTC` | **HTTP 200 (33ms)** | 5 BTC articles returned (`ticker=X:BTCUSD` returned `0` — use `ticker=BTC`). |
| Alpaca Benzinga News (`BTCUSD` / `BTC/USD`) | **HTTP 200 (45ms)** | `0` articles (same symbol-tag sparsity as `SPY`). |
| Massive `/v2/aggs/ticker/X:BTCUSD/prev` | **HTTP 200 (94ms)** | Previous UTC day close only; `/v2/snapshot/.../X:BTCUSD` returns `403`. |

## Prior Art Cited (QMD Wiki & Code)

- `wiki/entities/live-agent-trader.md`: 10s tape poller + 5m autonomous turn + SSE broadcaster (`TapeBroadcaster`, port 8090) + `intraday_portfolio.py` 20% target sizing + `/live-trader` CSR island.
- `wiki/entities/intraday-news.md`: Multi-source aggregator (`intraday_news_aggregator.py`), Jev relevance sieve (`persist_intraday_news`), Monid `$0` lane (`monid_news.py`), Firecrawl lane (`firecrawl_news.py`).
- `wiki/concepts/jev-decisions-model.md`: OpenRouter Decisions API (`POST https://openrouter.ai/api/alpha/decisions`, `~typesafe/jev-latest`, `Choice` primitive with calibrated probabilities, zero output token charge).

## Database Schema & DDL Audit

1. **Fractional Quantity Migration (`INTEGER` -> `NUMERIC(18, 8)`)**:
   - `public.trades.quantity`: currently `INTEGER NOT NULL` (`20260119000000_create_trades_table.sql`).
   - `public.portfolio_positions.quantity`: currently `INT NOT NULL` (`20260117000000_create_investor_portfolios_tables.sql`).
   - `public.trade_broadcast_outbox.quantity`: currently `INTEGER` (`20261205120000_create_trade_broadcast_outbox.sql`), populated by `enqueue_trade_broadcasts` trigger from `NEW.quantity`.
   - `public.execute_portfolio_trade(...)`: currently takes `p_quantity INTEGER` (`20261219140000_trade_reasoning_snapshot.sql`). Must drop old `INTEGER` overload and recreate with `p_quantity NUMERIC`, `v_pos_qty NUMERIC`, `v_exec_qty NUMERIC`, `v_new_pos_qty NUMERIC`, preserving idempotency, locking, and `service_role`-only grants.
   - **Dependent view**: `public.position_pnl` (`20260127180000_fix_security_warnings.sql`) references `p.quantity` — must `DROP VIEW` before altering `portfolio_positions.quantity` and recreate identically with `security_invoker = true` + `GRANT SELECT`.
   - **On-chain anchor invariant**: `public.ledger_anchor_items.quantity` (`20261214000000_onchain_ledger_anchors.sql`) is already `NUMERIC NOT NULL` and formats via `FM999999999999990.99999999` trimming trailing zeros — existing integer SPY trade hashes remain byte-for-byte identical.
   - **Daily session / short RPCs**: `open_daily_session_leg`, `close_daily_session_leg`, `open_system_short`, `close_system_short` stay `INTEGER` (SPY/equity-only, no change needed).
2. **`public.market_feeling` Scoping**:
   - Add `ticker TEXT NOT NULL DEFAULT 'SPY'` and `owner_id TEXT NOT NULL DEFAULT 'live-spy-trader'` with index `(ticker, owner_id, created_at DESC)`.
   - Existing rows backfill via column defaults (`SPY` / `live-spy-trader`); existing SPY readers filter `.eq("ticker", "SPY")` (or default `SPY`).
3. **Portfolio Registration & Anchoring**:
   - Register `live-btc-trader` (`auto-go`) and `live-btc-jev` (`~typesafe/jev-latest`) in `packages/config/models.json` and `ACTIVE_LLM_ANCHOR_OWNERS` (`apps/engine/anchoring/canonical.py`).
   - `trades.reasoning_source` already allows `'live_intraday'`.

## Jev Intraday BTC Contract (`live-btc-jev`)

- Uses OpenRouter Decisions API (`https://openrouter.ai/api/alpha/decisions`) with `JEV_MODEL` (`~typesafe/jev-latest`).
- `state`: `{ticker: "BTC/USD", tape_snapshot, portfolio_state, news_headlines, grounding_summary}`.
- `questions.action`: `type: "choice"`, choices `["BUY", "SELL", "HOLD"]`, criteria describing momentum/trend/catalyst entry (`BUY`), reversal/risk-off exit (`SELL`), and chop/already-positioned (`HOLD`).
- Returns deterministic structured decision (`action`, `conviction` = calibrated probability * 100, `thought` formatted from top probabilities e.g. `Jev classification: BUY (74% BUY / 19% HOLD / 7% SELL)`).

## Phase 2 Design Note (Out of Phase 1 Scope): Monthly Autoresearch + Weekly Circuit Breaker

- **Monthly mutation cadence**: Once per calendar month (after ≥30 days of live BTC turns), mutate `live-btc-jev` classification criteria (`LIVE_BTC_JEV_CRITERIA`) and `live-btc-trader` strategy prompt (`LIVE_BTC_TRADER_PROMPT`) stored in `prompt_experiments`, gated on out-of-sample risk-adjusted return / Sharpe + drawdown.
- **Weekly check-in (circuit breaker)**: Runs every 7 days; compares active variant's trailing 7-day return & win-rate against the prior baseline/champion and BTC buy-and-hold. If active variant is significantly worse (e.g., drawdown breach or Sharpe/return delta below threshold over ≥N executed trades), automatically rolls back `prompt_experiments` to the previous baseline/champion without waiting for month-end and logs an autoresearch memory.
