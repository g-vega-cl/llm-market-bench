"""Close-side bookkeeping for the ``sys-picks-*`` portfolios.

Extracted from ``stock_picks_trading`` so that file stays under the engine LOC
ceiling. Three concerns live here, each with a defect it exists to prevent:

* ``pair_orphaned_entries`` — a close that wrote its SELL/COVER row and died before
  stamping the entry leaves a leg that still reads ``realized_pnl IS NULL``. With the
  exit scoped ``<=`` its own session, that leg is visible to every later run and would
  be sold a second time, inflating cash and doubling the round trip.
* ``persist_close`` — the balance is **derived** from the rows instead of incremented,
  so a close that wrote its rows and died before the credit is repaired by the next
  run rather than leaving the lane permanently short.
* ``is_trading_stamp`` — a leg stamped on a session that never traded has no
  legitimate print; settling it would book a fabricated round trip and destroy the
  void repair's evidence.
* ``picks_equity_snapshots`` — session-scoped equity so a later session's open leg can
  never rewrite a closed session's history.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

from core.config import logger
from execution.picks_ledger import LEDGER_READ_CAP, fetch_trades, ledger_cash
from execution.system_portfolios import INITIAL_PORTFOLIO_CASH
from trading.market_calendar import is_us_trading_day

ENTRY_SIGNALS = ("BUY", "SHORT")
EXIT_SIGNALS = ("SELL", "COVER")


def is_trading_stamp(value: Any) -> bool:
    """True when a trade's stamped session actually traded."""
    day = str(value or "")[:10]
    if not day:
        return False
    try:
        return bool(is_us_trading_day(date.fromisoformat(day)))
    except ValueError:
        return False


def pair_orphaned_entries(client: Any, portfolio_id: str, owner_id: str, dry_run: bool) -> int:
    """Stamp entries whose own close row landed but whose stamp did not.

    The resume guard keys a close on ``executed_at == exit_ts`` per ticker, so a process
    that wrote the SELL/COVER row and died before stamping the entry leaves a leg that
    still reads ``realized_pnl IS NULL``. Pair it with the exit row it already owns
    instead of selling it again.
    """
    trades = fetch_trades(client, portfolio_id)
    exits = sorted(
        (t for t in trades if t.get("signal") in EXIT_SIGNALS and t.get("realized_pnl") is not None),
        key=lambda t: str(t.get("executed_at", "")),
    )
    # An entry stamped on a session that never traded has no close to pair with: its
    # "exit" could only be a fabricated print, and stamping it destroys the void's
    # evidence. Side must match too (BUY↔SELL, SHORT↔COVER), or a phantom long pairs
    # with a genuine short's cover on the same ticker.
    wanted_exit = {"BUY": "SELL", "SHORT": "COVER"}
    consumed: set[str] = set()
    orphans: list[tuple[dict[str, Any], dict[str, Any]]] = []
    entries = sorted(
        (
            t
            for t in trades
            if t.get("signal") in ENTRY_SIGNALS
            and t.get("realized_pnl") is None
            and is_trading_stamp(t.get("executed_at"))
        ),
        key=lambda t: str(t.get("executed_at", "")),
    )
    for entry in entries:
        match = next(
            (
                x
                for x in exits
                if str(x.get("id")) not in consumed
                and x.get("ticker") == entry.get("ticker")
                and x.get("signal") == wanted_exit.get(str(entry.get("signal")))
                # Strictly later: a settlement writes its close rows at the same 09:30
                # stamp the new session's entries carry, and an equal-stamp match would
                # pair today's entries with the previous session's exits — the day's book
                # is then never sold and the cash silently halves.
                and str(x.get("executed_at", "")) > str(entry.get("executed_at", ""))
                and int(x.get("quantity") or 0) == int(entry.get("quantity") or 0)
                # `decision_id` (the basket id) identifies the leg outright when both
                # rows carry it; ticker+quantity is only the fallback.
                and (
                    not entry.get("decision_id")
                    or not x.get("decision_id")
                    or str(x.get("decision_id")) == str(entry.get("decision_id"))
                )
            ),
            None,
        )
        if match is None:
            continue
        consumed.add(str(match.get("id")))
        orphans.append((entry, match))

    if orphans:
        tickers = ", ".join(str(entry.get("ticker")) for entry, _ in orphans)
        logger.error(
            f"[{owner_id}] {len(orphans)} entry leg(s) already have a close row but no stamp ({tickers}); "
            "pairing instead of re-selling."
        )
    if orphans and not dry_run:
        for entry, match in orphans:
            client.table("trades").update(
                {"realized_pnl": match["realized_pnl"], "realized_pnl_pct": match.get("realized_pnl_pct")}
            ).eq("id", entry["id"]).execute()
            if entry["signal"] == "BUY":
                client.table("portfolio_positions").delete().match(
                    {"portfolio_id": portfolio_id, "ticker": entry["ticker"]}
                ).execute()
    return len(orphans)


def picks_equity_snapshots(
    client: Any,
    portfolio_id: str,
    session_date: str,
    new_cash: float,
) -> tuple[float, float, float]:
    """Compute (session_equity, total_realized, current_equity) decoupled from later open sessions."""
    all_trades = fetch_trades(client, portfolio_id)
    if len(all_trades) >= LEDGER_READ_CAP:
        # A capped response would silently write an equity built on the rows it happens
        # to contain; fall back to the settled cash instead of a fabricated figure.
        logger.error(
            f"Ledger read for {portfolio_id} hit the {LEDGER_READ_CAP}-row cap; "
            "writing cash-only equity rather than a truncated snapshot."
        )
        return new_cash, new_cash, new_cash
    exits = [t for t in all_trades if t.get("signal") in EXIT_SIGNALS and t.get("realized_pnl") is not None]
    if exits:
        session_equity = INITIAL_PORTFOLIO_CASH + sum(
            float(t["realized_pnl"]) for t in exits if str(t.get("executed_at", ""))[:10] <= session_date
        )
        total_realized = INITIAL_PORTFOLIO_CASH + sum(float(t["realized_pnl"]) for t in exits)
    else:
        session_equity = new_cash
        total_realized = new_cash

    open_long_cost = sum(
        float(t.get("total_cost") or 0.0)
        for t in all_trades
        if t.get("signal") == "BUY" and t.get("realized_pnl") is None
    )
    current_equity = max(0.0, new_cash + open_long_cost)
    return session_equity, total_realized, current_equity


def reconcile_flat_cash(
    client: Any,
    portfolio: Any,
    portfolio_id: str,
    owner_id: str,
    session_date: str,
) -> float | None:
    """Balance-only repair for a flat book whose credit was lost.

    A close that wrote and stamped every row and died before persisting the balance
    leaves nothing open, so the next run's ``"flat"`` branch is the only place the hole
    can be seen. Cash and buying power only — the marks loop owns equity for a session
    that did not trade.
    """
    derived = ledger_cash(client, portfolio_id)
    if derived is None:
        logger.error(f"[{owner_id}] Skipping the flat-book cash repair on {session_date}: capped ledger read.")
        return None
    stored = float(portfolio.cash_balance)
    if abs(derived - stored) <= 0.01:
        return derived
    logger.error(
        f"[{owner_id}] Flat book drift on {session_date}: ledger {derived:.2f} vs stored {stored:.2f}; "
        "repairing cash from the rows."
    )
    client.table("portfolios").update(
        {"cash_balance": derived, "buying_power": derived, "excess_liquidity": derived}
    ).eq("id", portfolio_id).execute()
    portfolio.cash_balance = derived
    return derived


def persist_close(
    client: Any,
    portfolio: Any,
    portfolio_id: str,
    session_date: str,
    dry_run: bool,
    long_proceeds: float,
    short_pnl_total: float,
) -> dict[str, float]:
    """Write the closed book's balance, equity and snapshot; return the figures used."""
    arithmetic_cash = max(0.0, float(portfolio.cash_balance) + long_proceeds + short_pnl_total)
    derived = None if dry_run else ledger_cash(client, portfolio_id)
    if derived is not None and abs(derived - arithmetic_cash) > 0.01:
        logger.error(
            f"Exit cash drift on {session_date}: ledger {derived:.2f} vs additive {arithmetic_cash:.2f}; "
            "writing the ledger figure."
        )
    new_cash = max(0.0, derived if derived is not None else arithmetic_cash)
    session_equity, total_realized, current_equity = picks_equity_snapshots(
        client, portfolio_id, session_date, new_cash
    )
    if not dry_run:
        client.table("portfolios").update(
            {
                "cash_balance": new_cash,
                "total_equity": current_equity,
                "realized": total_realized,
                "buying_power": current_equity,
                "excess_liquidity": current_equity,
                "last_updated_at": datetime.now(UTC).isoformat(),
            }
        ).eq("id", portfolio_id).execute()
        client.table("portfolio_performance").upsert(
            {
                "portfolio_id": portfolio_id,
                "date": session_date,
                "total_equity": session_equity,
                "cash_balance": session_equity,
                "buying_power": session_equity,
                "sma": 0.0,
                "realized": session_equity,
            },
            on_conflict="portfolio_id,date",
        ).execute()
        # `Portfolio.total_equity` is a derived property (metrics → cash), so the in-memory
        # object is never told its equity; the row written above is truth.
        portfolio.cash_balance = new_cash
    return {"session_equity": session_equity, "current_equity": current_equity, "new_cash": new_cash}
