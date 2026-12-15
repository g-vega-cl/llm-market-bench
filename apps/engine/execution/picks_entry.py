"""Daily stock picks entry orchestration helper."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from core.config import logger
from execution.picks_legs import (
    SESSION_OPEN_ET,
    SYS_PICKS_START_DATE,
    _budgets,
    _open_basket_legs,
    _prior_open_dates,
    _split_legs,
    picks_model_tracks,
    picks_owner_id,
    trade_timestamp,
)
from execution.picks_settlement import settle_before_entries
from execution.system_portfolios import DEFAULT_SLIPPAGE_BPS


async def execute_picks_entries_impl(
    session_date: str,
    price_map: dict[str, float],
    slippage_bps: float = DEFAULT_SLIPPAGE_BPS,
    dry_run: bool = False,
    get_supabase_client_fn: Callable | None = None,
    get_or_create_system_portfolio_fn: Callable | None = None,
    live_date: str | None = None,
    *,
    default_db_fn: Callable[[], Any],
    default_portfolio_fn: Callable[[str], Awaitable[Any]],
    mirror_fn: Callable[[list[dict[str, Any]], str], Awaitable[Any]],
    attest_fn: Callable[..., Awaitable[Any]],
) -> dict[str, Any]:
    """Open the 3 long / 3 short legs of every basket for one session."""
    from execution.mirror_guard import require_session

    require_session()
    if session_date < SYS_PICKS_START_DATE:
        return {"status": "skipped", "reason": f"Before start date {SYS_PICKS_START_DATE}"}

    client = (get_supabase_client_fn or default_db_fn)()
    portfolio_getter = get_or_create_system_portfolio_fn or default_portfolio_fn
    live = live_date or datetime.now(ZoneInfo("America/New_York")).date().isoformat()

    blocked = await settle_before_entries(
        client,
        session_date,
        live,
        price_map,
        dry_run=dry_run,
        get_or_create_system_portfolio_fn=portfolio_getter,
    )
    if not price_map:
        return {"status": "skipped", "reason": "No session open prices", "settlement_blocked": sorted(blocked)}

    baskets = (
        client.table("daily_stock_baskets")
        .select("*")
        .eq("target_date", session_date)
        .in_("model_name", list(picks_model_tracks()))
        .execute()
        .data
        or []
    )
    if not baskets:
        return {
            "status": "skipped",
            "reason": f"No baskets for {session_date}",
            "settlement_blocked": sorted(blocked),
        }

    picks = (
        client.table("daily_stock_picks").select("*").in_("basket_id", [b["id"] for b in baskets]).execute().data or []
    )
    picks_by_basket: dict[str, list[dict[str, Any]]] = {}
    for pick in picks:
        picks_by_basket.setdefault(pick["basket_id"], []).append(pick)

    entry_ts = trade_timestamp(session_date, SESSION_OPEN_ET)
    slip = slippage_bps / 10000.0
    entered: dict[str, Any] = {}
    skipped: dict[str, str] = {}

    for basket in baskets:
        owner_id = picks_owner_id(str(basket["model_name"]))
        basket_picks = picks_by_basket.get(basket["id"], [])
        longs, shorts = _split_legs(basket_picks)
        if not longs and not shorts:
            skipped[owner_id] = "no picks"
            continue

        portfolio = await portfolio_getter(owner_id)
        portfolio_id = str(getattr(portfolio, "id", "") or "")
        if not portfolio_id:
            skipped[owner_id] = "portfolio unavailable"
            continue

        existing = (
            client.table("trades")
            .select("id, ticker, signal")
            .eq("portfolio_id", portfolio_id)
            .eq("executed_at", entry_ts)
            .in_("signal", ["BUY", "SHORT"])
            .execute()
            .data
            or []
        )
        if existing:
            skipped[owner_id] = "already entered for this session"
            continue

        prior_dates = _prior_open_dates(client, portfolio_id, session_date)
        if owner_id in blocked:
            reason = f"prior legs unsettled ({', '.join(prior_dates)})" if prior_dates else "settlement failed"
            skipped[owner_id] = reason
            logger.error(f"[{owner_id}] Skipping {session_date} entry: {reason}")
            continue
        if prior_dates:
            skipped[owner_id] = f"unclosed prior legs ({', '.join(prior_dates)})"
            logger.error(f"[{owner_id}] Skipping {session_date} entry: unclosed prior legs on {prior_dates}")
            continue

        cash_rows = (
            client.table("portfolios").select("cash_balance").eq("id", portfolio_id).limit(1).execute().data or []
        )
        equity = float(cash_rows[0]["cash_balance"]) if cash_rows else float(portfolio.cash_balance)
        long_budget, short_budget = _budgets(equity, longs, shorts)
        per_long = long_budget / len(longs) if longs else 0.0
        per_short = short_budget / len(shorts) if shorts else 0.0

        legs, long_cost = _open_basket_legs(
            client,
            portfolio_id,
            basket["id"],
            owner_id,
            longs,
            shorts,
            per_long,
            per_short,
            price_map,
            slip,
            entry_ts,
            dry_run,
        )
        if not legs:
            skipped[owner_id] = "no priced legs"
            continue

        new_cash = max(0.0, equity - long_cost)
        if not dry_run:
            client.table("portfolios").update(
                {
                    "cash_balance": new_cash,
                    "total_equity": equity,
                    "buying_power": equity,
                    "excess_liquidity": equity,
                    "last_updated_at": datetime.now(UTC).isoformat(),
                }
            ).eq("id", portfolio_id).execute()
            portfolio.cash_balance = new_cash
            await mirror_fn(legs, owner_id)
            await attest_fn(legs, owner_id, {"SHORT"}, sb=client)

        entered[owner_id] = {
            "portfolio_id": portfolio_id,
            "basket_id": basket["id"],
            "legs": legs,
            "long_cost": round(long_cost, 2),
            "cash_after_entry": round(new_cash, 2),
        }
        logger.info(f"[{owner_id}] Picks entry {session_date} (dry_run={dry_run}): {legs}")

    return {
        "status": "success" if entered else "skipped",
        "session_date": session_date,
        "dry_run": dry_run,
        "portfolios": entered,
        "skipped": skipped,
        "settlement_blocked": sorted(blocked),
    }
