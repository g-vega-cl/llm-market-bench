"""Shared ledger-backed SHORT / COVER execution and marks helpers for system portfolios.

``portfolio_positions`` holds LONG legs only (quantity >= 0). System portfolios
store open short legs as ``signal = 'SHORT'`` rows in ``trades`` with
``realized_pnl IS NULL`` and close them symmetrically with ``COVER`` rows; every
valuation path adds those legs' unrealized P&L from the ledger.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from core.config import ALPACA_ENABLED, logger
from execution.attestation import attest_trade


def supports_system_shorts(owner_id: str | None) -> bool:
    """True when the portfolio may hold open SHORT legs in ``trades``.

    Every active portfolio can carry a short if its strategy chooses one; the
    ledger is the single source of truth for those legs, so the marks paths no
    longer gate the read on a hardcoded owner list.
    """
    return bool(str(owner_id or "").strip())


@dataclass(frozen=True)
class OpenShort:
    """FIFO-resolved open SHORT entry lot from the ``trades`` ledger."""

    trade_id: str
    ticker: str
    quantity: int
    entry_price: float
    executed_at: str | None = None

    @property
    def notional(self) -> float:
        """Entry notional reserved against deployable cash."""
        return float(self.quantity) * float(self.entry_price)

    def holding_days(self, now_utc: datetime | None = None) -> int:
        """Elapsed calendar days since this short was opened."""
        if not self.executed_at:
            return 0
        try:
            opened = datetime.fromisoformat(str(self.executed_at).replace("Z", "+00:00"))
        except ValueError:
            return 0
        if opened.tzinfo is None:
            opened = opened.replace(tzinfo=UTC)
        now = now_utc or datetime.now(UTC)
        return max(0, (now - opened).days)


def query_open_short_rows(client: Any, portfolio_id: Any) -> list[dict[str, Any]]:
    """Query unclosed SHORT rows (``realized_pnl IS NULL``) for marks calculation."""
    if not client or not portfolio_id:
        return []
    res = (
        client.table("trades")
        .select("ticker, price, quantity")
        .eq("portfolio_id", str(portfolio_id))
        .eq("signal", "SHORT")
        .is_("realized_pnl", "null")
        .execute()
    )
    raw = getattr(res, "data", None)
    return raw if isinstance(raw, list) else []


_SHORTS_PAGE_SIZE = 1000
_SHORTS_READ_CAP = 20000


def _fetch_short_cover_rows(client: Any, portfolio_id: Any) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    offset = 0
    while len(rows) < _SHORTS_READ_CAP:
        query = (
            client.table("trades")
            .select("id, ticker, signal, quantity, price, realized_pnl, executed_at")
            .eq("portfolio_id", str(portfolio_id))
            .in_("signal", ["SHORT", "COVER"])
            .order("executed_at")
            .order("id")
        )
        range_fn = getattr(query, "range", None)
        if callable(range_fn):
            query = range_fn(offset, offset + _SHORTS_PAGE_SIZE - 1)
        res = query.execute()
        raw = getattr(res, "data", None)
        page = raw if isinstance(raw, list) else []
        if not page:
            break
        rows.extend(r for r in page if isinstance(r, dict))
        if not callable(range_fn) or len(page) < _SHORTS_PAGE_SIZE:
            break
        offset += len(page)
    return rows


def load_open_shorts(client: Any, portfolio_id: Any) -> list[OpenShort]:
    """Load FIFO-matched open SHORT lots for ``portfolio_id`` from ``trades``."""
    if not client or not portfolio_id or str(portfolio_id).startswith("mock-"):
        return []
    supabase_url = str(getattr(client, "supabase_url", "") or "")
    if supabase_url.startswith("https://mock.supabase.co"):
        return []
    rows = _fetch_short_cover_rows(client, portfolio_id)

    lots_by_ticker: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        ticker = str(row.get("ticker") or "").upper().strip()
        sig = str(row.get("signal") or "").upper().strip()
        qty = int(row.get("quantity") or 0)
        if not ticker or qty <= 0:
            continue
        if sig == "SHORT":
            # Keep closed SHORT rows in FIFO order so their historical COVER row
            # drains them instead of consuming a newer open SHORT lot.
            lots_by_ticker.setdefault(ticker, []).append(
                {
                    "trade_id": str(row.get("id") or ""),
                    "ticker": ticker,
                    "remaining_qty": qty,
                    "entry_price": float(row.get("price") or 0.0),
                    "executed_at": row.get("executed_at"),
                    "already_closed": row.get("realized_pnl") is not None,
                }
            )
        elif sig == "COVER":
            lots = lots_by_ticker.get(ticker, [])
            needed = qty
            while lots and needed > 0:
                oldest = lots[0]
                if oldest["remaining_qty"] <= needed:
                    needed -= oldest["remaining_qty"]
                    lots.pop(0)
                else:
                    oldest["remaining_qty"] -= needed
                    needed = 0

    open_shorts: list[OpenShort] = []
    for lots in lots_by_ticker.values():
        for lot in lots:
            if lot["remaining_qty"] > 0 and lot["trade_id"] and not lot["already_closed"]:
                open_shorts.append(
                    OpenShort(
                        trade_id=lot["trade_id"],
                        ticker=lot["ticker"],
                        quantity=int(lot["remaining_qty"]),
                        entry_price=float(lot["entry_price"]),
                        executed_at=lot["executed_at"],
                    )
                )
    return open_shorts


def reserved_short_notional(open_shorts: list[OpenShort]) -> float:
    """Total entry notional currently committed to open short positions."""
    return sum(s.notional for s in open_shorts)


def deployable_cash_for_portfolio(cash_balance: float, open_shorts: list[OpenShort]) -> float:
    """Cash available for new entries under a 100% gross notional cap."""
    return max(0.0, float(cash_balance) - reserved_short_notional(open_shorts))


def apply_open_shorts_to_metrics(
    portfolio: Any,
    open_shorts: list[OpenShort] | list[dict[str, Any]],
    price_map: dict[str, float],
) -> float:
    """Add open short unrealized PnL to ``portfolio.metrics`` equity and excess liquidity."""
    unrealized = 0.0
    for short in open_shorts:
        if isinstance(short, OpenShort):
            ticker = short.ticker
            entry_px = short.entry_price
            qty = short.quantity
        else:
            ticker = str(short.get("ticker") or "").upper()
            entry_px = float(short.get("price") or 0.0)
            qty = int(short.get("quantity") or 0)
        mark_px = float(price_map.get(ticker) or entry_px)
        unrealized += (entry_px - mark_px) * qty

    metrics = getattr(portfolio, "metrics", None)
    if metrics is not None:
        metrics.total_equity += unrealized
        metrics.excess_liquidity += unrealized
    return unrealized


async def _attest_if_enabled(
    *,
    lane: str,
    ticker: str,
    signal: str,
    trade_id: str,
    client: Any,
    now: datetime | None,
    skip_alpaca_mirror: bool,
) -> None:
    if skip_alpaca_mirror or not ALPACA_ENABLED:
        return
    try:
        await attest_trade(
            lane=lane,
            ticker=ticker,
            signal=signal,
            trade_id=trade_id,
            sb=client,
            submitted_at=now,
        )
    except Exception:
        logger.exception("Inline attestation failed for %s %s %s (%s)", lane, signal, ticker, trade_id)


async def execute_short_entry(
    client: Any,
    portfolio: Any,
    *,
    ticker: str,
    quantity: int,
    price: float,
    reason: str | None = None,
    reasoning_source: str | None = None,
    now: datetime | None = None,
    skip_alpaca_mirror: bool = False,
    open_shorts: list[OpenShort] | None = None,
) -> str | None:
    """Open a ledger-tracked SHORT trade and attest it inline on the secondary account."""
    if not getattr(portfolio, "id", None):
        logger.error("Cannot execute SHORT on uninitialized portfolio.")
        return None
    sym = str(ticker).upper().strip()
    qty = int(quantity)
    px = float(price)
    if not sym or qty <= 0 or not math.isfinite(px) or px <= 0:
        logger.error("REJECTED: Invalid SHORT quantity=%s or price=%s for %s.", qty, px, sym)
        return None

    active_shorts = open_shorts if open_shorts is not None else load_open_shorts(client, portfolio.id)
    available = deployable_cash_for_portfolio(float(portfolio.cash_balance), active_shorts)
    notional = qty * px
    if notional > available + 1e-6:
        logger.error(
            "REJECTED: Cannot short %s %s for $%.2f; deployable cash is $%.2f.",
            qty,
            sym,
            notional,
            available,
        )
        return None

    trade_id = str(uuid4())
    stamp = (now or datetime.now(UTC)).isoformat()
    record: dict[str, Any] = {
        "id": trade_id,
        "portfolio_id": str(portfolio.id),
        "ticker": sym,
        "signal": "SHORT",
        "quantity": qty,
        "price": px,
        "total_cost": notional,
        "executed_at": stamp,
        "reasoning": reason,
        "reasoning_source": reasoning_source,
        "alpaca_status": "NO_MIRROR" if skip_alpaca_mirror else None,
    }
    try:
        client.table("trades").insert(record).execute()
    except Exception:
        logger.exception("Failed inserting SHORT trade for %s %s", portfolio.owner_id, sym)
        return None

    await _attest_if_enabled(
        lane=portfolio.owner_id,
        ticker=sym,
        signal="SHORT",
        trade_id=trade_id,
        client=client,
        now=now,
        skip_alpaca_mirror=skip_alpaca_mirror,
    )
    return trade_id


async def execute_short_cover(
    client: Any,
    portfolio: Any,
    *,
    open_short: OpenShort,
    price: float,
    reason: str | None = None,
    reasoning_source: str | None = None,
    now: datetime | None = None,
    skip_alpaca_mirror: bool = False,
) -> str | None:
    """Close an open SHORT lot with a symmetrical COVER trade and settle PnL into cash."""
    if not getattr(portfolio, "id", None):
        logger.error("Cannot execute COVER on uninitialized portfolio.")
        return None
    px = float(price)
    if open_short.quantity <= 0 or not math.isfinite(px) or px <= 0:
        logger.error(
            "REJECTED: Invalid COVER quantity=%s or price=%s for %s.", open_short.quantity, px, open_short.ticker
        )
        return None

    realized_pnl = (open_short.entry_price - px) * open_short.quantity
    realized_pnl_pct = (
        ((open_short.entry_price - px) / open_short.entry_price) * 100.0 if open_short.entry_price > 0 else 0.0
    )
    cover_id = str(uuid4())
    stamp = (now or datetime.now(UTC)).isoformat()

    cover_record: dict[str, Any] = {
        "id": cover_id,
        "portfolio_id": str(portfolio.id),
        "ticker": open_short.ticker,
        "signal": "COVER",
        "quantity": open_short.quantity,
        "price": px,
        "total_cost": open_short.quantity * px,
        "realized_pnl": realized_pnl,
        "realized_pnl_pct": realized_pnl_pct,
        "executed_at": stamp,
        "reasoning": reason,
        "reasoning_source": reasoning_source,
        "alpaca_status": "NO_MIRROR" if skip_alpaca_mirror else None,
    }
    try:
        client.table("trades").insert(cover_record).execute()
        client.table("trades").update({"realized_pnl": realized_pnl, "realized_pnl_pct": realized_pnl_pct}).eq(
            "id", open_short.trade_id
        ).execute()

        new_cash = max(0.0, float(portfolio.cash_balance) + realized_pnl)
        has_open_longs = bool(getattr(portfolio, "positions", None))
        if not has_open_longs:
            try:
                pos_res = (
                    client.table("portfolio_positions")
                    .select("ticker, quantity")
                    .eq("portfolio_id", str(portfolio.id))
                    .execute()
                )
                pos_rows = getattr(pos_res, "data", None)
                if isinstance(pos_rows, list):
                    has_open_longs = any(int(r.get("quantity") or 0) > 0 for r in pos_rows if isinstance(r, dict))
            except Exception:
                logger.exception(
                    "Could not verify open long positions for %s before updating realized on COVER",
                    portfolio.id,
                )
                has_open_longs = True

        update_payload: dict[str, Any] = {
            "cash_balance": new_cash,
            "buying_power": new_cash,
            "excess_liquidity": new_cash,
            "last_updated_at": datetime.now(UTC).isoformat(),
        }
        if not has_open_longs:
            update_payload["realized"] = new_cash
        client.table("portfolios").update(update_payload).eq("id", str(portfolio.id)).execute()
        portfolio.cash_balance = new_cash
    except Exception:
        logger.exception("Failed executing COVER trade for %s %s", portfolio.owner_id, open_short.ticker)
        return None

    await _attest_if_enabled(
        lane=portfolio.owner_id,
        ticker=open_short.ticker,
        signal="COVER",
        trade_id=cover_id,
        client=client,
        now=now,
        skip_alpaca_mirror=skip_alpaca_mirror,
    )
    return cover_id


def find_open_short_for_cover(cover: dict[str, Any], open_shorts: list[OpenShort]) -> OpenShort | None:
    """Resolve the matching OpenShort lot by trade_id first, then ticker."""
    target_id = str(cover.get("trade_id") or "")
    if target_id:
        for short_lot in open_shorts:
            if short_lot.trade_id == target_id:
                return short_lot
    ticker = str(cover.get("ticker") or "")
    for short_lot in open_shorts:
        if short_lot.ticker == ticker:
            return short_lot
    return None


def can_afford_long_with_shorts(
    cash_balance: float,
    open_shorts: list[OpenShort],
    *,
    shares: int,
    price: float,
) -> bool:
    """Return True if buying shares * price stays within deployable cash after short reserve."""
    order_notional = float(shares) * float(price)
    deployable = deployable_cash_for_portfolio(cash_balance, open_shorts)
    return order_notional <= deployable + 1e-6
