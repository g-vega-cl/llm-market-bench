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
from core.db import get_db_client
from execution.alpaca_broker import AlpacaBroker, _format_alpaca_error, _is_terminal_rejection
from execution.receipt_book import (
    RECEIPT_UNKNOWN,
    SUBMITTING,
    claim_receipt,
    existing_receipt,
    lane_for_trade,
)
from execution.receipt_book import write_row as _write_attestation_row
from execution.venue_side import PRIMARY, account_for, account_for_side, venue_side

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
# The flatten must not run while the exit families are submitting: it sends the opposite
# side by definition. The last family out is the intraday one at close-3 (15:57); 150 s
# puts the first flatten tick at 15:57:30, clear of those market orders' ~2 s life, while
# still leaving two and a half minutes before the bell.
FLATTEN_LEAD_SECONDS = 150
# A leg younger than this may belong to a lane that is still submitting its own mirror: the
# ledger row is visible the instant it is inserted, so attesting it inside this window puts a
# second order on the venue for one trade (measured insert -> submit: 1.2 s typical, 10 s
# worst). 60 s is 6x the worst case and still short enough that a leg stamped at the 15:57
# picks close is claimable at 15:58 with two 30 s drain ticks left before the bell. A longer
# grace is not free: the session gate closes at 16:00, so every second of grace is a second
# of the close window the sweep can never claim.
UNATTESTED_GRACE_SECONDS = 60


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


def flatten_client_order_id(ticker: str, day: datetime, seq: int, account: str = "A") -> str:
    """``flatten__{TICKER}__{YYYYMMDD}__{A|B}__{seq}`` — account and residual pass.

    The account segment is not cosmetic: ``client_order_id`` is UNIQUE and the row is
    upserted on it, so without it the second account's flatten overwrites the first's
    evidence and the audit reads a flatten that never happened.
    """
    cid = f"{FLATTEN_PREFIX}__{str(ticker).upper()}__{day.strftime('%Y%m%d')}__{account}__{int(seq)}"
    if len(cid) > CLIENT_ORDER_ID_MAX:
        raise ValueError(f"flatten client_order_id too long: {cid}")
    return cid


def in_flatten_window(now_et: datetime, close_et: datetime) -> bool:
    """True inside ``[close - 150s, close)`` — after the 15:57 intraday exits, before the bell."""
    window_start = close_et - timedelta(seconds=FLATTEN_LEAD_SECONDS)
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


async def attest_trade(
    *,
    lane: str,
    ticker: str,
    signal: str,
    trade_id: Any = None,
    suffix: str | None = None,
    broker: Any = None,
    sb: Any = None,
    submitted_at: datetime | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Send the 1-share receipt for one live ledger trade.

    ``trade_id`` identifies a ``trades`` row; recipe fills have no such row, so they
    pass a deterministic ``suffix`` (the slot key) instead. Returns
    ``{status, order_id, client_order_id, side}``. The ledger is never rolled back:
    a rejection is evidence, and the row keeps it.

    The account is chosen by the signal's side — buys to the primary, sells to the
    secondary — never by the caller, so a caller cannot smuggle a raw client in.
    """
    side = venue_side(signal)
    discriminator = trade_id if trade_id is not None else suffix
    if discriminator is None:
        raise ValueError("attest_trade requires trade_id or suffix to identify the event")
    cid = client_order_id(lane, ticker, signal, discriminator)
    now = submitted_at or datetime.now(UTC)
    stamp = now.isoformat()

    if sb is None:
        # A caller that passes no book (Portfolio.execute_trade does) used to send the order
        # and write nothing: no receipt row, no trade evidence, so the unattested sweep saw
        # the same trade 60 s later and sent a second one-share order. The claim only means
        # something if there is a book to write it to, so resolve the shared client here.
        try:
            sb = get_db_client()
        except Exception:
            logger.exception("[Alpaca] No receipt book available for trade %s; refusing to send", trade_id)
            return {
                "status": RECEIPT_UNKNOWN,
                "order_id": None,
                "client_order_id": cid,
                "side": side,
                "skipped": "receipt_unreadable",
            }

    already = existing_receipt(sb, trade_id)
    if already is not None and already.get("status") == RECEIPT_UNKNOWN:
        logger.warning("[Alpaca] Receipt for trade %s unreadable; refusing to send another", trade_id)
        return {
            "status": RECEIPT_UNKNOWN,
            "order_id": None,
            "client_order_id": cid,
            "side": side,
            "skipped": "receipt_unreadable",
        }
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

    broker = broker or AlpacaBroker()
    venue_client = (
        broker.client_for_side(side)
        if hasattr(broker, "client_for_side")
        else (getattr(broker, "client", None) or getattr(broker, "_client", None))
    )
    venue_account = getattr(broker, "account_for_side", lambda _s: None)(side)

    # Claim the row before the order: the guard read above can miss a row another caller
    # wrote a moment ago (or never wrote at all), and the venue cannot undo a second fill.
    will_submit = force or session_is_open(now)
    initial = SUBMITTING if will_submit else PENDING_OPEN
    if not claim_receipt(
        sb,
        _row(cid, ticker, side, signal, trade_id, initial, None, None, None, venue_account=venue_account),
        replace=bool(already is not None and already.get("status") == "ERROR"),
    ):
        logger.warning("[Alpaca] Receipt %s already claimed by another caller; not sending another", cid)
        return {
            "status": initial,
            "order_id": None,
            "client_order_id": cid,
            "side": side,
            "skipped": "already_claimed",
        }

    if not will_submit:
        _write_trade_evidence(sb, trade_id, PENDING_OPEN, None, "receipt parked until the session opens", None)
        logger.info("[Alpaca] Receipt parked for %s %s: session closed", side, ticker)
        return {
            "status": PENDING_OPEN,
            "order_id": None,
            "client_order_id": cid,
            "side": side,
            "venue_account": venue_account,
        }

    if venue_client is None:
        # Fail closed. Sending a sell to the primary restores the exact collision this
        # change removes, so a missing secondary is a refusal, not a fallback.
        configured = bool(getattr(broker, "clients", None))
        status = "REJECTED" if configured else "DISABLED"
        note = f"no {account_for(signal)} account configured" if configured else None
        if note:
            logger.warning("[Alpaca] Receipt %s %s refused: %s", side, ticker, note)
        _write_trade_evidence(sb, trade_id, status, None, note, None)
        _write_attestation_row(
            sb,
            _row(
                cid,
                ticker,
                side,
                signal,
                trade_id,
                status,
                None,
                note,
                stamp,
                venue_account=venue_account,
            ),
        )
        return {"status": status, "order_id": None, "client_order_id": cid, "side": side, "note": note}

    result = await _submit(venue_client, ticker, side, ATTEST_QTY, cid)
    _write_trade_evidence(sb, trade_id, result["status"], result["order_id"], result["note"], stamp)
    _write_attestation_row(
        sb,
        _row(
            cid,
            ticker,
            side,
            signal,
            trade_id,
            result["status"],
            result["order_id"],
            result["note"],
            stamp,
            venue_account=venue_account,
        ),
    )
    return {**result, "client_order_id": cid, "side": side, "venue_account": venue_account}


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
    venue_account: str | None = None,
) -> dict[str, Any]:
    return {
        "client_order_id": cid,
        "trade_id": str(trade_id) if trade_id is not None else None,
        "symbol": str(ticker).upper(),
        "side": side,
        "ledger_signal": str(signal).upper(),
        "attest_qty": int(qty),
        "venue_account": venue_account,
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
    """Return every non-zero venue position to flat, one account at a time.

    A flatten must send the opposite side to close, so it is the one order that can
    recreate the wash-trade condition. Three things keep it safe: it runs only after
    the last exit family (``[close-150s, close)``), it cancels and re-reads that
    account's open orders for the symbol before submitting, and its budget and
    client_order_id both carry the account so two accounts cannot starve or
    overwrite each other.
    """
    broker = broker or AlpacaBroker()
    clients: dict[str, Any] = dict(getattr(broker, "clients", None) or {})
    if not clients:
        single = getattr(broker, "client", None) or getattr(broker, "_client", None)
        if single is not None:
            clients = {PRIMARY: single}
    if not clients:
        logger.warning("[Alpaca] Flatten skipped: no venue clients configured")
        return []

    if hasattr(broker, "verify_accounts"):
        try:
            # The flatten budget is keyed by account number, so it must be known before
            # any row is read or written.
            await broker.verify_accounts()
        except Exception:
            logger.exception("[Alpaca] Flatten: account verification failed; budgeting by label")

    now = now_utc or datetime.now(UTC)
    sb_client = sb if sb is not None else get_db_client()
    used = _flatten_attempts(sb_client, now)
    results: list[dict[str, Any]] = []

    for label, client in clients.items():
        if client is None:
            continue
        account_number = getattr(broker, "account_for_side", lambda _s: None)(_side_for_label(label))
        budget_key = str(account_number or label)
        try:
            positions = await asyncio.to_thread(client.get_all_positions)
        except Exception:
            logger.exception("[Alpaca] Could not read %s positions for the flatten", label)
            continue

        for pos in positions:
            ticker = str(getattr(pos, "symbol", "") or "").upper()
            try:
                qty = int(float(getattr(pos, "qty", 0) or 0))
            except (TypeError, ValueError):
                continue
            if not ticker or qty == 0:
                continue

            seq = used.get((budget_key, ticker), 0) + 1
            if seq > max_attempts:
                logger.warning(
                    "[Alpaca] Flatten %s on %s already attempted %d times today",
                    ticker,
                    budget_key,
                    used[(budget_key, ticker)],
                )
                continue

            side = "sell" if qty > 0 else "buy"
            leftover = await _cancel_open_orders_for_symbol(client, ticker)
            if leftover:
                logger.error(
                    "[Alpaca] Flatten %s on %s skipped: %d open order(s) still live",
                    ticker,
                    budget_key,
                    leftover,
                )
                continue

            cid = flatten_client_order_id(ticker, now, seq, "A" if label == PRIMARY else "B")
            result = await _submit(client, ticker, side, abs(qty), cid)
            used[(budget_key, ticker)] = seq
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
                    now.isoformat(),
                    kind="flatten",
                    qty=abs(qty),
                    venue_account=account_number,
                ),
            )
            logger.info(
                "[Alpaca] Flatten %s %s x%d on %s -> %s",
                side,
                ticker,
                abs(qty),
                budget_key,
                result["status"],
            )
            results.append(
                {
                    **result,
                    "ticker": ticker,
                    "qty": abs(qty),
                    "client_order_id": cid,
                    "venue_account": account_number,
                }
            )
    if not results:
        # Nothing submitted is a state worth naming: on 2026-12-10/11 the same silence also
        # meant "this function was never reached", and the two are indistinguishable in the log.
        logger.info("[Alpaca] Flatten: no non-zero venue position to submit")
    return results


def _side_for_label(label: str) -> str:
    return "buy" if label == PRIMARY else "sell"


async def _cancel_open_orders_for_symbol(client: Any, ticker: str) -> int:
    """Cancel every open order for ``ticker`` on one account and re-read to confirm."""
    try:
        from alpaca.trading.enums import QueryOrderStatus
        from alpaca.trading.requests import GetOrdersRequest

        req = GetOrdersRequest(status=QueryOrderStatus.OPEN, symbols=[ticker])
        open_orders = await asyncio.to_thread(client.get_orders, filter=req)
        for order in open_orders:
            await asyncio.to_thread(client.cancel_order_by_id, order.id)
        if not open_orders:
            return 0
        remaining = await asyncio.to_thread(client.get_orders, filter=req)
        return len(remaining or [])
    except Exception:
        logger.exception("[Alpaca] Could not cancel open orders for %s before flattening", ticker)
        return 1


def _flatten_attempts(sb: Any, day: datetime) -> dict[tuple[str, str], int]:
    """How many flatten orders each (account, ticker) already has for the session day."""
    if sb is None:
        return {}
    day_key = day.strftime("%Y%m%d")
    try:
        res = (
            sb.table("order_attestations")
            .select("symbol,client_order_id,venue_account")
            .eq("kind", "flatten")
            .like("client_order_id", f"{FLATTEN_PREFIX}__%__{day_key}__%")
            .execute()
        )
    except Exception:
        logger.exception("[Alpaca] Failed to read today's flatten attempts")
        return {}
    counts: dict[tuple[str, str], int] = {}
    for row in getattr(res, "data", None) or []:
        symbol = str(row.get("symbol", "")).upper()
        account = str(row.get("venue_account") or "")
        if symbol:
            counts[(account, symbol)] = counts.get((account, symbol), 0) + 1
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

    sb_client = sb if sb is not None else get_db_client()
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
    if not (getattr(broker, "clients", None) or getattr(broker, "client", None) or getattr(broker, "_client", None)):
        return 0

    submitted = 0
    for row in rows:
        side = str(row.get("side") or "")
        client = (
            broker.client_for_side(side)
            if hasattr(broker, "client_for_side")
            else (getattr(broker, "client", None) or getattr(broker, "_client", None))
        )
        if client is None:
            # Fail closed, and record it. Leaving the row PENDING_OPEN would retry this
            # warning every drain for eternity and never tell the audit why no order
            # exists; a REJECTED row is the same evidence the submit path writes.
            note = f"no {account_for_side(side)} account configured"
            _write_attestation_row(
                sb_client,
                _row(
                    str(row["client_order_id"]),
                    row["symbol"],
                    side,
                    row.get("ledger_signal") or side.upper(),
                    row.get("trade_id"),
                    "REJECTED",
                    None,
                    note,
                    now.isoformat(),
                    venue_account=getattr(broker, "account_for_side", lambda _s: None)(side),
                ),
            )
            _write_trade_evidence(sb_client, row.get("trade_id"), "REJECTED", None, note, now.isoformat())
            logger.warning("[Alpaca] Cannot drain %s: %s", row.get("client_order_id"), note)
            continue
        base = _base_client_order_id(str(row["client_order_id"]))
        attempts = _attempt_count(sb_client, row) if row.get("trade_id") else _suffix_attempts(base)
        if attempts >= max_attempts:
            _mark_abandoned(sb_client, row["client_order_id"])
            continue
        cid = base if attempts == 0 else f"{base}-r{attempts + 1}"
        result = await _submit(client, row["symbol"], side, ATTEST_QTY, cid)
        stamp = now.isoformat()
        _write_attestation_row(
            sb_client,
            _row(
                cid,
                row["symbol"],
                side,
                row.get("ledger_signal") or side.upper(),
                row.get("trade_id"),
                result["status"],
                result["order_id"],
                result["note"],
                stamp,
                venue_account=getattr(broker, "account_for_side", lambda _s: None)(side),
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
    """Attest today's legs written as NO_MIRROR, or with no broker status at all.

    Every lane now attests — SHORT and COVER included — but five writers still stamp
    `NO_MIRROR` at insert time (bonds, picks, sector, shorts, cash sweep). Converting
    those rows here keeps one code path instead of five, and the session bound means a
    2026-11-19 row is never retro-attested at today's price.

    `NULL` status is the second pass, and it is not cosmetic: a lane that inserts without
    any status is invisible to a `NO_MIRROR`-only selector, so the row stayed `NULL` for
    the life of the trade (SPY BUY, 2026-12-04). The upper bound on both passes is the
    double-order guard in `UNATTESTED_GRACE_SECONDS`.
    """
    now = now_utc or datetime.now(UTC)
    if not session_is_open(now):
        return 0

    sb_client = sb if sb is not None else get_db_client()
    rows = _unattested_rows(sb_client, now, limit)

    attested = 0
    for trade in rows:
        ticker = str(trade.get("ticker") or "").upper()
        if not ticker:
            continue
        lane = lane_for_trade(sb_client, trade)
        if lane is None:
            continue
        result = await attest_trade(
            lane=lane,
            ticker=ticker,
            signal=str(trade.get("signal") or ""),
            trade_id=trade["id"],
            broker=broker,
            sb=sb_client,
            submitted_at=now,
        )
        # A leg another caller already attested (or claimed) sends nothing: counting it made
        # the sweep log "Attested N" every 30 s for a trade it never touched.
        if result.get("status") not in (None, NO_VENUE_EVIDENCE, RECEIPT_UNKNOWN) and not result.get("skipped"):
            attested += 1
    if attested:
        logger.info("[Alpaca] Attested %d previously unmirrored leg(s)", attested)
    return attested


def _unattested_rows(sb_client: Any, now: datetime, limit: int) -> list[dict[str, Any]]:
    """Rows this sweep may claim: today's, older than the grace, `NO_MIRROR` or `NULL`.

    Two passes rather than one `or=()` filter: each status has its own index path, and a
    fake that narrows on `eq` still proves the selector in tests. Each pass gets the full
    `limit`, so a 25-leg NO_MIRROR day cannot starve the NULL class this sweep was widened
    to catch.
    """
    oldest = trading_day_start_utc_iso(now)
    newest = (now - timedelta(seconds=UNATTESTED_GRACE_SECONDS)).isoformat()
    rows: list[dict[str, Any]] = []
    for status in (NO_VENUE_EVIDENCE, None):
        try:
            query = (
                sb_client.table("trades")
                .select("id,portfolio_id,ticker,signal,executed_at")
                .gte("executed_at", oldest)
                .lte("executed_at", newest)
                .order("executed_at", desc=False)
                .limit(limit)
            )
            query = query.eq("alpaca_status", status) if status else query.is_("alpaca_status", "null")
            res = query.execute()
        except Exception:
            logger.exception("[Alpaca] Could not read unattested trades")
            continue
        rows.extend(getattr(res, "data", None) or [])
    return rows
