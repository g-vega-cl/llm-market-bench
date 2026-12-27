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


_QTY_EPSILON = 1e-9


def _normalize_short_qty(value: Any) -> int | float:
    """Normalize a positive short/cover quantity while preserving up to 8 fractional decimals."""
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return 0
    if not math.isfinite(parsed) or parsed <= _QTY_EPSILON:
        return 0
    rounded = round(parsed, 8)
    return int(rounded) if rounded.is_integer() else rounded


@dataclass(frozen=True)
class OpenShort:
    """FIFO-resolved open SHORT entry lot from the ``trades`` ledger."""

    trade_id: str
    ticker: str
    quantity: int | float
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
        qty = float(_normalize_short_qty(row.get("quantity") or 0))
        if not ticker or qty <= _QTY_EPSILON:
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
            while lots and needed > _QTY_EPSILON:
                oldest = lots[0]
                if oldest["remaining_qty"] <= needed + _QTY_EPSILON:
                    needed = max(0.0, needed - oldest["remaining_qty"])
                    lots.pop(0)
                else:
                    oldest["remaining_qty"] = round(oldest["remaining_qty"] - needed, 8)
                    needed = 0.0

    open_shorts: list[OpenShort] = []
    for lots in lots_by_ticker.values():
        for lot in lots:
            if lot["remaining_qty"] > _QTY_EPSILON and lot["trade_id"] and not lot["already_closed"]:
                open_shorts.append(
                    OpenShort(
                        trade_id=lot["trade_id"],
                        ticker=lot["ticker"],
                        quantity=_normalize_short_qty(lot["remaining_qty"]),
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
            qty = float(short.quantity)
        else:
            ticker = str(short.get("ticker") or "").upper()
            entry_px = float(short.get("price") or 0.0)
            qty = float(short.get("quantity") or 0.0)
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


def _rpc_payload(response: Any) -> dict[str, Any] | None:
    """Extract a dict payload from a PostgREST JSONB RPC response."""
    data = getattr(response, "data", None)
    if isinstance(data, list):
        data = data[0] if data else None
    return data if isinstance(data, dict) else None


def _is_missing_rpc_error(exc: Exception) -> bool:
    text = str(exc)
    return "PGRST202" in text or "42883" in text or "does not exist" in text


async def execute_short_entry(
    client: Any,
    portfolio: Any,
    *,
    ticker: str,
    quantity: int | float,
    price: float,
    reason: str | None = None,
    reasoning_source: str | None = None,
    reasoning_trace: str | None = None,
    now: datetime | None = None,
    skip_alpaca_mirror: bool = False,
    open_shorts: list[OpenShort] | None = None,
) -> str | None:
    """Open a ledger-tracked SHORT trade atomically via Postgres RPC and attest it inline."""
    if not getattr(portfolio, "id", None):
        logger.error("Cannot execute SHORT on uninitialized portfolio.")
        return None
    sym = str(ticker).upper().strip()
    qty = _normalize_short_qty(quantity)
    px = float(price)
    if not sym or qty <= 0 or not math.isfinite(px) or px <= 0:
        logger.error("REJECTED: Invalid SHORT quantity=%s or price=%s for %s.", qty, px, sym)
        return None

    trade_id = str(uuid4())
    stamp = (now or datetime.now(UTC)).isoformat()
    params: dict[str, Any] = {
        "p_portfolio_id": str(portfolio.id),
        "p_trade_id": trade_id,
        "p_ticker": sym,
        "p_quantity": qty,
        "p_price": px,
        "p_executed_at": stamp,
        "p_alpaca_status": "NO_MIRROR" if skip_alpaca_mirror else None,
        "p_reasoning": reason,
        "p_reasoning_source": reasoning_source,
    }
    if reasoning_trace is not None:
        params["p_reasoning_trace"] = reasoning_trace
    try:
        payload = _rpc_payload(client.rpc("open_system_short", params).execute())
    except Exception as exc:
        if _is_missing_rpc_error(exc):
            logger.error(
                "open_system_short RPC is missing; apply db/migrations/20261225130000_atomic_system_short_ops.sql"
            )
            return None
        logger.exception("Failed executing open_system_short RPC for %s %s", portfolio.owner_id, sym)
        return None

    if not payload:
        logger.error("open_system_short returned empty or invalid payload for %s %s", portfolio.owner_id, sym)
        return None
    if not payload.get("ok"):
        logger.error(
            "REJECTED: Cannot short %s %s (%s; available=%s, notional=%s).",
            qty,
            sym,
            payload.get("reason"),
            payload.get("available"),
            payload.get("notional"),
        )
        return None

    resolved_id = str(payload.get("trade_id") or trade_id)
    if not payload.get("already"):
        await _attest_if_enabled(
            lane=portfolio.owner_id,
            ticker=sym,
            signal="SHORT",
            trade_id=resolved_id,
            client=client,
            now=now,
            skip_alpaca_mirror=skip_alpaca_mirror,
        )
    return resolved_id


def _numeric_or(value: Any, fallback: float) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return fallback
    return parsed if math.isfinite(parsed) else fallback


async def execute_short_cover(
    client: Any,
    portfolio: Any,
    *,
    open_short: OpenShort,
    price: float,
    reason: str | None = None,
    reasoning_source: str | None = None,
    reasoning_trace: str | None = None,
    now: datetime | None = None,
    skip_alpaca_mirror: bool = False,
) -> str | None:
    """Close an open SHORT lot atomically via Postgres RPC and settle PnL into cash."""
    if not getattr(portfolio, "id", None):
        logger.error("Cannot execute COVER on uninitialized portfolio.")
        return None
    qty = _normalize_short_qty(open_short.quantity)
    px = float(price)
    if qty <= 0 or not math.isfinite(px) or px <= 0:
        logger.error(
            "REJECTED: Invalid COVER quantity=%s or price=%s for %s.", open_short.quantity, px, open_short.ticker
        )
        return None

    cover_id = str(uuid4())
    stamp = (now or datetime.now(UTC)).isoformat()
    params: dict[str, Any] = {
        "p_portfolio_id": str(portfolio.id),
        "p_cover_trade_id": cover_id,
        "p_short_trade_id": str(open_short.trade_id),
        "p_ticker": open_short.ticker,
        "p_quantity": qty,
        "p_price": px,
        "p_executed_at": stamp,
        "p_alpaca_status": "NO_MIRROR" if skip_alpaca_mirror else None,
        "p_reasoning": reason,
        "p_reasoning_source": reasoning_source,
    }
    if reasoning_trace is not None:
        params["p_reasoning_trace"] = reasoning_trace
    try:
        payload = _rpc_payload(client.rpc("close_system_short", params).execute())
    except Exception as exc:
        if _is_missing_rpc_error(exc):
            logger.error(
                "close_system_short RPC is missing; apply db/migrations/20261225130000_atomic_system_short_ops.sql"
            )
            return None
        logger.exception("Failed executing close_system_short RPC for %s %s", portfolio.owner_id, open_short.ticker)
        return None

    if not payload:
        logger.error(
            "close_system_short returned empty or invalid payload for %s %s", portfolio.owner_id, open_short.ticker
        )
        return None
    if not payload.get("ok"):
        logger.warning(
            "SKIPPED COVER for %s %s (%s): %s",
            portfolio.owner_id,
            open_short.ticker,
            open_short.trade_id,
            payload.get("reason"),
        )
        return None

    fallback_cash = float(portfolio.cash_balance) + (open_short.entry_price - px) * open_short.quantity
    portfolio.cash_balance = _numeric_or(payload.get("cash_balance"), fallback_cash)
    resolved_id = str(payload.get("trade_id") or cover_id)
    if not payload.get("already"):
        await _attest_if_enabled(
            lane=portfolio.owner_id,
            ticker=open_short.ticker,
            signal="COVER",
            trade_id=resolved_id,
            client=client,
            now=now,
            skip_alpaca_mirror=skip_alpaca_mirror,
        )
    return resolved_id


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
