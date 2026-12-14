"""Close the receipt book: one order per non-zero venue position, per account.

Extracted from `attestation.py` for the file-size ceiling. The lazy import inside
`flatten_receipts` is deliberate: attestation re-exports this function, so a module-level
import back into attestation would be circular.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

from core.config import logger
from core.db import get_db_client
from execution.alpaca_broker import AlpacaBroker
from execution.receipt_book import write_row as _write_attestation_row
from execution.venue_side import PRIMARY

FLATTEN_PREFIX = "flatten"
FLATTEN_MAX_ATTEMPTS = 3
# Stop this many seconds before the bell: a market order that arrives after it is
# accepted and fills at the next open (2026-12-14: 31 buys queued overnight). Sized for
# one REST round-trip after the last clock check, not just a tick boundary.
FLATTEN_CLOSE_MARGIN_SECONDS = 5
# A symbol with a trade receipt submitted this recently is still in flight (the picks
# exits write up to close-2min). Flattening it now would cancel or wash-collide with it.
FLATTEN_RECENT_RECEIPT_SECONDS = 60


async def flatten_receipts(  # noqa: C901 - per-account, per-symbol recovery; each branch fails closed
    *,
    broker: Any = None,
    sb: Any = None,
    now_utc: datetime | None = None,
    max_attempts: int = FLATTEN_MAX_ATTEMPTS,
    close_et: datetime | None = None,
    clock: Any = None,
) -> list[dict[str, Any]]:
    """Return every non-zero venue position to flat, both accounts in parallel.

    A flatten must send the opposite side to close, so it is the one order that can
    recreate the wash-trade condition. Three things keep it safe: it runs only after
    the last exit family (``[close-150s, close)``), it cancels and re-reads that
    account's open orders for the symbol before submitting, and its budget and
    client_order_id both carry the account so two accounts cannot starve or
    overwrite each other. The pass is time-boxed: each account stops at
    ``close - 5s`` and skips a symbol whose account has a receipt from the last
    minute, because a picks exit can still be in flight there.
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

    def _clock() -> datetime:
        if clock is not None:
            return clock()
        return now_utc if now_utc is not None else datetime.now(UTC)

    deadline = (
        close_et.astimezone(UTC) - timedelta(seconds=FLATTEN_CLOSE_MARGIN_SECONDS) if close_et is not None else None
    )
    sb_client = sb if sb is not None else get_db_client()
    used = _flatten_attempts(sb_client, now)

    accounts = [(label, client) for label, client in clients.items() if client is not None]
    # The two accounts are independent, so one slow account must not starve the other
    # of the 150 s window (2026-12-14: the primary pass took 127 s and the secondary
    # then crossed the bell).
    chunks = await asyncio.gather(
        *[
            _flatten_account(
                broker=broker,
                sb=sb_client,
                label=label,
                client=client,
                used=used,
                now=now,
                deadline=deadline,
                clock=_clock,
                max_attempts=max_attempts,
            )
            for label, client in accounts
        ]
    )
    results: list[dict[str, Any]] = [row for chunk in chunks for row in chunk]
    if not results:
        # Nothing submitted is a state worth naming: on 2026-12-10/11 the same silence also
        # meant "this function was never reached", and the two are indistinguishable in the log.
        logger.info("[Alpaca] Flatten: no non-zero venue position to submit")
    return results


async def _flatten_account(
    *,
    broker: Any,
    sb: Any,
    label: str,
    client: Any,
    used: dict[tuple[str, str], int],
    now: datetime,
    deadline: datetime | None,
    clock: Any,
    max_attempts: int,
) -> list[dict[str, Any]]:
    """Flatten one account's positions, stopping at ``deadline`` and before live legs."""
    from execution.attestation import _row, _submit, flatten_client_order_id

    results: list[dict[str, Any]] = []
    account_number = getattr(broker, "account_for_side", lambda _s: None)(_side_for_label(label))
    budget_key = str(account_number or label)
    try:
        positions = await asyncio.to_thread(client.get_all_positions)
    except Exception:
        logger.exception("[Alpaca] Could not read %s positions for the flatten", label)
        return results

    for pos in positions:
        if deadline is not None and clock() >= deadline:
            logger.warning("[Alpaca] Flatten %s stopped: past the pre-close deadline", label)
            break
        ticker = str(getattr(pos, "symbol", "") or "").upper()
        try:
            qty = int(float(getattr(pos, "qty", 0) or 0))
        except (TypeError, ValueError):
            continue
        if not ticker or qty == 0:
            continue
        if _has_recent_receipt(sb, now, account_number or label, ticker):
            logger.info(
                "[Alpaca] Flatten %s on %s skipped: a trade receipt is still in flight",
                ticker,
                budget_key,
            )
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

        leftover = await _cancel_open_orders_for_symbol(client, ticker)
        if leftover:
            logger.error(
                "[Alpaca] Flatten %s on %s skipped: %d open order(s) still live",
                ticker,
                budget_key,
                leftover,
            )
            continue
        if deadline is not None and clock() >= deadline:
            logger.warning("[Alpaca] Flatten %s stopped: past the pre-close deadline", label)
            break

        # Re-read after the cancel. The quantity read before it includes orders the
        # cancel just killed, and a fill landing between two REST reads is either
        # counted twice or not at all — so the flatten sizes from one read, after the
        # book is quiet.
        try:
            held = await asyncio.to_thread(client.get_open_position, ticker)
            qty = int(float(getattr(held, "qty", 0) or 0))
        except Exception:
            qty = 0
        if qty == 0:
            continue
        side = "sell" if qty > 0 else "buy"
        if deadline is not None and clock() >= deadline:
            logger.warning("[Alpaca] Flatten %s stopped before submit: past the pre-close deadline", label)
            break

        cid = flatten_client_order_id(ticker, now, seq, "A" if label == PRIMARY else "B")
        result = await _submit(client, ticker, side, abs(qty), cid)
        used[(budget_key, ticker)] = seq
        _write_attestation_row(
            sb,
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
                venue_account=account_number or label,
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
    return results


def _has_recent_receipt(sb: Any, now: datetime, account: str, ticker: str) -> bool:
    """Whether that account has a trade receipt for ``ticker`` submitted in the last minute."""
    if sb is None:
        return False
    cutoff = (now - timedelta(seconds=FLATTEN_RECENT_RECEIPT_SECONDS)).isoformat()
    try:
        res = (
            sb.table("order_attestations")
            .select("symbol,venue_account,submitted_at")
            .eq("kind", "trade")
            .gte("submitted_at", cutoff)
            .execute()
        )
    except Exception:
        logger.exception("[Alpaca] Could not read recent receipts before flattening %s", ticker)
        return False
    for row in getattr(res, "data", None) or []:
        row_account = str(row.get("venue_account") or "")
        if row_account and row_account != str(account):
            continue
        if str(row.get("symbol") or "").upper() == ticker:
            return True
    return False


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
