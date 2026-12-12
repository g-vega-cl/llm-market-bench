"""Close the receipt book: one order per non-zero venue position, per account.

Extracted from `attestation.py` for the file-size ceiling. The lazy import inside
`flatten_receipts` is deliberate: attestation re-exports this function, so a module-level
import back into attestation would be circular.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any

from core.config import logger
from core.db import get_db_client
from execution.alpaca_broker import AlpacaBroker
from execution.receipt_book import write_row as _write_attestation_row
from execution.venue_side import PRIMARY

FLATTEN_PREFIX = "flatten"
FLATTEN_MAX_ATTEMPTS = 3


async def flatten_receipts(  # noqa: C901 - per-account, per-symbol recovery; each branch fails closed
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
    # Lazy: attestation re-exports this function, so importing it at module level would
    # close the cycle.
    from execution.attestation import _row, _submit, flatten_client_order_id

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

            leftover = await _cancel_open_orders_for_symbol(client, ticker)
            if leftover:
                logger.error(
                    "[Alpaca] Flatten %s on %s skipped: %d open order(s) still live",
                    ticker,
                    budget_key,
                    leftover,
                )
                continue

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
