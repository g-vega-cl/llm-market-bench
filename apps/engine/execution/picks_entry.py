"""Daily stock picks entry orchestration helper."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, time
from typing import Any
from zoneinfo import ZoneInfo

from core.config import logger
from execution.picks_ledger import ledger_cash
from execution.picks_legs import (
    SESSION_OPEN_ET,
    SYS_PICKS_START_DATE,
    _budgets,
    _open_basket_legs,
    _plan_basket_legs,
    _prior_open_dates,
    _split_legs,
    picks_model_tracks,
    picks_owner_id,
    trade_timestamp,
)
from execution.picks_settlement import settle_before_entries
from execution.system_portfolios import DEFAULT_SLIPPAGE_BPS


def _session_entry_rows(client: Any, portfolio_id: str, session_date: str) -> list[dict[str, Any]]:
    """Every BUY/SHORT leg this book already wrote for ``session_date`` (either side of a crash)."""
    return (
        client.table("trades")
        .select("id, ticker, signal, quantity, price, total_cost, realized_pnl")
        .eq("portfolio_id", portfolio_id)
        .gte("executed_at", f"{session_date}T00:00:00Z")
        .lte("executed_at", f"{session_date}T23:59:59Z")
        .in_("signal", ["BUY", "SHORT"])
        .execute()
        .data
        or []
    )


def _classify_session_legs(
    existing: list[dict[str, Any]],
) -> tuple[set[tuple[str, str]], list[dict[str, Any]], float, bool]:
    """Split the session's written rows into keys, open legs, long cost, and a closed flag.

    Closed legs (``realized_pnl`` set) stay in ``keys`` so a closed session is still
    recognised as entered, but they must not drive healing, cash, or the pre-entry equity.
    ``closed`` is true when the book wrote rows for the session and every one is closed.
    """
    keys = {(str(r["ticker"]).upper(), str(r["signal"]).upper()) for r in existing}
    open_entries = [r for r in existing if r.get("realized_pnl") is None]
    long_cost = sum(
        float(r.get("total_cost") or 0.0) for r in open_entries if str(r.get("signal", "")).upper() == "BUY"
    )
    return keys, open_entries, long_cost, bool(existing) and not open_entries


def _entry_refusal(owner_id: str, blocked: set[str], prior_dates: list[str]) -> str | None:
    """Why this owner may not enter today, or None when its book is clean."""
    if owner_id in blocked:
        return f"prior legs unsettled ({', '.join(prior_dates)})" if prior_dates else "settlement failed"
    if prior_dates:
        return f"unclosed prior legs ({', '.join(prior_dates)})"
    return None


def _heal_long_positions(client: Any, portfolio_id: str, existing: list[dict[str, Any]]) -> None:
    """Restore a long leg whose trade row landed without its position upsert."""
    for row in existing:
        if str(row.get("signal", "")).upper() != "BUY":
            continue
        client.table("portfolio_positions").upsert(
            {
                "portfolio_id": portfolio_id,
                "ticker": str(row["ticker"]).upper(),
                "quantity": int(row["quantity"]),
                "average_cost_basis": float(row["price"]),
                "last_updated_at": datetime.now(UTC).isoformat(),
            },
            on_conflict="portfolio_id,ticker",
        ).execute()


def _pre_entry_equity(
    client: Any,
    portfolio_id: str,
    portfolio: Any,
    existing: list[dict[str, Any]],
    existing_long_cost: float,
) -> float:
    """Equity the session sized on: rebuild it from the ledger when legs are already booked."""
    if existing:
        derived = ledger_cash(client, portfolio_id)
        base_cash = float(derived) if derived is not None else float(portfolio.cash_balance)
        return base_cash + existing_long_cost
    cash_rows = client.table("portfolios").select("cash_balance").eq("id", portfolio_id).limit(1).execute().data or []
    return float(cash_rows[0]["cash_balance"]) if cash_rows else float(portfolio.cash_balance)


async def execute_picks_entries_impl(
    session_date: str,
    price_map: dict[str, float],
    slippage_bps: float = DEFAULT_SLIPPAGE_BPS,
    dry_run: bool = False,
    get_supabase_client_fn: Callable | None = None,
    get_or_create_system_portfolio_fn: Callable | None = None,
    live_date: str | None = None,
    at: time = SESSION_OPEN_ET,
    *,
    default_db_fn: Callable[[], Any],
    default_portfolio_fn: Callable[[str], Awaitable[Any]],
    mirror_fn: Callable[[list[dict[str, Any]], str], Awaitable[Any]],
    attest_fn: Callable[..., Awaitable[Any]],
) -> dict[str, Any]:
    """Open the 3 long / 3 short legs of every basket for one session.

    A rerun of a partially written session opens only the legs still missing:
    the expected set is priced from the session's open print and compared with
    the book's existing BUY/SHORT rows, so a crash mid-loop heals on the next
    tick instead of being latched as "already entered".
    """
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

    entry_ts = trade_timestamp(session_date, at)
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

        existing = _session_entry_rows(client, portfolio_id, session_date)
        existing_keys, open_entries, existing_long_cost, closed = _classify_session_legs(existing)
        if closed:
            # Nothing to resume, and a leg the original run could not price must not be
            # opened post hoc on a session that already closed.
            skipped[owner_id] = "already entered for this session"
            continue

        prior_dates = _prior_open_dates(client, portfolio_id, session_date)
        refusal = _entry_refusal(owner_id, blocked, prior_dates)
        if refusal:
            skipped[owner_id] = refusal
            logger.error(f"[{owner_id}] Skipping {session_date} entry: {refusal}")
            continue
        if open_entries and not dry_run:
            _heal_long_positions(client, portfolio_id, open_entries)

        equity = _pre_entry_equity(client, portfolio_id, portfolio, open_entries, existing_long_cost)
        long_budget, short_budget = _budgets(equity, longs, shorts)
        per_long = long_budget / len(longs) if longs else 0.0
        per_short = short_budget / len(shorts) if shorts else 0.0

        planned = _plan_basket_legs(longs, shorts, per_long, per_short, price_map, slip, owner_id)
        if not planned:
            skipped[owner_id] = "no priced legs"
            continue
        if existing_keys and not [leg for leg in planned if (leg["ticker"], leg["signal"]) not in existing_keys]:
            skipped[owner_id] = "already entered for this session"
            continue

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
            skip_keys=existing_keys,
        )
        if not legs:
            skipped[owner_id] = "no priced legs"
            continue

        new_cash = max(0.0, equity - existing_long_cost - long_cost)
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
            "resumed": bool(open_entries),
        }
        logger.info(
            f"[{owner_id}] Picks entry {session_date} (dry_run={dry_run}, resumed={bool(open_entries)}): {legs}"
        )

    return {
        "status": "success" if entered else "skipped",
        "session_date": session_date,
        "dry_run": dry_run,
        "portfolios": entered,
        "skipped": skipped,
        "settlement_blocked": sorted(blocked),
    }
