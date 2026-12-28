"""One-share venue receipts for live ledger trades.

The ledger keeps the real quantity (``trades.quantity`` / recipe JSON). The venue
only ever sees one share per trade, tagged with a ``client_order_id`` that names the
trade, so an outside party can verify that an order was really sent without the
paper account ever drifting into a margin call or running out of cash.

Two kinds of rows land in ``order_attestations``:

* ``kind='trade'``   — one 1-share market order per live ledger trade.
* ``kind='flatten'`` — one order per non-zero venue position inside the closing
  window (close - 150s .. close, i.e. 15:57:30 ET .. 16:00 ET on regular days),
  which returns the receipt book to flat each session.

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
from execution.flatten import flatten_receipts  # noqa: F401 - re-exported API
from execution.mirror_alerts import (  # noqa: F401 - re-exported API
    ALERT_SLOT_CLOSE,
    ALERT_SLOT_FIRST,
    alert_unmirrored_session,
    enqueue_mirror_alert,
)
from execution.receipt_book import (
    RECEIPT_UNKNOWN,
    SUBMITTING,
    claim_receipt,
    existing_receipt,
    lane_for_trade,
)
from execution.receipt_book import write_row as _write_attestation_row
from execution.shortability import not_shortable
from execution.venue_side import account_for, venue_side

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


def _market_request(ticker: str, side: str, qty: int | float, cid: str) -> Any:
    from alpaca.trading.enums import OrderSide, TimeInForce
    from alpaca.trading.requests import MarketOrderRequest

    sym = str(ticker).upper()
    is_crypto = "/" in sym
    return MarketOrderRequest(
        symbol=sym,
        qty=float(qty) if is_crypto else int(qty),
        side=OrderSide.BUY if side == "buy" else OrderSide.SELL,
        time_in_force=TimeInForce.GTC if is_crypto else TimeInForce.DAY,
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
        if status in ("PENDING_OPEN", SUBMITTING, "SUBMITTED", "ERROR"):
            existing = sb.table("trades").select("alpaca_status").eq("id", str(trade_id)).limit(1).execute()
            existing_rows = getattr(existing, "data", None)
            if (
                isinstance(existing_rows, list)
                and existing_rows
                and isinstance(existing_rows[0], dict)
                and str(existing_rows[0].get("alpaca_status") or "").upper() == "FILLED"
            ):
                logger.info("[Alpaca] Preserving FILLED status on trade %s (ignoring %s)", trade_id, status)
                return False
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
    now = submitted_at or datetime.now(UTC)
    stamp = now.isoformat()
    cid = client_order_id(lane, ticker, signal, discriminator)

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
    if already is not None and already.get("client_order_id"):
        # Adopt the cid the row already has. A pending-receipt retry mints base-r2/-r3,
        # and claiming a rebuilt base cid matches no row, so the retry would no-op
        # forever. This is the only place the two spellings meet.
        cid = str(already["client_order_id"])
        if already.get("order_id") and already.get("status") not in (RECEIPT_UNKNOWN, "ERROR"):
            # Heal a trade row a lane left ERROR/NULL after the venue accepted the order.
            _write_trade_evidence(sb, trade_id, str(already.get("status")), already.get("order_id"), None, stamp)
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
    side_client = (
        broker.client_for_side(side)
        if hasattr(broker, "client_for_side")
        else (getattr(broker, "client", None) or getattr(broker, "_client", None))
    )
    # The venue's answer decides the account before the claim row is written: a sell on
    # an asset it will not short is refused on the sell-side account (42210000) and can
    # only fill on the primary, which holds the share the entry's BUY receipt bought.
    not_shortable_asset = side == "sell" and side_client is not None and not_shortable(side_client, ticker)
    account = account_for(signal, can_short=not not_shortable_asset)
    account_client = getattr(broker, "client_for_account", None)
    venue_client = account_client(account) if account_client is not None else side_client
    venue_account = getattr(broker, "account_for_label", lambda _label: None)(account)
    if venue_account is None:
        venue_account = getattr(broker, "account_for_side", lambda _s: None)(side)

    # Claim the row before the order: the guard read above can miss a row another caller
    # wrote a moment ago (or never wrote at all), and the venue cannot undo a second fill.
    will_submit = force or session_is_open(now)
    initial = SUBMITTING if will_submit else PENDING_OPEN
    claim_row = _row(cid, ticker, side, signal, trade_id, initial, None, None, None, venue_account=venue_account)
    if already is not None and already.get("status") == "ERROR":
        # Same-row retries keep one row, so the cap lives here: the read-modify-write is
        # safe because the UPDATE below matches only while the row still says ERROR.
        claim_row["attempts"] = int(already.get("attempts") or 1) + 1
    if not claim_receipt(
        sb,
        claim_row,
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
        note = f"no {account} account configured" if configured else None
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

    if side == "sell" and str(signal).upper() == "SHORT" and not_shortable_asset:
        note = f"asset {ticker} is not shortable at the venue (preflight)"
        logger.warning("[Alpaca] Receipt %s %s refused: %s", side, ticker, note)
        _write_trade_evidence(sb, trade_id, "REJECTED", None, note, stamp)
        _write_attestation_row(
            sb,
            _row(
                cid,
                ticker,
                side,
                signal,
                trade_id,
                "REJECTED",
                None,
                note,
                stamp,
                venue_account=venue_account,
            ),
        )
        return {"status": "REJECTED", "order_id": None, "client_order_id": cid, "side": side, "note": note}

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


async def _claim_and_submit_pending_row(
    sb_client: Any,
    client: Any,
    row: dict[str, Any],
    *,
    cid: str,
    side: str,
    signal: str,
    venue_account: str | None,
    not_shortable_asset: bool,
    now: datetime,
) -> bool:
    """Claim, shortability-check, submit, and record one drained receipt row."""
    raw_cid = str(row["client_order_id"])
    stamp = now.isoformat()
    is_parked = row.get("status") == PENDING_OPEN and cid == raw_cid
    claim_row = _row(
        cid, row["symbol"], side, signal, row.get("trade_id"), SUBMITTING, None, None, None, venue_account=venue_account
    )
    if not claim_receipt(sb_client, claim_row, replace=is_parked, expected_status=PENDING_OPEN):
        logger.warning("[Alpaca] Receipt %s already claimed while draining; not sending another", cid)
        return False

    if side == "sell" and signal.upper() == "SHORT" and not_shortable_asset:
        note = f"asset {row['symbol']} is not shortable at the venue (preflight)"
        logger.warning("[Alpaca] Drain %s %s refused: %s", side, row["symbol"], note)
        _write_attestation_row(
            sb_client,
            _row(
                cid,
                row["symbol"],
                side,
                signal,
                row.get("trade_id"),
                "REJECTED",
                None,
                note,
                stamp,
                venue_account=venue_account,
            ),
        )
        if cid != raw_cid:
            _mark_superseded(sb_client, raw_cid)
        _write_trade_evidence(sb_client, row.get("trade_id"), "REJECTED", None, note, stamp)
        return False

    result = await _submit(client, row["symbol"], side, ATTEST_QTY, cid)
    _write_attestation_row(
        sb_client,
        _row(
            cid,
            row["symbol"],
            side,
            signal,
            row.get("trade_id"),
            result["status"],
            result["order_id"],
            result["note"],
            stamp,
            venue_account=venue_account,
        ),
    )
    if result["status"] == "SUBMITTED" and cid != raw_cid:
        _mark_superseded(sb_client, raw_cid)
    _write_trade_evidence(sb_client, row.get("trade_id"), result["status"], result["order_id"], result["note"], stamp)
    return True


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
    columns = "client_order_id,trade_id,symbol,side,ledger_signal,status,refreshed_at"
    try:
        parked = (
            sb_client.table("order_attestations")
            .select(columns)
            .eq("status", PENDING_OPEN)
            .eq("kind", "trade")
            .gte("refreshed_at", trading_day_start_utc_iso(now))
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
        signal = str(row.get("ledger_signal") or side.upper())
        side_client = (
            broker.client_for_side(side)
            if hasattr(broker, "client_for_side")
            else (getattr(broker, "client", None) or getattr(broker, "_client", None))
        )
        not_shortable_asset = (
            side == "sell" and side_client is not None and not_shortable(side_client, str(row.get("symbol") or ""))
        )
        account = account_for(signal, can_short=not not_shortable_asset)
        account_client = getattr(broker, "client_for_account", None)
        client = account_client(account) if account_client is not None else side_client
        venue_account = getattr(broker, "account_for_label", lambda _label: None)(account)
        if venue_account is None:
            venue_account = getattr(broker, "account_for_side", lambda _s: None)(side)
        if client is None:
            note = f"no {account} account configured"
            _write_attestation_row(
                sb_client,
                _row(
                    str(row["client_order_id"]),
                    row["symbol"],
                    side,
                    signal,
                    row.get("trade_id"),
                    "REJECTED",
                    None,
                    note,
                    now.isoformat(),
                    venue_account=venue_account,
                ),
            )
            _write_trade_evidence(sb_client, row.get("trade_id"), "REJECTED", None, note, now.isoformat())
            logger.warning("[Alpaca] Cannot drain %s: %s", row.get("client_order_id"), note)
            continue
        raw_cid = str(row["client_order_id"])
        base = _base_client_order_id(raw_cid)
        if row.get("status") == PENDING_OPEN:
            attempts = 0
        else:
            attempts = _attempt_count(sb_client, row) if row.get("trade_id") else _suffix_attempts(raw_cid)
        if attempts >= max_attempts:
            _mark_abandoned(sb_client, row["client_order_id"])
            continue
        if attempts == 0:
            cid = base[:CLIENT_ORDER_ID_MAX]
        else:
            suffix = f"-r{attempts + 1}"
            cid = f"{base[: CLIENT_ORDER_ID_MAX - len(suffix)]}{suffix}"

        if await _claim_and_submit_pending_row(
            sb_client,
            client,
            row,
            cid=cid,
            side=side,
            signal=signal,
            venue_account=venue_account,
            not_shortable_asset=not_shortable_asset,
            now=now,
        ):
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


def _suffix_attempts(raw_cid: str) -> int:
    if "-r" not in raw_cid:
        return 1
    tail = raw_cid.rpartition("-r")[2]
    return int(tail) if tail.isdigit() else 1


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
    statuses: tuple[str | None, ...] = (NO_VENUE_EVIDENCE, None, "ERROR"),
    close_et: datetime | None = None,
    clock: Any = None,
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
    from execution.flatten import FLATTEN_CLOSE_MARGIN_SECONDS

    now = now_utc or datetime.now(UTC)
    if not session_is_open(now):
        return 0
    deadline = (
        close_et.astimezone(UTC) - timedelta(seconds=FLATTEN_CLOSE_MARGIN_SECONDS) if close_et is not None else None
    )

    def _clock() -> datetime:
        if clock is not None:
            return clock()
        return now_utc if now_utc is not None else datetime.now(UTC)

    if deadline is not None and _clock() >= deadline:
        logger.warning("[Alpaca] Unattested drain skipped: past the pre-close deadline")
        return 0

    sb_client = sb if sb is not None else get_db_client()
    rows = _unattested_rows(sb_client, now, limit, statuses=statuses)

    attested = 0
    for trade in rows:
        if deadline is not None and _clock() >= deadline:
            logger.warning("[Alpaca] Unattested drain stopped: past the pre-close deadline")
            break
        ticker = str(trade.get("ticker") or "").upper()
        if not ticker or "/" in ticker:
            # 24/7 crypto pairs (e.g. BTC/USD) attest inline via fractional GTC receipts;
            # the equity NYSE-session sweep (1-share DAY) must never send whole-BTC orders.
            continue
        if str(trade.get("reasoning_source") or "").strip().lower() == "swarm":
            continue
        lane = lane_for_trade(sb_client, trade)
        if lane is None:
            continue
        receipt = existing_receipt(sb_client, trade["id"])
        if receipt is not None and str(receipt.get("status") or "") == SUBMITTING:
            # A claim with no answer may already be live at the venue. Retrying would
            # open a second order for one trade; the close alert names it instead.
            continue
        attempts = int((receipt or {}).get("attempts") or 0)
        if receipt is not None and attempts >= MAX_RECEIPT_ATTEMPTS:
            enqueue_mirror_alert(sb_client, lane=lane, trade=trade, now=now)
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


def _unattested_rows(
    sb_client: Any,
    now: datetime,
    limit: int,
    *,
    statuses: tuple[str | None, ...] = (NO_VENUE_EVIDENCE, None, "ERROR"),
) -> list[dict[str, Any]]:
    """Today's unattested rows older than grace, excluding swarm provenance."""
    oldest = trading_day_start_utc_iso(now)
    newest = (now - timedelta(seconds=UNATTESTED_GRACE_SECONDS)).isoformat()
    rows: list[dict[str, Any]] = []
    for status in statuses:
        try:
            query = (
                sb_client.table("trades")
                .select("id,portfolio_id,ticker,signal,executed_at,reasoning_source")
                .gte("executed_at", oldest)
                .lte("executed_at", newest)
                .order("executed_at", desc=False)
                .limit(limit)
            )
            query = query.eq("alpaca_status", status) if status else query.is_("alpaca_status", "null")
            if hasattr(query, "or_"):
                query = query.or_("reasoning_source.is.null,reasoning_source.neq.swarm")
            res = query.execute()
        except Exception:
            logger.exception("[Alpaca] Could not read unattested trades")
            continue
        page = getattr(res, "data", None) or []
        rows.extend(r for r in page if str(r.get("reasoning_source") or "").strip().lower() != "swarm")
    return rows
