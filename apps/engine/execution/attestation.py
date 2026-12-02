"""One-share venue receipts for live ledger trades.

The ledger keeps the real quantity (``trades.quantity`` / recipe JSON). The venue
only ever sees one share per trade, tagged with a ``client_order_id`` that names the
trade, so an outside party can verify that an order was really sent without the
paper account ever drifting into a margin call or running out of cash.

Two kinds of rows land in ``order_attestations``:

* ``kind='trade'``   — one 1-share market order per live ledger trade.
* ``kind='flatten'`` — one order per non-zero venue position inside the closing
  window (15:50 ET .. close), which returns the receipt book to flat each session.

A flatten is deliberately refused outside that window: a DAY market order submitted
after the bell is *accepted* by Alpaca and fills at the next open, which would drift
the account overnight while looking like it was already flat.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

from core.config import logger
from core.db import get_supabase_client
from execution.alpaca_broker import AlpacaBroker, _format_alpaca_error, _is_terminal_rejection

ATTEST_QTY = 1
CLIENT_ORDER_ID_MAX = 128
FLATTEN_PREFIX = "flatten"
FLATTEN_MAX_ATTEMPTS = 3
FLATTEN_LEAD_MINUTES = 10

_BUY_SIGNALS = {"BUY", "COVER", "LONG"}
_SELL_SIGNALS = {"SELL", "SHORT", "EXIT"}


def venue_side(signal: str) -> str:
    """Map a ledger signal onto the venue's ``buy``/``sell`` vocabulary."""
    sig = (signal or "").upper().strip()
    if sig in _BUY_SIGNALS:
        return "buy"
    if sig in _SELL_SIGNALS:
        return "sell"
    raise ValueError(f"Unknown ledger signal {signal!r}: no venue side to attest")


def client_order_id(lane: str, ticker: str, signal: str, trade_id: Any) -> str:
    """Deterministic, parseable id tying a venue order back to one ledger trade.

    ``{lane}__{TICKER}__{SIGNAL}__{trade_id}``. The venue accepts 128 characters
    (production ids run to 81), so anything longer is a local bug and is refused
    here rather than sent and rejected.
    """
    cid = f"{lane}__{str(ticker).upper()}__{str(signal).upper()}__{trade_id}"
    if len(cid) > CLIENT_ORDER_ID_MAX:
        raise ValueError(f"client_order_id is {len(cid)} chars (max {CLIENT_ORDER_ID_MAX}): {cid}")
    return cid


def flatten_client_order_id(ticker: str, day: datetime, seq: int) -> str:
    """``flatten__{TICKER}__{YYYYMMDD}__{seq}`` — seq allows residual passes."""
    cid = f"{FLATTEN_PREFIX}__{str(ticker).upper()}__{day.strftime('%Y%m%d')}__{int(seq)}"
    if len(cid) > CLIENT_ORDER_ID_MAX:
        raise ValueError(f"flatten client_order_id too long: {cid}")
    return cid


def in_flatten_window(now_et: datetime, close_et: datetime) -> bool:
    """True inside ``[close - 10min, close)`` — the only window a flatten may use."""
    window_start = close_et - timedelta(minutes=FLATTEN_LEAD_MINUTES)
    return window_start <= now_et < close_et


def _market_request(ticker: str, side: str, qty: int, cid: str) -> Any:
    from alpaca.trading.enums import OrderSide, TimeInForce
    from alpaca.trading.requests import MarketOrderRequest

    return MarketOrderRequest(
        symbol=str(ticker).upper(),
        qty=int(qty),
        side=OrderSide.BUY if side == "buy" else OrderSide.SELL,
        time_in_force=TimeInForce.DAY,
        client_order_id=cid,
    )


async def _submit(client: Any, ticker: str, side: str, qty: int, cid: str) -> dict[str, Any]:
    """Submit one market order; never raises. Returns status/order_id/note."""
    try:
        order = await asyncio.to_thread(client.submit_order, _market_request(ticker, side, qty, cid))
        return {"status": "SUBMITTED", "order_id": str(getattr(order, "id", "") or "") or None, "note": None}
    except Exception as exc:  # APIError included; the caller records evidence either way
        terminal = _is_terminal_rejection(exc) if hasattr(exc, "status_code") else False
        status = "REJECTED" if terminal else "ERROR"
        note = _format_alpaca_error(exc)
        logger.warning("[Alpaca] Receipt %s %s x%d -> %s: %s", side, ticker, qty, status, note)
        return {"status": status, "order_id": None, "note": note}


def _write_trade_evidence(
    sb: Any,
    trade_id: Any,
    status: str,
    order_id: str | None,
    note: str | None,
    submitted_at: str | None,
) -> bool:
    """Persist the venue outcome on the trade row (never rolls the ledger back)."""
    if sb is None or trade_id is None:
        return False
    payload: dict[str, Any] = {"alpaca_status": status}
    if status != "DISABLED":
        payload["alpaca_order_id"] = order_id
    if submitted_at:
        payload["alpaca_submitted_at"] = submitted_at
    if note:
        payload["alpaca_note"] = note
    try:
        sb.table("trades").update(payload).eq("id", str(trade_id)).execute()
        return True
    except Exception:
        logger.exception("[Alpaca] Failed to persist attestation for trade %s", trade_id)
        return False


def _write_attestation_row(sb: Any, row: dict[str, Any]) -> None:
    if sb is None:
        return
    try:
        sb.table("order_attestations").upsert(row, on_conflict="client_order_id").execute()
    except Exception:
        logger.exception("[Alpaca] Failed to write attestation row %s", row.get("client_order_id"))


async def attest_trade(
    *,
    lane: str,
    ticker: str,
    signal: str,
    trade_id: Any = None,
    suffix: str | None = None,
    broker: Any = None,
    client: Any = None,
    sb: Any = None,
    submitted_at: datetime | None = None,
) -> dict[str, Any]:
    """Send the 1-share receipt for one live ledger trade.

    ``trade_id`` identifies a ``trades`` row; recipe fills have no such row, so they
    pass a deterministic ``suffix`` (the slot key) instead. Returns
    ``{status, order_id, client_order_id, side}``. The ledger is never rolled back:
    a rejection is evidence, and the row keeps it.
    """
    side = venue_side(signal)
    discriminator = trade_id if trade_id is not None else suffix
    if discriminator is None:
        raise ValueError("attest_trade requires trade_id or suffix to identify the event")
    cid = client_order_id(lane, ticker, signal, discriminator)
    stamp = (submitted_at or datetime.now(UTC)).isoformat()

    broker = broker or (None if client is not None else AlpacaBroker())
    if client is None:
        client = getattr(broker, "client", None) or getattr(broker, "_client", None)

    if client is None:
        _write_trade_evidence(sb, trade_id, "DISABLED", None, None, None)
        _write_attestation_row(
            sb,
            _row(cid, ticker, side, signal, trade_id, "DISABLED", None, None, stamp),
        )
        return {"status": "DISABLED", "order_id": None, "client_order_id": cid, "side": side}

    result = await _submit(client, ticker, side, ATTEST_QTY, cid)
    _write_trade_evidence(sb, trade_id, result["status"], result["order_id"], result["note"], stamp)
    _write_attestation_row(
        sb,
        _row(cid, ticker, side, signal, trade_id, result["status"], result["order_id"], result["note"], stamp),
    )
    return {**result, "client_order_id": cid, "side": side}


def _row(
    cid: str,
    ticker: str,
    side: str,
    signal: str,
    trade_id: Any,
    status: str,
    order_id: str | None,
    note: str | None,
    stamp: str,
    *,
    kind: str = "trade",
    qty: int = ATTEST_QTY,
) -> dict[str, Any]:
    return {
        "client_order_id": cid,
        "trade_id": str(trade_id) if trade_id is not None else None,
        "symbol": str(ticker).upper(),
        "side": side,
        "ledger_signal": str(signal).upper(),
        "attest_qty": int(qty),
        "status": status,
        "kind": kind,
        "order_id": order_id,
        "submitted_at": stamp,
        "raw": {"note": note} if note else None,
    }


async def flatten_receipts(
    *,
    broker: Any = None,
    sb: Any = None,
    now_utc: datetime | None = None,
    max_attempts: int = FLATTEN_MAX_ATTEMPTS,
) -> list[dict[str, Any]]:
    """Return every non-zero venue position to flat, at most ``max_attempts`` per ticker."""
    broker = broker or AlpacaBroker()
    client = getattr(broker, "client", None) or getattr(broker, "_client", None)
    if client is None:
        return []

    now = now_utc or datetime.now(UTC)
    positions = await asyncio.to_thread(client.get_all_positions)
    if not positions:
        return []

    sb_client = sb if sb is not None else get_supabase_client()
    used = _flatten_attempts(sb_client, now)
    results: list[dict[str, Any]] = []

    for pos in positions:
        ticker = str(getattr(pos, "symbol", "") or "").upper()
        try:
            qty = int(float(getattr(pos, "qty", 0) or 0))
        except (TypeError, ValueError):
            continue
        if not ticker or qty == 0:
            continue
        seq = used.get(ticker, 0) + 1
        if seq > max_attempts:
            logger.warning("[Alpaca] Flatten %s already attempted %d times today", ticker, used[ticker])
            continue
        side = "sell" if qty > 0 else "buy"
        cid = flatten_client_order_id(ticker, now, seq)
        result = await _submit(client, ticker, side, abs(qty), cid)
        stamp = now.isoformat()
        _write_attestation_row(
            sb_client,
            _row(
                cid,
                ticker,
                side,
                "FLATTEN",
                None,
                result["status"],
                result["order_id"],
                result["note"],
                stamp,
                kind="flatten",
                qty=abs(qty),
            ),
        )
        logger.info("[Alpaca] Flatten %s %s x%d -> %s", side, ticker, abs(qty), result["status"])
        results.append({**result, "ticker": ticker, "qty": abs(qty), "client_order_id": cid})
    return results


def _flatten_attempts(sb: Any, day: datetime) -> dict[str, int]:
    """How many flatten orders each ticker already has for the given session day."""
    if sb is None:
        return {}
    day_key = day.strftime("%Y%m%d")
    try:
        res = (
            sb.table("order_attestations")
            .select("symbol,client_order_id")
            .eq("kind", "flatten")
            .like("client_order_id", f"{FLATTEN_PREFIX}__%__{day_key}__%")
            .execute()
        )
    except Exception:
        logger.exception("[Alpaca] Failed to read today's flatten attempts")
        return {}
    counts: dict[str, int] = {}
    for row in getattr(res, "data", None) or []:
        symbol = str(row.get("symbol", "")).upper()
        if symbol:
            counts[symbol] = counts.get(symbol, 0) + 1
    return counts
