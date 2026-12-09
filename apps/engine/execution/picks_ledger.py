"""Read-time cash invariant for the ``sys-picks-*`` books.

``initial + Σ SELL proceeds − Σ BUY cost + Σ COVER realized PnL`` over a portfolio's
own ``trades`` is idempotent by construction, so it repairs the "exit row landed,
credit lost" class on the next run instead of leaving a lane under-capitalised.

PostgREST caps a response at ~1,000 rows and reports nothing about it, so a truncated
ledger would persist a wrong balance instead of merely mis-planning a close. The read
is therefore **paged** (ordered, `range()` until a short page): a pick book crosses
1,000 rows after ~83 sessions, and a single-page read would have silently retired the
repair for good at that point. ``derive_cash`` still refuses a set at the absolute
ceiling, which only a read that never reached its final page can produce.
"""

from __future__ import annotations

from typing import Any

from execution.system_portfolios import INITIAL_PORTFOLIO_CASH

LEDGER_PAGE_SIZE = 1000
LEDGER_READ_CAP = 20000
ENTRY_SIGNALS = ("BUY", "SHORT")
EXIT_SIGNALS = ("SELL", "COVER")
LEDGER_COLUMNS = (
    "id, ticker, signal, quantity, price, total_cost, realized_pnl, realized_pnl_pct, executed_at, decision_id"
)


def derive_cash(trades: list[dict[str, Any]]) -> float | None:
    """Ledger-derived cash for a picks book, or None when the read hit the hard ceiling."""
    if len(trades) >= LEDGER_READ_CAP:
        return None
    cash = INITIAL_PORTFOLIO_CASH
    for trade in trades:
        signal = trade.get("signal")
        cost = float(trade.get("total_cost") or 0.0)
        if signal == "SELL":
            cash += cost
        elif signal == "BUY":
            cash -= cost
        elif signal == "COVER":
            cash += float(trade.get("realized_pnl") or 0.0)
    return cash


def fetch_trades(client: Any, portfolio_id: str, columns: str = LEDGER_COLUMNS) -> list[dict[str, Any]]:
    """Every trade row for one book, paged in ``executed_at`` order.

    Ordered so a page boundary cannot reorder or skip rows, paged so the 1,000-row
    response cap cannot truncate the ledger, and bounded so a runaway table cannot
    spin forever (the caller's derivation refuses at that point).
    """
    rows: list[dict[str, Any]] = []
    offset = 0
    while offset < LEDGER_READ_CAP:
        page = (
            client.table("trades")
            .select(columns)
            .eq("portfolio_id", portfolio_id)
            # `id` breaks ties: six rows share a session stamp, and offset paging over a
            # non-unique key can repeat or skip a row.
            .order("executed_at")
            .order("id")
            .range(offset, offset + LEDGER_PAGE_SIZE - 1)
            .execute()
            .data
            or []
        )
        rows.extend(page)
        if len(page) < LEDGER_PAGE_SIZE:
            break
        offset += LEDGER_PAGE_SIZE
    return rows


def ledger_cash(client: Any, portfolio_id: str) -> float | None:
    """Derive one portfolio's cash from its paged ledger, or None when unsafe."""
    return derive_cash(fetch_trades(client, portfolio_id))


def realized_cash(trades: list[dict[str, Any]]) -> float:
    """``INITIAL + Σ realized_pnl`` over the **exit** rows — the book's realized equity.

    The exit stamps the same PnL on the entry row it closes, so summing every row that
    carries a figure double-counts the book.
    """
    return INITIAL_PORTFOLIO_CASH + sum(
        float(t.get("realized_pnl") or 0.0)
        for t in trades
        if t.get("signal") in EXIT_SIGNALS and t.get("realized_pnl") is not None
    )
