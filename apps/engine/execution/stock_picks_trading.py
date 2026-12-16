"""Daily Stock Picker Arena system portfolios (3 UP / 3 DOWN per model track)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, time
from typing import Any
from zoneinfo import ZoneInfo

from core.config import logger
from core.db import get_db_client
from execution.picks_close import (
    is_trading_stamp,
    pair_orphaned_entries,
    persist_close,
    reconcile_flat_cash,
)
from execution.picks_entry import execute_picks_entries_impl
from execution.picks_legs import (
    LONG_BUDGET_FRACTION,
    PICKS_EXIT_ET,
    PICKS_MODEL_TRACKS,
    SESSION_CLOSE_ET,
    SESSION_OPEN_ET,
    SYS_PICKS_OWNER_PREFIX,
    SYS_PICKS_START_DATE,
    _budgets,
    _open_basket_legs,
    _picks_entry_tickers,
    _picks_open_leg_tickers,
    _price,
    _prior_open_dates,
    _split_legs,
    _write_close_legs,
    entry_stamp_time,
    exit_stamp_time,
    get_picks_portfolios_status_impl,
    picks_model_tracks,
    picks_owner_id,
    trade_timestamp,
    within_entry_window,
)
from execution.picks_mirror import _attest_legs, _mirror_long_legs_to_alpaca
from execution.session_prices import resolve_entry_prices
from execution.system_portfolios import DEFAULT_SLIPPAGE_BPS, get_or_create_system_portfolio
from trading.market_calendar import is_us_trading_day

__all__ = [
    "LONG_BUDGET_FRACTION",
    "PICKS_EXIT_ET",
    "PICKS_MODEL_TRACKS",
    "picks_model_tracks",
    "SESSION_CLOSE_ET",
    "SESSION_OPEN_ET",
    "SYS_PICKS_OWNER_PREFIX",
    "SYS_PICKS_START_DATE",
    "_attest_legs",
    "_budgets",
    "_mirror_long_legs_to_alpaca",
    "_open_basket_legs",
    "_picks_entry_tickers",
    "_picks_open_leg_tickers",
    "_price",
    "_prior_open_dates",
    "_split_legs",
    "_write_close_legs",
    "execute_picks_entries",
    "execute_picks_exits",
    "entry_stamp_time",
    "exit_stamp_time",
    "get_picks_portfolios_status",
    "picks_owner_id",
    "run_picks_trade",
    "trade_timestamp",
    "within_entry_window",
]


async def execute_picks_entries(
    session_date: str,
    price_map: dict[str, float],
    slippage_bps: float = DEFAULT_SLIPPAGE_BPS,
    dry_run: bool = False,
    get_supabase_client_fn: Callable | None = None,
    get_or_create_system_portfolio_fn: Callable | None = None,
    live_date: str | None = None,
    at: time = SESSION_OPEN_ET,
) -> dict[str, Any]:
    """Open the 3 long / 3 short legs of every basket for one session."""
    return await execute_picks_entries_impl(
        session_date=session_date,
        price_map=price_map,
        slippage_bps=slippage_bps,
        dry_run=dry_run,
        get_supabase_client_fn=get_supabase_client_fn,
        get_or_create_system_portfolio_fn=get_or_create_system_portfolio_fn,
        live_date=live_date,
        at=at,
        default_db_fn=get_db_client,
        default_portfolio_fn=get_or_create_system_portfolio,
        mirror_fn=_mirror_long_legs_to_alpaca,
        attest_fn=_attest_legs,
    )


async def execute_picks_exits(
    session_date: str,
    price_map: dict[str, float],
    slippage_bps: float = DEFAULT_SLIPPAGE_BPS,
    dry_run: bool = False,
    get_supabase_client_fn: Callable | None = None,
    get_or_create_system_portfolio_fn: Callable | None = None,
    only_entry_ids: set[str] | None = None,
    at: time = SESSION_CLOSE_ET,
) -> dict[str, Any]:
    """Close every leg stamped on or before ``session_date`` at this session's print."""
    from execution.mirror_guard import require_session

    require_session()
    if session_date < SYS_PICKS_START_DATE:
        return {"status": "skipped", "reason": f"Before start date {SYS_PICKS_START_DATE}"}

    client = (get_supabase_client_fn or get_db_client)()
    portfolio_getter = get_or_create_system_portfolio_fn or get_or_create_system_portfolio
    exit_ts = trade_timestamp(session_date, at)
    slip = slippage_bps / 10000.0
    closed: dict[str, Any] = {}
    skipped: dict[str, str] = {}

    for model_name in picks_model_tracks():
        owner_id = picks_owner_id(model_name)
        portfolio = await portfolio_getter(owner_id)
        portfolio_id = str(getattr(portfolio, "id", "") or "")
        if not portfolio_id:
            skipped[owner_id] = "portfolio unavailable"
            continue

        paired = pair_orphaned_entries(client, portfolio_id, owner_id, dry_run)
        open_trades = (
            client.table("trades")
            .select("*")
            .eq("portfolio_id", portfolio_id)
            .is_("realized_pnl", "null")
            .execute()
            .data
            or []
        )
        entries = [t for t in open_trades if t.get("signal") in ("BUY", "SHORT")]
        phantom = [t for t in entries if not is_trading_stamp(t.get("executed_at"))]
        open_entries = [
            t
            for t in entries
            if is_trading_stamp(t.get("executed_at")) and str(t.get("executed_at", ""))[:10] <= session_date[:10]
        ]
        if only_entry_ids is not None:
            open_entries = [t for t in open_entries if str(t.get("id")) in only_entry_ids]
        if not open_entries:
            if paired and not dry_run:
                state = persist_close(client, portfolio, portfolio_id, session_date, dry_run, 0.0, 0.0)
                closed[owner_id] = {
                    "portfolio_id": portfolio_id,
                    "legs": [],
                    "paired": paired,
                    "realized_pnl": 0.0,
                    "equity": round(state["session_equity"], 2),
                }
                logger.error(f"[{owner_id}] Reconciled {paired} unstamped close(s) on {session_date}.")
            elif phantom:
                dates = sorted({str(t.get("executed_at", ""))[:10] for t in phantom})
                skipped[owner_id] = f"phantom legs require void ({','.join(dates)})"
                logger.error(f"[{owner_id}] Leaving phantom leg(s) on {dates} for the void repair.")
            else:
                if not dry_run:
                    reconcile_flat_cash(client, portfolio, portfolio_id, owner_id, session_date)
                skipped[owner_id] = "flat"
            continue

        existing_exits = (
            client.table("trades")
            .select("ticker,signal")
            .eq("portfolio_id", portfolio_id)
            .eq("executed_at", exit_ts)
            .execute()
            .data
            or []
        )
        exited_tickers = {str(row["ticker"]) for row in existing_exits if row.get("signal") in ("SELL", "COVER")}
        remaining = [entry for entry in open_entries if str(entry["ticker"]) not in exited_tickers]
        if not remaining:
            skipped[owner_id] = "already exited for this session"
            continue

        unpriced = sorted({str(entry["ticker"]) for entry in remaining if _price(price_map, entry["ticker"]) <= 0})
        if unpriced:
            skipped[owner_id] = f"missing close price for {','.join(unpriced)}"
            logger.warning(f"[{owner_id}] Leaving {session_date} open: no close price for {', '.join(unpriced)}")
            continue

        legs, long_proceeds, short_pnl_total, realized_pnl_total = _write_close_legs(
            client, portfolio_id, remaining, price_map, slip, exit_ts, dry_run
        )
        if not dry_run:
            await _attest_legs(legs, owner_id, {"SELL", "COVER"}, sb=client)
        if not legs:
            skipped[owner_id] = "no close prices"
            continue

        state = persist_close(client, portfolio, portfolio_id, session_date, dry_run, long_proceeds, short_pnl_total)
        closed[owner_id] = {
            "portfolio_id": portfolio_id,
            "legs": legs,
            "realized_pnl": round(realized_pnl_total, 4),
            "equity": round(state["session_equity"], 2),
        }
        logger.info(
            f"[{owner_id}] Picks exit {session_date} (dry_run={dry_run}): equity ${state['session_equity']:,.2f}"
        )

    return {
        "status": "success" if closed else "skipped",
        "session_date": session_date,
        "dry_run": dry_run,
        "portfolios": closed,
        "skipped": skipped,
    }


async def get_picks_portfolios_status() -> dict[str, Any]:
    """Current legs, cash and equity for every sys-picks-* portfolio."""
    return await get_picks_portfolios_status_impl(get_db_client, get_or_create_system_portfolio)


async def run_picks_trade(
    action: str = "entry",
    target_date: str | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Orchestrate picks portfolio entry, exit, or status with live quotes."""
    if action == "status":
        return {"status": "success", "action": "status", "portfolios": await get_picks_portfolios_status()}

    now_et = datetime.now(ZoneInfo("America/New_York"))
    session_date = target_date or now_et.date().isoformat()
    if session_date < SYS_PICKS_START_DATE:
        return {"status": "skipped", "reason": f"Before start date {SYS_PICKS_START_DATE}"}

    if not is_us_trading_day(date.fromisoformat(session_date[:10])):
        return {"status": "skipped", "reason": f"Not a US trading day: {session_date}"}

    from execution.market_data import MarketDataManager

    client = get_db_client()
    mdm = MarketDataManager()

    if action in ("entry", "open"):
        if session_date == now_et.date().isoformat() and not within_entry_window(now_et):
            return {"status": "skipped", "reason": "Outside the 09:31-10:00 ET entry window"}
        tickers = sorted(
            set(await _picks_entry_tickers(client, session_date)) | set(await _picks_open_leg_tickers(client))
        )
        if not tickers:
            return {"status": "skipped", "reason": f"No picks to trade for {session_date}"}
        price_map, _unpriced = await resolve_entry_prices(
            tickers, session_date, client=client, today=now_et.date().isoformat()
        )
        return await execute_picks_entries(
            session_date,
            price_map,
            dry_run=dry_run,
            live_date=now_et.date().isoformat(),
            at=entry_stamp_time(now_et, session_date),
        )

    if action in ("exit", "close"):
        tickers = await _picks_open_leg_tickers(client)
        if not tickers:
            return {"status": "skipped", "reason": "No open picks legs to close"}
        quotes = await mdm.get_quotes(tickers, force_refresh=True)
        price_map = {t: float(q.price) for t, q in quotes.items() if q.price and q.price > 0}
        return await execute_picks_exits(
            session_date, price_map, dry_run=dry_run, at=exit_stamp_time(now_et, session_date)
        )

    return {"status": "error", "message": f"Unsupported action: {action}"}
