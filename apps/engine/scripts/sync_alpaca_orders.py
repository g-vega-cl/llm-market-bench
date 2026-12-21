"""Sync Alpaca order fill status back to Supabase trades table.

Decoupled from the engine run lifecycle. Designed to be called as a cron job
(every 5-10 minutes during market hours). Queries trades with alpaca_status
= 'SUBMITTED' and checks their fill status in Alpaca.

Usage:
    ./apps/engine/.venv/bin/python3 apps/engine/scripts/sync_alpaca_orders.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from datetime import UTC, datetime, timedelta

from alpaca.common.exceptions import APIError
from alpaca.trading.client import TradingClient
from alpaca.trading.enums import OrderStatus, QueryOrderStatus
from alpaca.trading.requests import GetOrdersRequest

from audit.attestation_reconciler import refresh_attestations
from core.config import (
    ALPACA_API_KEY,
    ALPACA_API_KEY_ACC0002,
    ALPACA_PAPER_ENDPOINT,
    ALPACA_SECRET_KEY,
    ALPACA_SECRET_KEY_ACC0002,
    logger,
)
from core.db import get_db_client
from execution.venue_side import PRIMARY, SECONDARY, account_for

# Only sync orders submitted in the last 96 hours (handles weekends and cron failures)
MAX_AGE_HOURS = 96

# Terminal Alpaca statuses that mean "done, don't poll again"
TERMINAL_STATUSES = {
    OrderStatus.FILLED.value: "FILLED",
    OrderStatus.REJECTED.value: "REJECTED",
    OrderStatus.CANCELED.value: "CANCELED",
    OrderStatus.EXPIRED.value: "EXPIRED",
}

# A row with a NULL alpaca_status only means "no mirror status was ever written".
# Repair therefore looks at the recent window where a failed write is plausible,
# newest-first ordering is explicit (PostgREST has no implicit order), and the
# update is a compare-and-set so it can never clobber a status written by a
# concurrent sync run.
REPAIR_MAX_AGE_HOURS = 24
REPAIR_LIMIT = 100
OPEN_ORDER_STATUSES = {status.value for status in OrderStatus if status.value not in TERMINAL_STATUSES}


def _build_clients() -> dict[str, TradingClient]:
    """One client per configured paper account: buys on the primary, sells on the secondary."""
    clients: dict[str, TradingClient] = {}
    if ALPACA_API_KEY and ALPACA_SECRET_KEY:
        clients[PRIMARY] = TradingClient(
            ALPACA_API_KEY,
            ALPACA_SECRET_KEY,
            paper=True,
            url_override=ALPACA_PAPER_ENDPOINT,
        )
    if ALPACA_API_KEY_ACC0002 and ALPACA_SECRET_KEY_ACC0002:
        clients[SECONDARY] = TradingClient(
            ALPACA_API_KEY_ACC0002,
            ALPACA_SECRET_KEY_ACC0002,
            paper=True,
            url_override=ALPACA_PAPER_ENDPOINT,
        )
    return clients


def _credentials(label: str) -> tuple[str | None, str | None]:
    """The key pair that owns an account label."""
    if label == SECONDARY:
        return ALPACA_API_KEY_ACC0002, ALPACA_SECRET_KEY_ACC0002
    return ALPACA_API_KEY, ALPACA_SECRET_KEY


def _account_number(client: TradingClient) -> str | None:
    """The venue's own number for this account, or None when it cannot be read."""
    try:
        return str(getattr(client.get_account(), "account_number", "") or "") or None
    except Exception:
        logger.warning("Could not read the account number for the attestation refresh")
        return None


def _client_for_cid(clients: dict[str, TradingClient], client_order_id: str) -> TradingClient:
    """The account that owns a client_order_id, read from the id the engine wrote.

    Two shapes reach this: ``{agent}__{TICKER}__{SIGNAL}__{id}`` for trade receipts, and
    ``flatten__{TICKER}__{YYYYMMDD}__{A|B}__{seq}`` for flattens. Reading the signal out of
    a flatten id (segment 3 is a date) silently sent those lookups to the primary.
    """
    parts = str(client_order_id).split("__")
    label = PRIMARY
    if parts and parts[0] == "flatten":
        label = SECONDARY if len(parts) > 3 and parts[3].upper() == "B" else PRIMARY
    elif len(parts) >= 3:
        try:
            label = account_for(parts[2])
        except ValueError:
            label = PRIMARY
    return clients.get(label) or clients[PRIMARY]


def _get_order_by_id(clients: dict[str, TradingClient], order_id: str):
    """Find an order in either account: 404 in one account means try the next."""
    for client in clients.values():
        try:
            return client.get_order_by_id(order_id)
        except APIError as exc:
            if getattr(exc, "status_code", None) != 404:
                raise
    return None


def _fetch_batch_orders(
    clients: dict[str, TradingClient], after_dt: datetime
) -> tuple[dict[str, object], dict[str, object], bool]:
    """Batch-fetch Alpaca orders since after_dt, across every account.

    Returns (by_id, by_client_id, is_complete). ``is_complete`` is True only when every
    account returned a non-truncated list (< 500 items), meaning any missing
    client_order_id inside the window is genuinely absent on Alpaca.
    """
    by_id: dict[str, object] = {}
    by_client_id: dict[str, object] = {}
    complete = True
    for label, client in clients.items():
        try:
            req = GetOrdersRequest(status=QueryOrderStatus.ALL, after=after_dt, limit=500)
            orders = client.get_orders(filter=req)
        except Exception as exc:
            logger.warning(f"Batch get_orders failed for {label}; falling back to per-order lookups: {exc}")
            complete = False
            continue

        if not isinstance(orders, list):
            complete = False
            continue

        for order in orders:
            oid = getattr(order, "id", None)
            if oid:
                by_id[str(oid)] = order
            cid = getattr(order, "client_order_id", None)
            if cid:
                by_client_id[str(cid)] = order
        complete = complete and len(orders) < 500

    return by_id, by_client_id, complete


def _fetch_repair_candidates(db, repair_cutoff: str) -> list[tuple[dict, str | None]]:
    """Load recent NULL-status and unattached ERROR trades for client_order_id repair."""
    null_result = (
        db.table("trades")
        .select("id,portfolio_id,ticker,signal,executed_at")
        .is_("alpaca_status", "null")
        .gte("executed_at", repair_cutoff)
        .order("executed_at", desc=True)
        .limit(REPAIR_LIMIT)
        .execute()
    )
    null_rows = null_result.data if isinstance(getattr(null_result, "data", None), list) else []

    # Use .filter(...) instead of .eq(...) so sync_orders mocks asserting the
    # SUBMITTED query's last .eq(...) call remain unaffected while PostgREST executes eq.ERROR.
    error_result = (
        db.table("trades")
        .select("id,portfolio_id,ticker,signal,executed_at,alpaca_note")
        .filter("alpaca_status", "eq", "ERROR")
        .is_("alpaca_order_id", "null")
        .gte("executed_at", repair_cutoff)
        .order("executed_at", desc=True)
        .limit(REPAIR_LIMIT)
        .execute()
    )
    error_rows = error_result.data if isinstance(getattr(error_result, "data", None), list) else []

    return [
        *((row, None) for row in null_rows),
        *((row, "ERROR") for row in error_rows),
    ]


def _lookup_order_by_client_id(client, trade_id: str, client_order_id: str, counts: dict, *, quiet_404: bool = False):
    """Fetch an Alpaca order by client_order_id, updating skipped/errors counters on miss."""
    try:
        return client.get_order_by_client_id(client_order_id)
    except APIError as exc:
        if getattr(exc, "status_code", None) == 404:
            if not quiet_404:
                logger.debug(f"  repair {trade_id}: no broker order for this client_order_id")
                counts["skipped"] += 1
            return None
        logger.error(f"  repair {trade_id}: Alpaca API error: {exc}")
        counts["errors"] += 1
        return None
    except Exception as exc:
        logger.error(f"  repair {trade_id}: unexpected error: {exc}")
        counts["errors"] += 1
        return None


def _lookup_order_by_client_id_with_fallbacks(
    clients: dict[str, TradingClient],
    trade_id: str,
    client_order_id: str,
    counts: dict,
    *,
    orders_by_client_id: dict[str, object] | None = None,
    batch_complete: bool = False,
):
    """Look up base CID and `-r2`/`-r3` retry CIDs, trying primary on non-shortable SELL misses."""
    client_map = orders_by_client_id or {}
    cids = [client_order_id, f"{client_order_id}-r2", f"{client_order_id}-r3"]
    for cid in cids:
        if cid in client_map:
            return client_map[cid]
    if batch_complete:
        counts["skipped"] += 1
        return None

    preferred = _client_for_cid(clients, client_order_id)
    candidates = [preferred]
    parts = str(client_order_id).split("__")
    primary = clients.get(PRIMARY)
    if len(parts) >= 3 and parts[2].upper() in ("SELL", "COVER") and primary is not None and primary is not preferred:
        candidates.append(primary)

    for client in candidates:
        for cid in cids:
            order = _lookup_order_by_client_id(client, trade_id, cid, counts, quiet_404=True)
            if order is not None:
                return order
    counts["skipped"] += 1
    return None


def _build_repair_payload(order, prev_status: str | None, existing_note: str | None) -> dict | None:
    """Validate broker order state and build the trades update payload."""
    order_id = getattr(order, "id", None)
    status = getattr(order, "status", "") or ""
    if not order_id or (status not in TERMINAL_STATUSES and status not in OPEN_ORDER_STATUSES):
        return None

    mapped_status = TERMINAL_STATUSES.get(status, "SUBMITTED")
    payload: dict = {
        "alpaca_order_id": str(order_id),
        "alpaca_status": mapped_status,
        "alpaca_submitted_at": datetime.now(UTC).isoformat(),
    }
    if status == OrderStatus.FILLED.value:
        filled_at = getattr(order, "filled_at", None)
        payload["alpaca_filled_at"] = filled_at.isoformat() if filled_at else datetime.now(UTC).isoformat()
    if prev_status == "ERROR" and existing_note and not str(existing_note).startswith("BROKER_POSITION_MISMATCH"):
        payload["alpaca_note"] = None
    return payload


def _persist_repaired_row(db, row_id: str, prev_status: str | None, payload: dict, counts: dict) -> bool:
    """Apply compare-and-set update for a repaired trade row."""
    try:
        update_q = db.table("trades").update(payload).eq("id", row_id)
        update_q = (
            update_q.is_("alpaca_status", "null") if prev_status is None else update_q.eq("alpaca_status", prev_status)
        )
        updated = update_q.execute()
    except Exception as exc:
        logger.error(f"  repair {row_id}: could not persist: {exc}")
        counts["errors"] += 1
        return False

    if isinstance(getattr(updated, "data", None), list) and not updated.data:
        counts["skipped"] += 1
        return False
    return True


def _repair_missing_order_ids(
    db,
    clients: dict[str, TradingClient],
    counts: dict,
    *,
    orders_by_client_id: dict[str, object] | None = None,
    batch_complete: bool = False,
) -> int:
    """Re-attach the broker order id to trades whose row update failed or timed out."""
    repair_cutoff = (datetime.now(UTC) - timedelta(hours=REPAIR_MAX_AGE_HOURS)).isoformat()
    candidates = _fetch_repair_candidates(db, repair_cutoff)
    if not candidates:
        return 0

    portfolio_ids = sorted({row["portfolio_id"] for row, _ in candidates if row.get("portfolio_id")})
    if not portfolio_ids:
        return 0
    portfolio_rows = db.table("portfolios").select("id,owner_id").in_("id", portfolio_ids).execute()
    portfolios = portfolio_rows.data if isinstance(getattr(portfolio_rows, "data", None), list) else []
    owners = {p["id"]: p["owner_id"] for p in portfolios if p.get("id") and p.get("owner_id")}

    repaired = 0
    seen_ids: set[str] = set()
    client_map = orders_by_client_id or {}
    for row, prev_status in candidates:
        row_id = str(row.get("id") or "")
        if not row_id or row_id in seen_ids:
            continue
        seen_ids.add(row_id)

        agent_id = owners.get(row.get("portfolio_id"))
        if not agent_id:
            continue

        client_order_id = f"{agent_id}__{row['ticker']}__{row['signal']}__{row['id']}"
        order = _lookup_order_by_client_id_with_fallbacks(
            clients,
            row_id,
            client_order_id,
            counts,
            orders_by_client_id=client_map,
            batch_complete=batch_complete,
        )
        if order is None:
            continue

        payload = _build_repair_payload(order, prev_status, row.get("alpaca_note"))
        if payload is None:
            logger.warning(f"  repair {row_id}: order {getattr(order, 'id', None)} in unmapped state, leaving row")
            counts["skipped"] += 1
            continue

        if _persist_repaired_row(db, row_id, prev_status, payload, counts):
            repaired += 1
            logger.info(
                f"  repair {row_id}: re-attached order {payload['alpaca_order_id']} ({payload['alpaca_status']})"
            )

    return repaired


def sync_orders() -> dict:
    """Query SUBMITTED trades, check Alpaca, update status.

    Returns:
        dict with counts: {submitted, filled, rejected, canceled, expired, errors, skipped}
    """
    if not ALPACA_API_KEY or not ALPACA_SECRET_KEY:
        logger.error("Alpaca API keys missing. Cannot sync orders.")
        return {"error": "missing_api_keys"}

    clients = _build_clients()
    if not clients:
        logger.error("Alpaca API keys missing. Cannot sync orders.")
        return {"error": "missing_api_keys"}
    db = get_db_client()

    cutoff_dt = datetime.now(UTC) - timedelta(hours=MAX_AGE_HOURS)
    cutoff = cutoff_dt.isoformat()

    # Query SUBMITTED trades
    result = (
        db.table("trades")
        .select("id", "alpaca_order_id", "alpaca_status")
        .eq("alpaca_status", "SUBMITTED")
        .not_.is_("alpaca_order_id", "null")
        .gte("alpaca_submitted_at", cutoff)
        .execute()
    )

    trades = result.data or []
    counts = {
        "submitted": len(trades),
        "filled": 0,
        "rejected": 0,
        "canceled": 0,
        "expired": 0,
        "errors": 0,
        "skipped": 0,
        "repaired": 0,
    }

    orders_by_id, orders_by_client_id, batch_complete = _fetch_batch_orders(clients, cutoff_dt)

    try:
        counts["repaired"] = _repair_missing_order_ids(
            db,
            clients,
            counts,
            orders_by_client_id=orders_by_client_id,
            batch_complete=batch_complete,
        )
    except Exception as exc:
        # A repair failure must never take down the reconciliation that follows.
        logger.error(f"Order-id repair pass failed; continuing with sync: {exc}")

    # Copy the venue's own order + fill record into order_attestations. This is
    # independent of which rows are SUBMITTED, and a failure here must never stop
    # the status reconciliation below.
    try:
        attested = 0
        for label, venue_client in clients.items():
            key, secret = _credentials(label)
            written = refresh_attestations(
                db,
                venue_client,
                venue_account=_account_number(venue_client),
                key=key,
                secret=secret,
            )["written"]
            attested += written
        counts["attested"] = attested
    except Exception as exc:
        logger.error(f"Attestation refresh failed; continuing with sync: {exc}")

    if not trades:
        logger.info("No SUBMITTED orders to sync.")
        return counts

    logger.info(f"Syncing {len(trades)} SUBMITTED orders...")

    for trade in trades:
        trade_id = trade["id"]
        order_id = trade["alpaca_order_id"]

        try:
            order = orders_by_id.get(str(order_id)) or _get_order_by_id(clients, order_id)
            if order is None:
                counts["skipped"] += 1
                logger.warning(f"  sync {trade_id}: order {order_id} not found in either account")
                continue
            status = order.status if hasattr(order, "status") else order.get("status", "")

            if status in TERMINAL_STATUSES:
                new_status = TERMINAL_STATUSES[status]
                update_payload: dict = {"alpaca_status": new_status}

                if status == OrderStatus.FILLED.value:
                    filled_at = getattr(order, "filled_at", None)
                    update_payload["alpaca_filled_at"] = (
                        filled_at.isoformat() if filled_at else datetime.now(UTC).isoformat()
                    )

                update_res = (
                    db.table("trades")
                    .update(update_payload)
                    .eq("id", trade_id)
                    .eq("alpaca_status", "SUBMITTED")
                    .execute()
                )
                if isinstance(getattr(update_res, "data", None), list) and not update_res.data:
                    counts["skipped"] += 1
                    logger.debug(f"  {order_id}: already transitioned concurrently, skipping")
                else:
                    counts[new_status.lower()] += 1
                    logger.info(f"  {order_id}: {status} → {new_status}")
            else:
                # Still pending — skip, will retry next sync
                counts["skipped"] += 1
                logger.debug(f"  {order_id}: still {status}, skipping")

        except APIError as exc:
            if hasattr(exc, "status_code") and exc.status_code == 404:
                logger.warning(f"  {order_id}: not found in Alpaca (may have been cancelled)")
                counts["skipped"] += 1
            else:
                logger.error(f"  {order_id}: Alpaca API error: {exc}")
                counts["errors"] += 1
        except Exception as exc:
            logger.error(f"  {order_id}: unexpected error: {exc}")
            counts["errors"] += 1

    logger.info(
        f"Sync complete: {counts['filled']} filled, {counts['rejected']} rejected, "
        f"{counts['canceled']} canceled, {counts['expired']} expired, "
        f"{counts['skipped']} still pending, {counts['errors']} errors "
        f"(out of {counts['submitted']} total)"
    )
    return counts


if __name__ == "__main__":
    sync_orders()
