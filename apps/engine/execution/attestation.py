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
PENDING_OPEN = "PENDING_OPEN"
ABANDONED = "ABANDONED"
SUPERSEDED = "SUPERSEDED"
DUPLICATE = "DUPLICATE"
NO_VENUE_EVIDENCE = "NO_MIRROR"
MAX_RECEIPT_ATTEMPTS = 3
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


def session_is_open(now_utc: datetime | None = None) -> bool:
    """Whether the regular session is running. Any doubt reads as closed.

    A market order that reaches Alpaca before the bell is treated as at-the-open and
    expires seconds after 09:30 without filling (seen 2026-12-02: two SPY receipts
    created 09:24 ET, expired 09:30:36 and 09:31:06). Parking the receipt and sending
    it once the session is open is the only way it actually fills.
    """
    try:
        from trading.market_calendar import get_market_calendar

        return bool(get_market_calendar().is_open(now_utc))
    except Exception:
        logger.exception("[Alpaca] Session lookup failed; parking the receipt until the next drain")
        return False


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


def existing_receipt(sb: Any, trade_id: Any) -> dict[str, Any] | None:
    """The receipt already written for this trade, whatever lane string spelled its cid.

    The client_order_id embeds the lane, and two code paths name the same portfolio
    differently (the agent name and its portfolio uuid). On 2026-12-02 that produced two
    one-share SGOV sells 0.87 s apart for one trade — Alpaca has no idempotency on our
    behalf, so the trade id is the only thing both spellings agree on.
    """
    if sb is None or trade_id is None:
        return None
    try:
        res = (
            sb.table("order_attestations")
            .select("client_order_id,status,order_id,attest_qty")
            .eq("trade_id", str(trade_id))
            .eq("kind", "trade")
            .limit(1)
            .execute()
        )
    except Exception:
        logger.exception("[Alpaca] Could not check for an existing receipt on trade %s", trade_id)
        return None
    rows = getattr(res, "data", None) or []
    if not rows:
        return None
    # An ERROR row means our side failed before the venue saw it, so a fresh attempt is
    # the right move; every other status is evidence that an order already exists.
    return rows[0]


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
    force: bool = False,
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
    now = submitted_at or datetime.now(UTC)
    stamp = now.isoformat()

    already = existing_receipt(sb, trade_id)
    if already is not None and already.get("status") != "ERROR":
        logger.info(
            "[Alpaca] Trade %s already has receipt %s (%s); not sending another",
            trade_id,
            already.get("client_order_id"),
            already.get("status"),
        )
        return {
            "status": already.get("status"),
            "order_id": already.get("order_id"),
            "client_order_id": already.get("client_order_id"),
            "side": side,
            "skipped": "already_attested",
        }

    if not force and not session_is_open(now):
        _write_attestation_row(
            sb,
            _row(cid, ticker, side, signal, trade_id, PENDING_OPEN, None, "session closed", None),
        )
        _write_trade_evidence(sb, trade_id, PENDING_OPEN, None, "receipt parked until the session opens", None)
        logger.info("[Alpaca] Receipt parked for %s %s: session closed", side, ticker)
        return {"status": PENDING_OPEN, "order_id": None, "client_order_id": cid, "side": side}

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
    stamp: str | None,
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


def session_open_utc_iso(now_utc: datetime) -> str:
    """UTC ISO for today's opening bell — the oldest receipt worth retrying today."""
    try:
        from core.time_utils import EASTERN_TZ
        from trading.market_calendar import get_market_calendar

        session = get_market_calendar().session_for(now_utc.astimezone(EASTERN_TZ).date())
        if session is not None:
            return session[0].astimezone(UTC).isoformat()
    except Exception:
        logger.exception("[Alpaca] Could not resolve today's open; bounding retries to 00:00 UTC")
    return now_utc.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()


def trading_day_start_utc_iso(now_utc: datetime) -> str:
    """Midnight ET today, in UTC — the oldest leg the unattested sweep may touch.

    The bell is the wrong bound here: the daily lane used to stamp entries an hour
    early (08:30 ET), so a same-day row can legitimately sit before the open.
    """
    try:
        from core.time_utils import EASTERN_TZ

        midnight = now_utc.astimezone(EASTERN_TZ).replace(hour=0, minute=0, second=0, microsecond=0)
        return midnight.astimezone(UTC).isoformat()
    except Exception:
        logger.exception("[Alpaca] Could not resolve the trading day start; using 00:00 UTC")
        return now_utc.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()


def _base_client_order_id(cid: str) -> str:
    """Strip a retry suffix so attempts share one lineage: `...__id` ← `...__id-r2`."""
    head, sep, tail = cid.rpartition("-r")
    return head if sep and tail.isdigit() else cid


async def drain_pending_receipts(
    *,
    sb: Any = None,
    broker: Any = None,
    now_utc: datetime | None = None,
    limit: int = 25,
    max_attempts: int = MAX_RECEIPT_ATTEMPTS,
) -> int:
    """Submit receipts that were parked pre-open, and retry ones the venue dropped.

    Runs only while the session is open. Every attempt keeps its own row (a new
    `-r{n}` client_order_id), so the audit trail shows the retries instead of one row
    silently changing shape. After `max_attempts` the row is marked ABANDONED and the
    trade keeps the venue's reason.
    """
    now = now_utc or datetime.now(UTC)
    if not session_is_open(now):
        return 0

    sb_client = sb if sb is not None else get_supabase_client()
    columns = "client_order_id,trade_id,symbol,side,ledger_signal,status"
    try:
        parked = (
            sb_client.table("order_attestations")
            .select(columns)
            .eq("status", PENDING_OPEN)
            .eq("kind", "trade")
            .limit(limit)
            .execute()
        )
        # Only today's drops are retried: re-sending a receipt for a trade from last
        # week would attest an order at today's price for an event that is long gone.
        dropped = (
            sb_client.table("order_attestations")
            .select(columns)
            .in_("status", ["EXPIRED", "CANCELED"])
            .eq("kind", "trade")
            .gte("submitted_at", session_open_utc_iso(now))
            .limit(limit)
            .execute()
        )
        rows = (getattr(parked, "data", None) or []) + (getattr(dropped, "data", None) or [])
    except Exception:
        logger.exception("[Alpaca] Could not read parked receipts")
        return 0
    if not rows:
        return 0

    broker = broker or AlpacaBroker()
    client = getattr(broker, "client", None) or getattr(broker, "_client", None)
    if client is None:
        return 0

    submitted = 0
    for row in rows:
        base = _base_client_order_id(str(row["client_order_id"]))
        attempts = _attempt_count(sb_client, row) if row.get("trade_id") else _suffix_attempts(base)
        if attempts >= max_attempts:
            _mark_abandoned(sb_client, row["client_order_id"])
            continue
        cid = base if attempts == 0 else f"{base}-r{attempts + 1}"
        result = await _submit(client, row["symbol"], row["side"], ATTEST_QTY, cid)
        stamp = now.isoformat()
        _write_attestation_row(
            sb_client,
            _row(
                cid,
                row["symbol"],
                row["side"],
                row.get("ledger_signal") or row["side"].upper(),
                row.get("trade_id"),
                result["status"],
                result["order_id"],
                result["note"],
                stamp,
            ),
        )
        if result["status"] == "SUBMITTED" and row.get("status") in ("EXPIRED", "CANCELED"):
            # Retire the row this attempt replaces: on 2026-12-02 the drain re-read an
            # EXPIRED row 30 s later and sent a second order for the same trade.
            _mark_superseded(sb_client, row["client_order_id"])
        _write_trade_evidence(
            sb_client, row.get("trade_id"), result["status"], result["order_id"], result["note"], stamp
        )
        submitted += 1
    if submitted:
        logger.info("[Alpaca] Draining receipts: %d submitted at the open/retry", submitted)
    return submitted


def _attempt_count(sb: Any, row: dict[str, Any]) -> int:
    """How many receipt rows already exist for this trade."""
    try:
        res = (
            sb.table("order_attestations")
            .select("client_order_id")
            .eq("trade_id", row["trade_id"])
            .eq("kind", "trade")
            .execute()
        )
        return len(getattr(res, "data", None) or [])
    except Exception:
        logger.exception("[Alpaca] Could not count receipt attempts for %s", row.get("trade_id"))
        return MAX_RECEIPT_ATTEMPTS


def _suffix_attempts(base: str) -> int:
    return 0 if "-r" not in base else int(base.rpartition("-r")[2] or 0)


def _mark_superseded(sb: Any, cid: str) -> None:
    try:
        sb.table("order_attestations").update({"status": SUPERSEDED}).eq("client_order_id", cid).execute()
    except Exception:
        logger.exception("[Alpaca] Could not retire receipt %s", cid)


def _mark_abandoned(sb: Any, cid: str) -> None:
    try:
        sb.table("order_attestations").update({"status": ABANDONED}).eq("client_order_id", cid).execute()
        logger.warning("[Alpaca] Receipt %s abandoned after %d attempts", cid, MAX_RECEIPT_ATTEMPTS)
    except Exception:
        logger.exception("[Alpaca] Could not mark receipt %s abandoned", cid)


async def drain_unattested_trades(
    *,
    sb: Any = None,
    broker: Any = None,
    now_utc: datetime | None = None,
    limit: int = 25,
) -> int:
    """Attest today's legs that were written as NO_MIRROR, one receipt each.

    Every lane now attests — SHORT and COVER included — but five writers still stamp
    `NO_MIRROR` at insert time (bonds, picks, sector, shorts, cash sweep). Converting
    those rows here keeps one code path instead of five, and the session bound means a
    2026-11-19 row is never retro-attested at today's price.
    """
    now = now_utc or datetime.now(UTC)
    if not session_is_open(now):
        return 0

    sb_client = sb if sb is not None else get_supabase_client()
    try:
        res = (
            sb_client.table("trades")
            .select("id,portfolio_id,ticker,signal,executed_at")
            .eq("alpaca_status", NO_VENUE_EVIDENCE)
            .gte("executed_at", trading_day_start_utc_iso(now))
            .lte("executed_at", now.isoformat())
            .limit(limit)
            .execute()
        )
        rows = getattr(res, "data", None) or []
    except Exception:
        logger.exception("[Alpaca] Could not read unattested trades")
        return 0

    attested = 0
    for trade in rows:
        ticker = str(trade.get("ticker") or "").upper()
        if not ticker:
            continue
        result = await attest_trade(
            lane=str(trade.get("portfolio_id") or "sys"),
            ticker=ticker,
            signal=str(trade.get("signal") or ""),
            trade_id=trade["id"],
            broker=broker,
            sb=sb_client,
            submitted_at=now,
        )
        if result.get("status") not in (None, NO_VENUE_EVIDENCE):
            attested += 1
    if attested:
        logger.info("[Alpaca] Attested %d previously unmirrored leg(s)", attested)
    return attested
