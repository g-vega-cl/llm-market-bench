"""Script to update market prices and recalculate portfolio metrics without LLM calls."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import asyncio
import math
from datetime import UTC, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from core.config import is_allowed_daily_spy_owner, is_archived_portfolio, logger
from core.db import DB_RETRIES, get_db_client, is_transient_db_error
from execution.market_data import MarketDataManager
from execution.portfolio import Portfolio
from execution.providers.base import TickerData

BENCHMARK_TICKERS = [
    "SPY",
    "QQQ",
    "GLD",
    "VGK",
    "EWJ",
    "EEM",
    "IWM",
    "DIA",
    "URTH",
    "TLT",
    "TIP",
    "UNG",
    "BTCUSD",
    "EWU",
    "EWC",
    "CPER",
]
BENCHMARK_HISTORY_DAYS = 90

MAX_PAIN_EXIT_ET = time(15, 50)
MAX_PAIN_EXIT_LEAD_MINUTES = 10

SECTOR_EXIT_ET = time(15, 25)
SECTOR_EXIT_LEAD_MINUTES = 35


def _sector_exit_deadline(now_et: datetime) -> datetime:
    """Sector exit gate: 15:25 ET, or 35 minutes before the close on an early-close day.

    The gate cannot be a clock hour. ``_is_hooks_window`` bounds this loop to the
    session close plus five minutes, so on a 13:00 half day a fixed 15:25 is
    unreachable and the Friday exit silently never runs — the cycle then stays open
    for the next Monday's entry to buy on top of (2026-11-27, day after Thanksgiving).

    ``session_bounds``, not ``session_for``: a calendar API blip must fall back to the
    offline ET edges (which know the half days) instead of the fixed 15:25 this exists
    to remove.
    """
    from trading.market_calendar import session_bounds

    if now_et.tzinfo is None:
        now_et = now_et.replace(tzinfo=ZoneInfo("America/New_York"))
    default = datetime.combine(now_et.date(), SECTOR_EXIT_ET, tzinfo=ZoneInfo("America/New_York"))
    session = session_bounds(now_et.date())
    if session is None:
        return default
    return min(default, session[1] - timedelta(minutes=SECTOR_EXIT_LEAD_MINUTES))


def _max_pain_exit_deadline(now_et: datetime) -> datetime:
    """Exit deadline: 15:50 ET, or 10 minutes before the session close on early-close days."""
    from trading.market_calendar import get_market_calendar

    if now_et.tzinfo is None:
        now_et = now_et.replace(tzinfo=ZoneInfo("America/New_York"))
    default = datetime.combine(now_et.date(), MAX_PAIN_EXIT_ET, tzinfo=ZoneInfo("America/New_York"))
    session = get_market_calendar().session_for(now_et.date())
    if session is None:
        return default
    return min(default, session[1] - timedelta(minutes=MAX_PAIN_EXIT_LEAD_MINUTES))


async def initialize_with_retry(owner: str) -> Portfolio:
    """Initialize a portfolio with retry logic for transient Supabase errors."""
    p = Portfolio(owner_id=owner)

    for attempt in range(1, DB_RETRIES + 1):
        try:
            await p.initialize()
            return p
        except Exception as exc:
            if not is_transient_db_error(exc):
                logger.error(f"initialize_portfolio({owner}) failed with non-transient error: {exc}")
                raise

            if attempt < DB_RETRIES:
                wait_time = 2 ** (attempt - 1)
                logger.warning(
                    f"initialize_portfolio({owner}) failed (attempt {attempt}/{DB_RETRIES}), "
                    f"retrying in {wait_time}s. Error: {exc}"
                )
                await asyncio.sleep(wait_time)
            else:
                logger.error(f"initialize_portfolio({owner}) failed after {DB_RETRIES} attempts: {exc}")
                raise

    return p


async def _run_picks_portfolio_hook(now_et: datetime, dry_run: bool = False) -> None:
    """Open daily stock pick legs at the open and close them before the bell.

    Entry window 09:31-10:00 ET; exit window close-3m .. close (15:57-16:00 ET on
    full days, 12:57-13:00 ET on early-close days). The exit is deliberately
    *before* the close: its legs are written with `alpaca_status='NO_MIRROR'` and only
    `drain_unattested_trades` sends their one-share receipts, and that sweep runs only
    while the session is open. A close written after the bell is a leg the venue never sees.
    A late basket is never filled on a stale open print: past 10:00 the session is skipped.
    """
    from execution.stock_picks_trading import PICKS_EXIT_ET, SESSION_CLOSE_ET, run_picks_trade
    from trading.market_calendar import session_bounds

    if now_et.tzinfo is None:
        now_et = now_et.replace(tzinfo=ZoneInfo("America/New_York"))
    if now_et.weekday() >= 5:
        return

    minutes_et = now_et.hour * 60 + now_et.minute
    session = session_bounds(now_et.date())
    if session is not None:
        close_at = session[1]
        exit_start = close_at - timedelta(minutes=3)
    else:
        close_at = datetime.combine(now_et.date(), SESSION_CLOSE_ET, tzinfo=ZoneInfo("America/New_York"))
        exit_start = datetime.combine(now_et.date(), PICKS_EXIT_ET, tzinfo=ZoneInfo("America/New_York"))

    if 571 <= minutes_et <= 600:
        logger.info("Picks entry window (09:31-10:00 ET) — opening daily stock pick legs...")
        await run_picks_trade(action="entry", dry_run=dry_run)
    elif exit_start <= now_et < close_at:
        logger.info(
            "Picks pre-close window (%s-%s ET) — closing daily stock pick legs...",
            exit_start.strftime("%H:%M"),
            close_at.strftime("%H:%M"),
        )
        await run_picks_trade(action="exit", dry_run=dry_run)


async def run_systematic_strategy_hooks(now_et: datetime, dry_run: bool = False) -> None:
    """Executes systematic strategy triggers (Sector exits, Max Pain, PEAD) based on ET market hours.

    Must run BEFORE loading portfolios so liquidated cash and cleared positions are loaded fresh.
    """
    # 1. Friday Afternoon Sector Exit Hook & Horizon Sector Exits
    try:
        if now_et >= _sector_exit_deadline(now_et):
            if now_et.weekday() == 4:
                logger.info(
                    "Friday afternoon detected in price update — Checking systematic weekly sector portfolio exit..."
                )
                from execution.sector_trading import run_sector_trade

                await run_sector_trade(action="exit", dry_run=dry_run)
            elif now_et.weekday() in (0, 1, 2, 3):
                from execution.sector_horizon_trading import execute_horizon_sector_exits

                await execute_horizon_sector_exits(today_str=now_et.date().isoformat(), price_map={})
    except Exception:
        logger.exception("Sector exit hook in update_prices failed")

    # 2. Options Max Pain Pinning (sys-max-pain)
    try:
        from tasks.max_pain_task import run_max_pain_task

        exit_deadline = _max_pain_exit_deadline(now_et)
        if now_et >= exit_deadline:
            logger.info(f"Max Pain exit deadline reached ({exit_deadline:%H:%M} ET) — Executing liquidation pass...")
            await run_max_pain_task(action="exit", dry_run=dry_run)
        elif 9 <= now_et.hour < 16:
            logger.info("Intraday trading window — Running Max Pain evaluation/entry...")
            await run_max_pain_task(action="entry", dry_run=dry_run)
    except Exception:
        logger.exception("Max Pain strategy hook in update_prices failed")

    # 3. Systematic PEAD Drift (sys-pead-drift)
    try:
        from execution.pead_drift import pead_rebalance_window_open
        from tasks.pead_drift_task import run_pead_drift_task

        # Run morning rebalance check between 9:35 AM and 10:35 AM ET
        if pead_rebalance_window_open(now_et):
            logger.info("Morning open window — Running PEAD drift evaluation and rebalance...")
            await run_pead_drift_task(dry_run=dry_run)
    except Exception:
        logger.exception("PEAD drift strategy hook in update_prices failed")

    # 4. Contrarian Options Sentiment Fader (sys-sentiment-fader)
    try:
        from tasks.sentiment_fader_task import run_sentiment_fader_task

        # Run intraday during market hours (9:35 AM - 15:45 ET)
        if (now_et.hour == 9 and now_et.minute >= 35) or (10 <= now_et.hour < 16):
            logger.info("Market hours — Running sentiment fader evaluation and rebalance...")
            await run_sentiment_fader_task(dry_run=dry_run)
    except Exception:
        logger.exception("Sentiment fader strategy hook in update_prices failed")

    # 5. Daily Stock Picker Arena portfolios (sys-picks-*)
    try:
        await _run_picks_portfolio_hook(now_et, dry_run)
    except Exception:
        logger.exception("Daily picks portfolio hook in update_prices failed")

    # 6. Mechanical ETF Allocation Books (sys-trend-tsm, sys-sector-mom-volscaled, sys-factor-core)
    try:
        from tasks.allocation_books_task import allocation_rebalance_window_open, run_allocation_books_task

        if allocation_rebalance_window_open(now_et):
            logger.info("Morning rebalance window — Running allocation books evaluation...")
            await run_allocation_books_task(dry_run=dry_run)
    except Exception:
        logger.exception("Allocation books hook in update_prices failed")


def _is_active_portfolio_owner(owner: str | None) -> bool:
    """Archived and unapproved sys-daily-spy* books are never marked or captured."""
    return not is_archived_portfolio(owner) and (
        not str(owner).startswith("sys-daily-spy") or is_allowed_daily_spy_owner(owner)
    )


async def _fetch_portfolio_owners(sb_client: Any) -> list[str]:
    def fetch_portfolios():
        return sb_client.table("portfolios").select("owner_id").execute()

    for attempt in range(1, DB_RETRIES + 1):
        try:
            port_res = fetch_portfolios()
            owners = [p["owner_id"] for p in port_res.data] if port_res.data else []
            return [owner for owner in owners if _is_active_portfolio_owner(owner)]
        except Exception as exc:
            if not is_transient_db_error(exc):
                logger.error(f"fetch_portfolios failed with non-transient error: {exc}")
                raise
            if attempt < DB_RETRIES:
                wait_time = 2 ** (attempt - 1)
                logger.warning(
                    f"fetch_portfolios failed (attempt {attempt}/{DB_RETRIES}), retrying in {wait_time}s. Error: {exc}"
                )
                await asyncio.sleep(wait_time)
            else:
                logger.error(f"Failed to fetch portfolios after {DB_RETRIES} attempts: {exc}")
                return []
    return []


async def _collect_portfolios_and_tickers(
    owners: list[str],
    sb_client: Any,
) -> tuple[list[Any], set[str], dict[str, list[dict]]]:
    all_tickers = set()
    portfolios_to_update = []
    open_shorts_by_portfolio: dict[str, list[dict]] = {}

    for owner in owners:
        try:
            p = await initialize_with_retry(owner)
            all_tickers.update(p.positions.keys())
            if owner and p.id:
                from execution.system_shorts import query_open_short_rows, supports_system_shorts

                if supports_system_shorts(owner):
                    try:
                        shorts = query_open_short_rows(sb_client, p.id)
                        if shorts:
                            open_shorts_by_portfolio[str(p.id)] = shorts
                            all_tickers.update(str(s["ticker"]).upper() for s in shorts if s.get("ticker"))
                    except Exception as ex:
                        logger.warning(f"Could not load open shorts for {owner}: {ex}")
            portfolios_to_update.append(p)
        except Exception as e:
            logger.error(f"Failed to initialize portfolio {owner}: {e}")
            continue
    return portfolios_to_update, all_tickers, open_shorts_by_portfolio


async def _update_portfolio_metrics(
    portfolios: list[Any],
    price_map: dict[str, float],
    open_shorts_by_portfolio: dict[str, list[dict]],
    capture_open: bool = False,
) -> int:
    updated_count = 0
    for p in portfolios:
        try:
            logger.info(f"Recalculating metrics for portfolio: {p.owner_id}")
            p.calculate_reg_t_metrics(price_map)

            if p.id and str(p.id) in open_shorts_by_portfolio:
                from execution.system_shorts import apply_open_shorts_to_metrics

                apply_open_shorts_to_metrics(p, open_shorts_by_portfolio[str(p.id)], price_map)

            await p.save_metrics()
            await p.record_performance_snapshot(price_map)
            if capture_open:
                await p.record_open_equity_snapshot()
            updated_count += 1
            logger.info(f"Successfully updated {p.owner_id}.")
        except Exception as e:
            logger.error(f"Error updating portfolio {p.owner_id}: {e}")
    return updated_count


async def refresh_portfolio_marks(sb_client: Any, mdm: MarketDataManager, capture_open: bool = False) -> int:
    """Re-quote every active portfolio and persist its metrics and daily snapshot.

    Archived owners are excluded upstream by ``_fetch_portfolio_owners``, so their
    equity, timestamp and ``portfolio_performance`` rows stay frozen at the last
    value written before retirement. ``capture_open`` additionally records the
    session-open equity, write-once, for portfolios whose row still lacks it.
    """
    owners = await _fetch_portfolio_owners(sb_client)
    if not owners:
        logger.warning("No portfolios found to update.")
        return 0

    logger.info(f"Found {len(owners)} portfolios to update.")
    portfolios_to_update, all_tickers, open_shorts = await _collect_portfolios_and_tickers(owners, sb_client)
    logger.info(f"Identified {len(all_tickers)} unique tickers: {all_tickers}")

    logger.info(f"Fetching fresh quotes for {len(all_tickers)} tickers in batch...")
    prices = await mdm.get_quotes(list(all_tickers), force_refresh=True)
    price_map = {t: data.price for t, data in prices.items()}

    for ticker in all_tickers:
        if ticker in price_map:
            logger.info(f"Updated price for {ticker}: ${price_map[ticker]:.2f}")
        else:
            logger.warning(f"Could not fetch price for {ticker}. Using fallback if available.")

    updated_count = await _update_portfolio_metrics(
        portfolios_to_update, price_map, open_shorts, capture_open=capture_open
    )
    logger.info(f"Price update complete. Updated {updated_count} portfolios.")
    return updated_count


async def capture_open_equity(sb_client: Any, mdm: MarketDataManager) -> int:
    """Persist every active portfolio's session-open equity once for today.

    A cheap read-only check runs first: once every active portfolio has a non-null
    ``open_equity`` for today, the 30-second open-snapshot loop stops quoting.
    """
    today = datetime.now(ZoneInfo("America/New_York")).date().isoformat()
    rows = sb_client.table("portfolios").select("id, owner_id").execute().data or []
    active_ids = [row["id"] for row in rows if row.get("id") and _is_active_portfolio_owner(row.get("owner_id"))]
    if not active_ids:
        return 0

    captured = {
        row["portfolio_id"]
        for row in (
            sb_client.table("portfolio_performance")
            .select("portfolio_id, open_equity")
            .eq("date", today)
            .in_("portfolio_id", active_ids)
            .execute()
            .data
            or []
        )
        if row.get("open_equity") is not None
    }
    if set(active_ids) <= captured:
        return 0

    return await refresh_portfolio_marks(sb_client, mdm, capture_open=True)


async def update_prices(dry_run: bool = False):
    """Refresh market data and portfolio state.

    Strategy execution (max pain, PEAD, sentiment fader, sector exits) is NOT run here:
    the live-spy-trader daemon on the MiniPC is the single owner of time-gated strategy
    hooks. This entry point only refreshes quotes, marks, and benchmark history.
    """
    logger.info("Starting Price Update Script (No LLM)...")

    sb_client = get_db_client()
    mdm = MarketDataManager()

    if not await mdm.is_market_open():
        logger.info("Market is currently CLOSED. Skipping price update to save resources.")
        return

    await refresh_portfolio_marks(sb_client, mdm)
    await fetch_benchmark_history(mdm)


def compute_ticker_macro_metrics(
    ticker: str,
    history: list[dict],
    live_ticker_data: TickerData | None = None,
    today_date_str: str | None = None,
) -> dict | None:
    """Compute rolling volatility, today's price, percentage change, and regime flag for a ticker."""
    if not history or len(history) < 2:
        return None

    if today_date_str is None:
        today_date_str = datetime.now(UTC).strftime("%Y-%m-%d")

    # History is ordered descending (newest first)
    history_0_date = str(history[0].get("fetched_at", ""))[:10]

    # Prioritize live quote if available
    if live_ticker_data and live_ticker_data.price > 0:
        today_px = float(live_ticker_data.price)
        if history_0_date == today_date_str:
            yesterday_close = (
                float(history[1]["price"])
                if len(history) > 1
                else (
                    float(live_ticker_data.previous_close)
                    if live_ticker_data.previous_close and live_ticker_data.previous_close > 0
                    else float(history[0]["price"])
                )
            )
        else:
            yesterday_close = (
                float(live_ticker_data.previous_close)
                if live_ticker_data.previous_close and live_ticker_data.previous_close > 0
                else float(history[0]["price"])
            )
        fetched_at = datetime.now(UTC).isoformat()
        if live_ticker_data.change_pct is not None:
            today_pct_change = float(live_ticker_data.change_pct)
        else:
            today_pct_change = (today_px - yesterday_close) / yesterday_close * 100 if yesterday_close > 0 else 0.0
    else:
        # Fallback to historical EOD bar
        today_px = float(history[0]["price"])
        yesterday_close = float(history[1]["price"]) if len(history) > 1 else today_px
        today_pct_change = (today_px - yesterday_close) / yesterday_close * 100 if yesterday_close > 0 else 0.0

        hist_fetched = str(history[0].get("fetched_at", ""))
        is_midnight = "00:00:00" in hist_fetched or len(hist_fetched) <= 10
        fetched_at = datetime.now(UTC).isoformat() if is_midnight else hist_fetched

    # Calculate returns and 30-day volatility metrics
    history_30 = history[:30]
    returns = []
    for i in range(len(history_30) - 1):
        prev = float(history_30[i + 1]["price"])
        curr = float(history_30[i]["price"])
        if prev > 0:
            returns.append((curr - prev) / prev)

    stdev_pct = 0.0
    regime_flag = "Normal"
    if len(returns) > 2:
        mean_return = sum(returns) / len(returns)
        variance = sum((r - mean_return) ** 2 for r in returns) / (len(returns) - 1)
        stdev_pct = math.sqrt(variance) * 100

        # Match exact logic for high/unusual/normal regime flags
        if abs(today_pct_change) > (2.0 * stdev_pct):
            regime_flag = "⚠️ HIGHLY UNUSUAL"
        elif abs(today_pct_change) > (1.5 * stdev_pct):
            regime_flag = "❗ UNUSUAL"

    return {
        "ticker": ticker,
        "price": today_px,
        "fetched_at": fetched_at,
        "today_pct_change": today_pct_change,
        "stdev_pct": stdev_pct,
        "regime_flag": regime_flag,
    }


async def fetch_benchmark_history(mdm: MarketDataManager):
    """Fetch 90-day history for benchmark tickers and macro tickers, and store in price_history table."""
    from core.macro_tracker import MACRO_TICKERS

    # Flatten all macro tickers
    macro_tickers = set()
    for _category, items in MACRO_TICKERS.items():
        macro_tickers.update(items.keys())

    # Union of benchmark options and macro indicators
    all_sync_tickers = sorted(list(set(BENCHMARK_TICKERS).union(macro_tickers)))

    logger.info(
        f"Fetching {BENCHMARK_HISTORY_DAYS}-day history for {len(all_sync_tickers)} sync tickers (benchmarks + macro)..."
    )

    # Fetch live quotes in batch for all sync tickers
    live_quotes = {}
    if mdm.provider:
        try:
            live_quotes = await mdm.provider.get_ticker_data_batch(all_sync_tickers)
        except Exception as e:
            logger.warning(f"Failed to fetch live quotes batch for sync tickers: {e}")

    success_count = 0
    for ticker in all_sync_tickers:
        try:
            history = await mdm.get_history(ticker, days=BENCHMARK_HISTORY_DAYS, force_refresh=True)
            if history and len(history) >= 30:
                logger.info(f"Stored {len(history)} price points for ticker {ticker}")
                success_count += 1

                live_data = live_quotes.get(ticker)
                metrics = compute_ticker_macro_metrics(
                    ticker=ticker,
                    history=history,
                    live_ticker_data=live_data,
                )

                if not metrics:
                    continue

                # Keep existing market_cap if present in database cache
                try:
                    res_mcap = mdm.client.table("market_data_cache").select("market_cap").eq("ticker", ticker).execute()
                    market_cap = res_mcap.data[0]["market_cap"] if res_mcap.data else 0
                except Exception:
                    market_cap = 0

                # Upsert pre-calculated metrics to market_data_cache
                cache_payload = {
                    "ticker": ticker,
                    "price": metrics["price"],
                    "market_cap": market_cap,
                    "fetched_at": metrics["fetched_at"],
                    "today_pct_change": metrics["today_pct_change"],
                    "stdev_pct": metrics["stdev_pct"],
                    "regime_flag": metrics["regime_flag"],
                }
                mdm.client.table("market_data_cache").upsert(cache_payload).execute()
                logger.info(
                    f"Pre-calculated metrics saved for {ticker}: {metrics['today_pct_change']:+.2f}%, {metrics['stdev_pct']:.2f}% stdev, {metrics['regime_flag']}"
                )
            else:
                logger.warning(f"Insufficient data for ticker {ticker}: {len(history) if history else 0} points")
        except Exception as e:
            logger.error(f"Failed to fetch ticker {ticker}: {e}")

    logger.info(
        f"Ticker history update complete. Updated {success_count}/{len(all_sync_tickers)} tickers and saved pre-calculated stats."
    )


if __name__ == "__main__":
    asyncio.run(update_prices())
