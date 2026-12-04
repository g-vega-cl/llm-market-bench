"""Read helpers for the daily session lanes.

Split out of `daily_session_orders` to keep both modules under the 800-LOC ceiling. These
are pure queries: no writes, no policy beyond "which row is the open one".
"""

from datetime import date
from typing import Any


def trades_for_session(client: Any, portfolio_id: str, day: date) -> list[dict[str, Any]]:
    res = (
        client.table("trades")
        .select("id, signal, quantity, price, executed_at, realized_pnl, alpaca_status, reasoning")
        .eq("portfolio_id", str(portfolio_id))
        .gte("executed_at", f"{day.isoformat()}T00:00:00Z")
        .lte("executed_at", f"{day.isoformat()}T23:59:59Z")
        .execute()
    )
    return res.data or []


def position(client: Any, portfolio_id: str, lane: Any) -> dict[str, Any] | None:
    rows = (
        client.table("portfolio_positions")
        .select("id, quantity, average_cost_basis")
        .eq("portfolio_id", str(portfolio_id))
        .eq("ticker", lane.ticker)
        .execute()
    ).data or []
    if rows and int(rows[0]["quantity"]) > 0:
        return rows[0]
    return None


def latest_trade(client: Any, portfolio_id: str, signal: str) -> dict[str, Any] | None:
    rows = (
        client.table("trades")
        .select("id, signal, quantity, price, executed_at, realized_pnl, reasoning")
        .eq("portfolio_id", str(portfolio_id))
        .eq("signal", signal)
        .execute()
    ).data or []
    if not rows:
        return None
    return max(rows, key=lambda r: str(r["executed_at"]))


def exit_already_recorded(client: Any, portfolio_id: str, entry_signal: str, exit_signal: str) -> dict[str, Any] | None:
    """The newest exit is newer than the newest entry: this leg is sold, the row is stale.

    Catches a crash that left "SELL written, cash not credited" across a *day* boundary,
    which a date-keyed id cannot see — otherwise the next morning re-sells the position and
    books two exits against one entry.
    """
    entry = latest_trade(client, portfolio_id, entry_signal)
    exit_row = latest_trade(client, portfolio_id, exit_signal)
    if entry is None or exit_row is None:
        return None
    return exit_row if str(exit_row["executed_at"]) > str(entry["executed_at"]) else None


def open_short(client: Any, portfolio_id: str, lane: Any) -> dict[str, Any] | None:
    """The oldest uncovered short.

    Ordered, because more than one can be open: a session with no directional prediction
    never settles the previous leg, and a crash mid-cover leaves its entry unstamped.
    Covering whichever row the database happened to return first books the wrong entry
    price and leaves the intended leg open for another day.
    """
    rows = (
        client.table("trades")
        .select("id, signal, quantity, price, executed_at, realized_pnl")
        .eq("portfolio_id", str(portfolio_id))
        .eq("ticker", lane.ticker)
        .eq("signal", "SHORT")
        .is_("realized_pnl", "null")
        .order("executed_at", desc=False)
        .limit(1)
        .execute()
    ).data or []
    return rows[0] if rows else None


def orphan_buy(
    client: Any, portfolio_id: str, lane: Any, before: date, include_today: bool = False
) -> dict[str, Any] | None:
    """A BUY from an earlier session with no position row and no exit.

    The retired pre-market lane wrote exactly this shape (trade row, no cash debit, no
    position) and so does a crash between the lane's insert and its cash write. The `before`
    guard keeps the entry-time sweep from selling a leg opened today, which is meant to run
    to the close.
    """
    if position(client, portfolio_id, lane) is not None:
        return None
    buy = latest_trade(client, portfolio_id, "BUY")
    if buy is None:
        return None
    if not include_today and str(buy["executed_at"])[:10] >= before.isoformat():
        return None
    sell = latest_trade(client, portfolio_id, "SELL")
    if sell is not None and str(sell["executed_at"]) >= str(buy["executed_at"]):
        return None
    return buy


def covers_for(client: Any, portfolio_id: str, short_trade: dict[str, Any]) -> list[dict[str, Any]]:
    rows = (
        client.table("trades")
        .select("id, quantity, price, realized_pnl, executed_at, reasoning")
        .eq("portfolio_id", str(portfolio_id))
        .eq("signal", "COVER")
        .gte("executed_at", short_trade["executed_at"])
        .execute()
    ).data or []
    return rows


async def portfolio_row(client: Any, owner_id: str) -> dict[str, Any] | None:
    rows = client.table("portfolios").select("id, owner_id, cash_balance").eq("owner_id", owner_id).limit(1).execute()
    return (rows.data or [None])[0]


def pending_exits(client: Any, portfolio_id: str) -> list[dict[str, Any]]:
    """Every exit whose cash side may not have landed, whatever session it belongs to.

    This is the sweep that makes the protocol self-healing: a COVER that stamped its short
    or an orphan SELL whose BUY is now hidden are both invisible to the leg queries, but
    their own rows still say where the balance should be.
    """
    rows = (
        client.table("trades")
        .select("id, signal, quantity, price, executed_at, realized_pnl, reasoning")
        .eq("portfolio_id", str(portfolio_id))
        .like("reasoning", "session-exit:pending%")
        .execute()
    ).data or []
    return rows


def entry_for_day(client: Any, portfolio_id: str, day: date, signal: str) -> dict[str, Any] | None:
    rows = (
        client.table("trades")
        .select("id, signal, quantity, price, executed_at, realized_pnl, reasoning")
        .eq("portfolio_id", str(portfolio_id))
        .eq("signal", signal)
        .gte("executed_at", f"{day.isoformat()}T00:00:00Z")
        .lte("executed_at", f"{day.isoformat()}T23:59:59Z")
        .execute()
    ).data or []
    return rows[0] if rows else None
