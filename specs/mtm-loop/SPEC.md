# Mark-to-Market Holdings Quote Loop

## Objective
Keep active portfolio marks current between scheduled pipeline runs: every 5 minutes during US market hours, fetch fresh quotes for tickers held by active portfolios and rewrite their mark-to-market equity so portfolio surfaces do not show stale end-of-day equity during the session.

## Simplest Acceptable Version
1. `apps/engine/execution/mtm_loop.py`: long-lived `asyncio` loop (300 s interval) gated by `MarketDataManager.is_market_open()` (exchange calendar); select active portfolios (`is_archived_portfolio` and unapproved `sys-daily-spy*` excluded), collect unique tickers from their `portfolio_positions`, force-refresh quotes through `MarketDataManager.get_quotes(..., force_refresh=True)`, and recompute `total_equity` from `cash_balance` plus marked positions (average-cost fallback) while keeping `buying_power` and `excess_liquidity` cash-only (`max(0, cash)`). Live quotes stay in `market_data_cache`; `price_history` is not written.
2. `docker/archive/docker-compose.secondary.yml`: add the `mtm-loop` service built from `docker/archive/Dockerfile.trader`, running `python3 -m execution.mtm_loop` with `ARCHIVE_DB_URL=http://archive-proxy:80`, a 512M memory limit, and a cmdline healthcheck.
3. `docker/archive/deploy_secondary.sh`: include `mtm-loop` in the build/up service lists and probe container health after deploy.

## Non-goals
- No `portfolio_performance` snapshot writes, no short-leg valuation (shorts live in `trades`), no dedicated intraday price-history store, no web or RPC changes.

## Acceptance Criteria
- WHEN the market is open per the exchange calendar, THE SYSTEM SHALL fetch quotes for every distinct ticker held by active portfolios with cache bypass and SHALL update each active portfolio's `total_equity` to `cash_balance + Σ(quantity × price)`, substituting `average_cost_basis` for any ticker missing from the quote map.
- WHEN a portfolio is archived or is an unapproved `sys-daily-spy*` owner, THE SYSTEM SHALL skip it and SHALL NOT fetch its tickers or write to its row.
- WHEN a portfolio's cash balance is negative, THE SYSTEM SHALL persist `buying_power = excess_liquidity = 0`; otherwise both equal `cash_balance` (cash-only architecture).
- WHEN the loop runs, THE SYSTEM SHALL NOT insert 5-minute ticks into `price_history` (reserved for daily EOD OHLCV bars).
- WHEN the loop is outside market hours, THE SYSTEM SHALL skip cycles until the next in-hours tick and SHALL shut down on SIGTERM/SIGINT within the 1-second sleep tick.
- WHEN `deploy_secondary.sh` runs, THE SYSTEM SHALL rebuild and start `mtm-loop` and exit non-zero if `market-bench-mtm-loop` is not healthy and running.

## Permitted Paths
- `specs/mtm-loop/SPEC.md`
- `apps/engine/execution/mtm_loop.py`, `apps/engine/execution/test_mtm_loop.py`
- `docker/archive/docker-compose.secondary.yml`, `docker/archive/deploy_secondary.sh`
- `wiki/entities/mtm-loop.md`, `wiki/entities/operator-runbook.md`, `wiki/index.md`

## Verification & Deploy
- Engine: `./.agents/skills/verify/scripts/verify.sh --engine` (module import + existing suites); live health via `ssh cv-minipc@minipc docker inspect market-bench-mtm-loop` and `docker logs market-bench-mtm-loop`.
- Deploy: `./docker/archive/deploy_secondary.sh cv-minipc@minipc` (container `market-bench-mtm-loop`).
