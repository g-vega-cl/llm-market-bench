#!/usr/bin/env python3
"""
Mark-to-Market Loop

Fetches fresh quotes for every ticker held by active portfolios every 5 minutes
during regular US market hours and rewrites each portfolio's mark-to-market
equity. Live quotes land in market_data_cache through MarketDataManager;
price_history stays reserved for daily EOD bars.

Run as a long-lived process (systemd service or container) on the MiniPC.
"""

import asyncio
import datetime
import logging
import signal
import sys
from datetime import UTC

from core.config import is_allowed_daily_spy_owner, is_archived_portfolio
from execution.market_data import MarketDataManager

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
log = logging.getLogger("mtm_loop")

# Loop interval
LOOP_INTERVAL_SECONDS = 300  # 5 minutes

# Graceful shutdown
shutdown_requested = False


def signal_handler(signum, frame):
    global shutdown_requested
    log.info(f"Received signal {signum}, initiating graceful shutdown...")
    shutdown_requested = True


signal.signal(signal.SIGTERM, signal_handler)
signal.signal(signal.SIGINT, signal_handler)


async def get_active_portfolios(client) -> list[dict]:
    """Return portfolios eligible for marking: archived and unapproved daily SPY rows excluded."""
    try:
        response = client.table("portfolios").select("id, owner_id, cash_balance").execute()
        active = []
        for portfolio in response.data or []:
            owner = portfolio.get("owner_id")
            if is_archived_portfolio(owner):
                continue
            if str(owner or "").startswith("sys-daily-spy") and not is_allowed_daily_spy_owner(owner):
                continue
            active.append(portfolio)
        return active
    except Exception as e:
        log.error(f"Failed to fetch active portfolios: {e}")
        return []


async def get_all_portfolio_tickers(client, portfolio_ids: set[str] | None = None) -> list[str]:
    """Get unique tickers held by the given portfolios (all portfolios when ids are omitted)."""
    try:
        response = client.table("portfolio_positions").select("portfolio_id, ticker").execute()
        rows = response.data or []
        shorts = _open_short_rows(client, portfolio_ids)
        tickers = sorted(
            {
                row["ticker"].upper()
                for row in [*rows, *shorts]
                if row.get("ticker") and (portfolio_ids is None or row.get("portfolio_id") in portfolio_ids)
            }
        )
        log.info(f"Found {len(tickers)} unique tickers across active portfolios")
        return tickers
    except Exception as e:
        log.error(f"Failed to fetch portfolio tickers: {e}")
        return []


def _open_short_rows(client, portfolio_ids: set[str] | None = None) -> list[dict]:
    """Open SHORT legs from the trades ledger; the positions table is long-only."""
    try:
        response = (
            client.table("trades")
            .select("portfolio_id, ticker, quantity, price")
            .eq("signal", "SHORT")
            .is_("realized_pnl", "null")
            .execute()
        )
        rows = response.data or []
    except Exception as e:
        log.error(f"Failed to fetch open SHORT legs: {e}")
        return []
    if portfolio_ids is None:
        return rows
    return [row for row in rows if row.get("portfolio_id") in portfolio_ids]


async def fetch_quotes(market_data: MarketDataManager, tickers: list[str]) -> dict[str, float]:
    """Fetch fresh quotes for all tickers with the cache bypassed."""
    if not tickers:
        return {}

    log.info(f"Fetching fresh quotes for {len(tickers)} tickers...")
    try:
        quotes = await market_data.get_quotes(tickers, force_refresh=True)

        if not quotes:
            log.warning("No quotes returned from provider")
            return {}

        successful = [t for t, q in quotes.items() if q and q.exists and q.price > 0]
        failed = [t for t in tickers if t not in successful]

        for ticker in successful:
            q = quotes[ticker]
            log.info(f"  {ticker}: ${q.price:.2f} (market cap: ${q.market_cap / 1e9:.2f}B)")

        if failed:
            log.warning(f"Failed to fetch: {', '.join(failed)}")

        return {t: quotes[t].price for t in successful}

    except Exception as e:
        log.error(f"Error fetching quotes: {e}")
        return {}


async def update_portfolio_mtm(client, prices: dict[str, float], portfolios: list[dict] | None = None) -> None:
    """Update total_equity (and cash-only buying power) with mark-to-market values."""
    if not prices:
        return

    try:
        active_portfolios = portfolios if portfolios is not None else await get_active_portfolios(client)
        if not active_portfolios:
            return

        positions_resp = (
            client.table("portfolio_positions").select("portfolio_id, ticker, quantity, average_cost_basis").execute()
        )

        positions_by_portfolio = {}
        for pos in positions_resp.data or []:
            pid = pos["portfolio_id"]
            positions_by_portfolio.setdefault(pid, []).append(pos)

        open_shorts = _open_short_rows(client)
        shorts_by_portfolio = {}
        for short in open_shorts:
            pid = short["portfolio_id"]
            shorts_by_portfolio.setdefault(pid, []).append(short)

        for portfolio in active_portfolios:
            pid = portfolio["id"]
            cash = float(portfolio.get("cash_balance") or 0)

            mtm_positions = 0.0
            for pos in positions_by_portfolio.get(pid, []):
                ticker = pos["ticker"].upper()
                qty = pos["quantity"]
                if ticker in prices:
                    mtm_positions += qty * prices[ticker]
                else:
                    mtm_positions += qty * float(pos["average_cost_basis"])
            for short in shorts_by_portfolio.get(pid, []):
                # Open SHORT legs live in the trades ledger (portfolio_positions is long-only):
                # add only their unrealized P&L, not a second position value.
                ticker = str(short["ticker"]).upper()
                qty = int(short["quantity"])
                entry_px = float(short["price"])
                mark_px = prices.get(ticker, entry_px)
                mtm_positions += (entry_px - mark_px) * qty

            cash_only = max(0.0, cash)
            client.table("portfolios").update(
                {
                    "total_equity": cash + mtm_positions,
                    "buying_power": cash_only,
                    "excess_liquidity": cash_only,
                    "last_updated_at": datetime.datetime.now(UTC).isoformat(),
                }
            ).eq("id", pid).execute()

        log.info(f"Updated MTM equity for {len(active_portfolios)} portfolios")

    except Exception as e:
        log.error(f"Failed to update portfolio MTM: {e}")


async def run_mtm_cycle(market_data: MarketDataManager, client) -> None:
    """Run one MTM cycle."""
    cycle_start = datetime.datetime.now(UTC)
    log.info(f"=== MTM Cycle Starting at {cycle_start.isoformat()} ===")

    portfolios = await get_active_portfolios(client)
    if not portfolios:
        log.warning("No active portfolios found, skipping cycle")
        return

    portfolio_ids = {p["id"] for p in portfolios if p.get("id")}
    tickers = await get_all_portfolio_tickers(client, portfolio_ids)
    if not tickers:
        log.warning("No tickers found in portfolio positions, skipping cycle")
        return

    prices = await fetch_quotes(market_data, tickers)

    if prices:
        await update_portfolio_mtm(client, prices, portfolios)

    cycle_duration = (datetime.datetime.now(UTC) - cycle_start).total_seconds()
    log.info(f"=== MTM Cycle Complete in {cycle_duration:.1f}s ===")


async def main():
    """Main MTM loop entry point."""
    log.info("=" * 60)
    log.info("Starting Mark-to-Market Loop")
    log.info(f"Interval: {LOOP_INTERVAL_SECONDS}s (5 minutes)")
    log.info("Market gate: MarketDataManager.is_market_open() (exchange calendar)")
    log.info("=" * 60)

    market_data = MarketDataManager()
    client = market_data.client

    if not await market_data.is_market_open():
        log.info("Outside market hours at startup. Will wait for market open.")
    else:
        log.info("Currently in market hours. Starting immediately.")

    cycle_count = 0

    while not shutdown_requested:
        try:
            if await market_data.is_market_open():
                cycle_count += 1
                log.info(f"--- Cycle #{cycle_count} ---")
                await run_mtm_cycle(market_data, client)
            else:
                if cycle_count == 0 or cycle_count % 12 == 0:
                    log.info("Outside market hours. Sleeping...")

        except Exception as e:
            log.exception(f"Unexpected error in MTM loop: {e}")

        for _ in range(LOOP_INTERVAL_SECONDS):
            if shutdown_requested:
                break
            await asyncio.sleep(1)

    log.info("MTM Loop shutting down gracefully")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        log.info("Interrupted by user")
    except Exception as e:
        log.exception(f"Fatal error: {e}")
        sys.exit(1)
