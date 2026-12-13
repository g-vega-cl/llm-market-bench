"""Void picks legs stamped on a session that never happened.

A build without the exchange-calendar gate filled a full basket on Thanksgiving
(2026-11-26) and the 16:00 ET exit window never opened, so all four ``sys-picks-*``
books carried six phantom legs each. Those legs have no legitimate settlement print
— the ledger already records the fill as impossible — so closing them at the next
session's quote would fabricate a round trip. The honest repair is to **void** them:
delete the entry rows, drop the long ``portfolio_positions`` rows, and re-derive
``cash_balance`` from the rows that remain.

``derive_cash`` is a read-time invariant (``initial + Σ SELL proceeds − Σ BUY cost +
Σ COVER realized PnL``), so a rerun recomputes the same figure however the previous
run died. It refuses to write from a possibly truncated read.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from anchoring.void_hook import enqueue_void_anchors
from core.config import logger
from execution.picks_ledger import ENTRY_SIGNALS, LEDGER_READ_CAP, derive_cash, fetch_trades, realized_cash
from trading.market_calendar import is_us_trading_day

__all__ = ["apply_void", "derive_cash", "plan_void", "verify_void", "LEDGER_READ_CAP"]


def _portfolios(client: Any, owners: list[str] | None) -> list[dict[str, Any]]:
    query = client.table("portfolios").select("id, owner_id, cash_balance, total_equity, realized")
    query = query.in_("owner_id", owners) if owners else query.like("owner_id", "sys-picks-%")
    return query.execute().data or []


def plan_void(
    client: Any,
    session_date: str,
    owners: list[str] | None = None,
    allow_trading_day: bool = False,
) -> dict[str, Any]:
    """Read-only plan: which legs get deleted and what the books' cash becomes.

    Refuses a trading day by default: a session that really traded has a legitimate
    close print, and its leftovers belong to the settler, not the voider.
    ``allow_trading_day`` is the documented remedy for the one case the settler cannot
    take — a stranded leg on a real session whose ticker has no price (halted or
    delisted), which would otherwise block the lane for good. It abandons the position
    and restores the entry cost, so it needs an explicit operator decision.
    """
    if is_us_trading_day(date.fromisoformat(session_date[:10])) and not allow_trading_day:
        return {"status": "error", "reason": f"{session_date} is a US trading day — settle it, do not void it"}

    plans: list[dict[str, Any]] = []
    for portfolio in _portfolios(client, owners):
        pid = str(portfolio["id"])
        trades = fetch_trades(client, pid)
        voiding = [
            t
            for t in trades
            if t.get("signal") in ENTRY_SIGNALS
            and str(t.get("executed_at", ""))[:10] == session_date[:10]
            and t.get("realized_pnl") is None
        ]
        if not voiding:
            continue
        remaining = [t for t in trades if str(t.get("id")) not in {str(v["id"]) for v in voiding}]
        derived = derive_cash(remaining)
        stored = float(portfolio.get("cash_balance") or 0.0)
        # Voiding a long leg returns the cash it spent; a short never moved cash. So the
        # post-void balance the rows support is the stored balance plus that cost. Any
        # other difference means a second cash mover exists and the write must refuse.
        returned = sum(float(v.get("total_cost") or 0.0) for v in voiding if v.get("signal") == "BUY")
        longs = sorted({str(v["ticker"]) for v in voiding if v.get("signal") == "BUY"})
        plans.append(
            {
                "owner_id": portfolio["owner_id"],
                "portfolio_id": pid,
                "legs": [
                    {
                        "id": str(v["id"]),
                        "ticker": v["ticker"],
                        "signal": v["signal"],
                        "quantity": v["quantity"],
                        "price": round(float(v["price"]), 4),
                        "executed_at": v.get("executed_at"),
                    }
                    for v in voiding
                ],
                "long_tickers": longs,
                "stored_cash": round(stored, 2),
                "realized_cash": round(realized_cash(remaining), 2),
                "cash_returned": round(returned, 2),
                "derived_cash": None if derived is None else round(derived, 2),
                "drift": None if derived is None else round(derived - stored - returned, 2),
            }
        )
    result: dict[str, Any] = {"status": "planned", "session_date": session_date, "plans": plans}
    if allow_trading_day and is_us_trading_day(date.fromisoformat(session_date[:10])):
        result["warning"] = (
            f"{session_date} traded: voiding abandons the position and restores the entry cost "
            "because its ticker could not be priced."
        )
    return result


def apply_void(client: Any, plan: dict[str, Any]) -> dict[str, Any]:
    """Delete the planned legs, clear their positions and write the derived balance."""
    if plan["status"] != "planned":
        return plan
    applied: list[dict[str, Any]] = []
    for entry in plan["plans"]:
        if entry["derived_cash"] is not None and abs(entry["drift"] or 0.0) > 0.01:
            # Another cash mover exists in the ledger; voiding would write a balance the
            # remaining rows do not support.
            logger.error(f"[{entry['owner_id']}] Derived cash drifts {entry['drift']} from stored; refusing to write.")
            applied.append({**entry, "status": "refused_drift"})
            continue
        if entry["derived_cash"] is None:
            logger.error(f"[{entry['owner_id']}] Ledger read hit the row cap; refusing to write a derived cash.")
            applied.append({**entry, "status": "refused_truncated_ledger"})
            continue

        ids = [leg["id"] for leg in entry["legs"]]
        client.table("trades").delete().in_("id", ids).execute()
        enqueue_void_anchors(
            client,
            owner_id=entry["owner_id"],
            portfolio_id=entry["portfolio_id"],
            legs=entry["legs"],
            reason=f"Voided session {plan['session_date']} phantom/stranded leg",
        )
        # A ticker the book also holds on another session (settle-then-re-enter) keeps its
        # position row: deleting it would drop a live lot out of the marks, which is a
        # second defect stacked on the repair.
        still_held = {
            str(t["ticker"])
            for t in fetch_trades(client, entry["portfolio_id"])
            if t.get("signal") == "BUY" and t.get("realized_pnl") is None
        }
        for ticker in entry["long_tickers"]:
            if ticker in still_held:
                logger.warning(f"[{entry['owner_id']}] Keeping the {ticker} position row: another open lot holds it.")
                continue
            client.table("portfolio_positions").delete().eq("portfolio_id", entry["portfolio_id"]).eq(
                "ticker", ticker
            ).execute()

        cash = float(entry["derived_cash"])
        client.table("portfolios").update(
            {
                "cash_balance": cash,
                "total_equity": cash,
                "buying_power": cash,
                "excess_liquidity": cash,
                "realized": entry["realized_cash"],
            }
        ).eq("id", entry["portfolio_id"]).execute()
        applied.append({**entry, "status": "voided"})
    return {"status": "applied", "session_date": plan["session_date"], "plans": applied}


def verify_void(client: Any, session_date: str, owners: list[str] | None = None) -> dict[str, Any]:
    """Post-condition, read from the DB: no phantom legs left, books back to flat.

    ``problems`` covers what makes *this* repair incomplete. A leg the book legitimately
    holds on another session is reported under ``notes``: a scoped or partial void is
    still a success, and a red exit code would teach an operator to ignore it.
    """
    problems: list[str] = []
    notes: list[str] = []
    for portfolio in _portfolios(client, owners):
        pid = str(portfolio["id"])
        trades = fetch_trades(client, pid)
        leftover = [
            t
            for t in trades
            if t.get("signal") in ENTRY_SIGNALS
            and str(t.get("executed_at", ""))[:10] == session_date[:10]
            and t.get("realized_pnl") is None
        ]
        if leftover:
            problems.append(f"{portfolio['owner_id']}: {len(leftover)} leg(s) still stamped on {session_date}")
        open_legs = [t for t in trades if t.get("signal") in ENTRY_SIGNALS and t.get("realized_pnl") is None]
        if open_legs:
            sessions = sorted({str(t.get("executed_at", ""))[:10] for t in open_legs})
            notes.append(f"{portfolio['owner_id']}: {len(open_legs)} leg(s) open on other sessions {sessions}")
        derived = derive_cash(trades)
        if derived is not None and abs(derived - float(portfolio.get("cash_balance") or 0.0)) > 0.01:
            problems.append(
                f"{portfolio['owner_id']}: cash {portfolio.get('cash_balance'):.2f} != ledger {derived:.2f}"
            )
        positions = {
            str(row.get("ticker"))
            for row in (
                client.table("portfolio_positions").select("ticker").eq("portfolio_id", pid).execute().data or []
            )
        }
        held = {str(t["ticker"]) for t in trades if t.get("signal") == "BUY" and t.get("realized_pnl") is None}
        leftovers = sorted(positions - held)
        if leftovers:
            problems.append(f"{portfolio['owner_id']}: position row(s) with no open lot remain: {leftovers}")
    return {"status": "clean" if not problems else "dirty", "problems": problems, "notes": notes}
