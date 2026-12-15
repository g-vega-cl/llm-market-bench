---
tags: [execution, market-data, portfolio, mtm, miniPC]
category: entity
---

# Mark-to-Market Loop

`apps/engine/execution/mtm_loop.py` is a long-lived MiniPC process that refreshes quotes for every ticker held by active portfolios and marks those portfolios to market during regular US equity market hours.

## Cycle

- **Cadence and gate**: `LOOP_INTERVAL_SECONDS = 300` (5 minutes). The market gate is `MarketDataManager.is_market_open()`, which delegates to `apps/engine/trading/market_calendar.py` (Alpaca clock with holidays and early closes; weekday/time fallback when no client is configured). Outside market hours the loop sleeps without fetching.
- **Scope**: `get_active_portfolios()` skips archived owners (`is_archived_portfolio`) and unapproved `sys-daily-spy*` rows (same filter as `refresh_portfolio_marks` in `apps/engine/scripts/update_prices.py`). `get_all_portfolio_tickers()` then reads `portfolio_positions` for those portfolio ids only, upper-cases the tickers, and returns the sorted unique set. Short legs tracked in `trades` are not sampled.
- **Quotes**: `fetch_quotes()` calls `MarketDataManager.get_quotes(tickers, force_refresh=True)`, bypassing the 300s quote cache; successful quotes land in `market_data_cache` through the market-data manager. The loop deliberately does not write `price_history`, which stays reserved for daily EOD OHLCV bars (intraday rows would corrupt technical indicators, SPY return metrics, and the trade-price audit).
- **Valuation**: `update_portfolio_mtm()` loops the active portfolios, sums `quantity * live price` over `portfolio_positions` (falling back to `average_cost_basis` for tickers with no quote), and writes `total_equity`, cash-only `buying_power` and `excess_liquidity` (`max(0, cash_balance)`), plus `last_updated_at`. It does not insert `portfolio_performance` rows.
- **Shutdown**: SIGTERM/SIGINT set `shutdown_requested`; the 1-second sleep loop exits and `main()` logs a graceful shutdown.

## Deployment

- `docker/archive/docker-compose.secondary.yml` defines the `mtm-loop` service: built from `docker/archive/Dockerfile.trader`, container `market-bench-mtm-loop`, `command: ["python3", "-m", "execution.mtm_loop"]`, `ARCHIVE_DB_URL: http://archive-proxy:80`, a 512M memory limit, and a healthcheck that checks `/proc/1/cmdline` for `execution.mtm_loop`.
- `docker/archive/deploy_secondary.sh` lists `mtm-loop` in `BUILD_SERVICES` and `UP_SERVICES` and fails the deploy unless `market-bench-mtm-loop` reaches `healthy` and stays `running`.

## Related

- [[entities/market-data]] — quote cache and daily bars the loop calls
- [[concepts/portfolio-metrics-initialization]] — `total_equity` and cash-only `buying_power` definitions the loop preserves
- [[concepts/system-portfolios]] — long vs short ledger storage
- [[entities/operator-runbook]] — MiniPC container inventory
