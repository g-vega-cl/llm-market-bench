"""Mirror the venue's own record into `public.order_attestations`.

The ledger is ours; the venue's order and fill record is not. This pass copies what
Alpaca says about every order we claim to have sent, so the public attestation
endpoint can serve venue facts without calling Alpaca on a request path.

Two venue surfaces matter:

* orders — the intent record, carrying `client_order_id`, status and fill summary.
* account activities — the execution record; each FILL has its own immutable
  activity id, and carries no `client_order_id`, so the join is order id first.

A row is never deleted: a receipt that vanished from the venue feed is a fact about
the venue, and `refreshed_at` says when we last asked.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from core.config import logger

_STATUS_MAP = {
    "new": "SUBMITTED",
    "accepted": "SUBMITTED",
    "pending_new": "SUBMITTED",
    "accepted_for_bidding": "SUBMITTED",
    "partially_filled": "SUBMITTED",
    "pending_cancel": "SUBMITTED",
    "pending_replace": "SUBMITTED",
    "calculated": "SUBMITTED",
    "held": "SUBMITTED",
    "filled": "FILLED",
    "canceled": "CANCELED",
    "cancelled": "CANCELED",
    "expired": "EXPIRED",
    "rejected": "REJECTED",
    "replaced": "SUBMITTED",
    "stopped": "SUBMITTED",
    "suspended": "SUBMITTED",
}


def _enum_value(value: Any) -> str:
    """alpaca-py enums stringify as `OrderStatus.FILLED`; take the bare value."""
    if value is None:
        return ""
    return str(getattr(value, "value", value)).strip().lower()


def venue_status(order: Any) -> str:
    """Map an Alpaca order status onto the ledger's status vocabulary."""
    raw = _enum_value(getattr(order, "status", None))
    return _STATUS_MAP.get(raw, "SUBMITTED")


def _side_value(order: Any) -> str:
    raw = _enum_value(getattr(order, "side", None))
    return "sell" if raw == "sell" else "buy"


def _trade_id_from_client_order_id(cid: str) -> str | None:
    """The final `__` segment (with any `-rN` retry suffix stripped) when it parses as a UUID."""
    tail = cid.rsplit("__", 1)[-1] if "__" in cid else ""
    head, sep, suffix = tail.rpartition("-r")
    if sep and suffix.isdigit():
        tail = head
    try:
        return str(UUID(tail))
    except (ValueError, AttributeError, TypeError):
        return None


def _float_or_none(value: Any) -> float | None:
    try:
        return float(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def order_row(order: Any, *, now: datetime) -> dict[str, Any] | None:
    """Project one Alpaca order into an attestation row (None when it has no id)."""
    cid = str(getattr(order, "client_order_id", "") or "").strip()
    if not cid:
        return None
    submitted = getattr(order, "submitted_at", None) or getattr(order, "created_at", None)
    filled_at = getattr(order, "filled_at", None)
    status = venue_status(order)
    return {
        "client_order_id": cid,
        "order_id": str(getattr(order, "id", "") or "") or None,
        "symbol": str(getattr(order, "symbol", "") or "").upper(),
        "side": _side_value(order),
        "status": status,
        "kind": "flatten" if cid.startswith("flatten__") else "trade",
        "filled_qty": _float_or_none(getattr(order, "filled_qty", None)),
        "filled_price": _float_or_none(getattr(order, "filled_avg_price", None)),
        "submitted_at": submitted.isoformat() if hasattr(submitted, "isoformat") else submitted,
        "filled_at": filled_at.isoformat() if hasattr(filled_at, "isoformat") else filled_at,
        "refreshed_at": now.isoformat(),
        "trade_id": _trade_id_from_client_order_id(cid),
    }


def apply_fill(row: dict[str, Any], activity: dict[str, Any]) -> dict[str, Any]:
    """Fold one FILL activity into the order's row (never invents a missing field)."""
    merged = dict(row)
    merged["activity_id"] = str(activity.get("id") or "") or None
    merged["filled_qty"] = _float_or_none(activity.get("qty")) or merged.get("filled_qty")
    merged["filled_price"] = _float_or_none(activity.get("price")) or merged.get("filled_price")
    filled_at = activity.get("transaction_time")
    if filled_at:
        merged["filled_at"] = filled_at
    merged["status"] = "FILLED"
    return merged


def build_rows(
    orders: list[Any], activities: list[dict[str, Any]], *, now: datetime | None = None
) -> list[dict[str, Any]]:
    """Join orders to their fill activities, keyed by order id."""
    stamp = now or datetime.now(UTC)
    fills: dict[str, dict[str, Any]] = {}
    for activity in activities:
        if str(activity.get("activity_type", "")).upper() != "FILL":
            continue
        order_id = str(activity.get("order_id") or "")
        if order_id:
            fills[order_id] = activity

    rows: list[dict[str, Any]] = []
    for order in orders:
        row = order_row(order, now=stamp)
        if row is None:
            continue
        fill = fills.pop(row["order_id"] or "", None)
        rows.append(apply_fill(row, fill) if fill else row)
    return rows


def _is_missing_trade(exc: Exception) -> bool:
    """True for the FK violation that means the ledger row no longer exists."""
    text = str(exc).lower()
    return "23503" in text or "foreign key" in text


def _orphan_client_order_ids(sb: Any, rows: list[dict[str, Any]]) -> set[str]:
    """Receipts already stored without a trade link, so the FK is not retried every pass.

    2026-12-02: 430 of 560 receipts name a ledger row that no longer exists. Each 300 s
    pass re-attempted the insert, took a foreign-key error, retried without `trade_id`,
    and logged a line — ~2,500 log lines in a few hours for a fact already known.
    """
    wanted = [str(r["client_order_id"]) for r in rows if r.get("client_order_id")]
    if not wanted:
        return set()
    found: set[str] = set()
    try:
        for start in range(0, len(wanted), 50):
            chunk = wanted[start : start + 50]
            res = (
                sb.table("order_attestations")
                .select("client_order_id")
                .in_("client_order_id", chunk)
                .is_("trade_id", "null")
                .execute()
            )
            found |= {str(r["client_order_id"]) for r in (getattr(res, "data", None) or [])}
    except Exception:
        logger.exception("Could not read existing orphaned receipts; falling back to per-row repair")
    return found


def upsert_rows(sb: Any, rows: list[dict[str, Any]]) -> int:
    """Write the venue facts; the `client_order_id` conflict key makes this idempotent.

    A venue order can name a trade id the ledger no longer has — historical rows were
    deleted by the retired `--fix` heal. The receipt is still evidence the order was
    sent, so it lands with `trade_id` NULL instead of being dropped: losing the row
    would erase the only record that the venue ever saw it.

    Batched: one request per identical key-set, at most 200 rows each, because 500
    per-row upserts took ~4 minutes per account and the local sync timer's 300 s timeout
    killed the run before the second account (2026-12-14: 17 secondary receipts stayed
    SUBMITTED all evening). A batch failure falls back to the per-row path with the FK
    repair.
    """
    if not rows:
        return 0
    known_orphans = _orphan_client_order_ids(sb, rows)
    payloads: list[dict[str, Any]] = []
    orphans = 0
    for row in rows:
        payload = {k: v for k, v in row.items() if v is not None}
        if payload.get("trade_id") and str(payload.get("client_order_id")) in known_orphans:
            payload.pop("trade_id", None)
            orphans += 1
        payloads.append(payload)
    if orphans:
        logger.info("%d receipt(s) written without a trade link (ledger row is gone)", orphans)

    try:
        # One request per identical key-set, never one mixed batch: postgrest-py turns a
        # list payload into `?columns=<union of all keys>` (default_to_null=True, no
        # `missing=default`), so PostgREST would NULL any column a given row's object
        # omits — a fill row sharing a chunk with an unfilled row loses `activity_id`.
        groups: dict[frozenset[str], list[dict[str, Any]]] = {}
        for payload in payloads:
            groups.setdefault(frozenset(payload), []).append(payload)
        for group in groups.values():
            for start in range(0, len(group), 200):
                chunk = group[start : start + 200]
                sb.table("order_attestations").upsert(chunk, on_conflict="client_order_id").execute()
        return len(payloads)
    except Exception:
        logger.exception("Batch attestation upsert failed; falling back to per-row writes")

    written = 0
    for payload in payloads:
        try:
            sb.table("order_attestations").upsert(payload, on_conflict="client_order_id").execute()
            written += 1
        except Exception as exc:
            if _is_missing_trade(exc) and payload.get("trade_id"):
                payload = dict(payload)
                payload.pop("trade_id", None)
                try:
                    sb.table("order_attestations").upsert(payload, on_conflict="client_order_id").execute()
                    written += 1
                    logger.info(
                        "Attested %s without a trade link (ledger row is gone)",
                        payload.get("client_order_id"),
                    )
                    continue
                except Exception:
                    logger.exception(
                        "Failed to upsert attestation row %s even without trade_id",
                        payload.get("client_order_id"),
                    )
                    continue
            logger.exception("Failed to upsert attestation row %s", payload.get("client_order_id"))
    return written


def fetch_venue_records(
    client: Any,
    *,
    days: int = 30,
    limit: int = 500,
    key: str | None = None,
    secret: str | None = None,
) -> tuple[list[Any], list[dict[str, Any]]]:
    """Pull recent orders and FILL activities. Never raises: an outage yields empties.

    ``key``/``secret`` name the account whose activities are being read. They default to
    the primary pair only for callers that predate the split; with two accounts, reading
    activities with the wrong credentials silently returns the other account's fills.
    """
    from alpaca.trading.enums import QueryOrderStatus
    from alpaca.trading.requests import GetOrdersRequest

    after = datetime.now(UTC) - timedelta(days=days)
    try:
        orders = client.get_orders(GetOrdersRequest(status=QueryOrderStatus.ALL, after=after, limit=limit)) or []
    except Exception:
        logger.exception("Attestation refresh could not read venue orders")
        orders = []

    activities: list[dict[str, Any]] = []
    try:
        import requests

        from core.config import ALPACA_API_KEY, ALPACA_PAPER_ENDPOINT, ALPACA_SECRET_KEY

        url = f"{ALPACA_PAPER_ENDPOINT.rstrip('/')}/v2/account/activities"
        headers = {
            "APCA-API-KEY-ID": str(key or ALPACA_API_KEY or ""),
            "APCA-API-SECRET-KEY": str(secret or ALPACA_SECRET_KEY or ""),
        }
        page_token: str | None = None
        for _ in range(20):  # bounded cap: up to 2,000 FILL activities per sync
            params: dict[str, Any] = {
                "activity_types": "FILL",
                "after": after.date().isoformat(),
                "page_size": 100,
            }
            if page_token:
                params["page_token"] = page_token
            response = requests.get(url, headers=headers, params=params, timeout=30)
            response.raise_for_status()
            page = response.json() or []
            if not isinstance(page, list) or not page:
                break
            activities.extend(page)
            if len(page) < 100:
                break
            next_token = str(page[-1].get("id") or "")
            if not next_token or next_token == page_token:
                break
            page_token = next_token
    except Exception:
        logger.exception("Attestation refresh could not read venue activities")
    return list(orders), list(activities)


def refresh_attestations(
    sb: Any,
    client: Any,
    *,
    days: int = 30,
    orders: list[Any] | None = None,
    activities: list[dict[str, Any]] | None = None,
    now: datetime | None = None,
    venue_account: str | None = None,
    key: str | None = None,
    secret: str | None = None,
) -> dict[str, int]:
    """Refresh every attestation row from the venue. Returns counters for the sync log.

    ``venue_account`` is the account number the rows belong to. Without it the book
    cannot answer which account attested a trade, and the acceptance query that looks
    for `venue_account IS NULL` loses its meaning.
    """
    if orders is None or activities is None:
        fetched_orders, fetched_activities = fetch_venue_records(client, days=days, key=key, secret=secret)
        orders = fetched_orders if orders is None else orders
        activities = fetched_activities if activities is None else activities

    rows = build_rows(orders, activities, now=now)
    if venue_account:
        for row in rows:
            row.setdefault("venue_account", venue_account)
    written = upsert_rows(sb, rows)
    logger.info("Attestation refresh: %d venue record(s), %d row(s) written", len(rows), written)
    stamped = stamp_trades(sb, now=now)
    return {"venue_records": len(rows), "written": written, **stamped}


STAMP_WINDOW_DAYS = 3
_TERMINAL = {"FILLED", "REJECTED", "CANCELED", "EXPIRED", "ABANDONED"}
# trades.alpaca_status has a CHECK constraint (20261126120000_add_alpaca_status_check.sql).
# Receipt-only states (PENDING_OPEN, SUPERSEDED, DUPLICATE, ABANDONED) must not reach it:
# the ledger keeps the last state the venue actually gave it, and the note carries the rest.
_TRADE_STATUSES = {
    "SUBMITTED",
    "FILLED",
    "CANCELED",
    "EXPIRED",
    "REJECTED",
    "ERROR",
    "BACKFILLED",
    "SKIPPED_NO_POSITION",
    "DISABLED",
    "NO_MIRROR",
}


def _is_canonical(row: dict[str, Any]) -> bool:
    """A row speaks for its trade unless a retry replaced it or it is a second fill."""
    return row.get("status") != "SUPERSEDED" and not row.get("duplicate_of")


def mark_duplicate_fills(sb: Any, rows: list[dict[str, Any]]) -> int:
    """Keep the first fill per trade canonical; mark later ones DUPLICATE.

    A retry that fires twice leaves two filled 1-share orders for one trade. Both are
    real venue facts, so neither is deleted — but only one may count as the trade's
    evidence, or the feed claims two events and coverage double-counts.
    """
    by_trade: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        if row.get("trade_id") and row.get("status") == "FILLED":
            by_trade.setdefault(str(row["trade_id"]), []).append(row)

    marked = 0
    for filled in by_trade.values():
        if len(filled) < 2:
            continue
        filled.sort(key=lambda r: str(r.get("submitted_at") or ""))
        canonical = filled[0]["client_order_id"]
        for extra in filled[1:]:
            if extra.get("duplicate_of") == canonical:
                continue
            try:
                # `duplicate_of`, not `status`: the venue upsert rewrites status on every
                # pass, which erased the mark within one 300 s cycle.
                sb.table("order_attestations").update({"duplicate_of": canonical}).eq(
                    "client_order_id", extra["client_order_id"]
                ).execute()
                marked += 1
            except Exception:
                logger.exception("Could not mark %s duplicate", extra.get("client_order_id"))
    return marked


def _has_fill(row: dict[str, Any]) -> bool:
    try:
        return float(row.get("filled_qty") or 0) > 0
    except (TypeError, ValueError):
        return False


def canonical_by_trade(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """The row that speaks for its trade: a fill if there is one, else the newest.

    2026-12-02, trade 3f96ae4f: a pre-open receipt expired with 3 shares filled, and its
    later retry filled too. Newest-wins picked the EXPIRED row, so the stamp pass tried to
    downgrade a FILLED trade every five minutes and the guard rejected it every time — a
    traceback per pass, forever, plus a trade row that understated what the venue did.
    """
    best: dict[str, dict[str, Any]] = {}
    for row in rows:
        trade_id = row.get("trade_id")
        if not trade_id or not _is_canonical(row):
            continue
        current = best.get(str(trade_id))
        key = (_has_fill(row), str(row.get("submitted_at") or ""))
        if current is None or key >= (
            _has_fill(current),
            str(current.get("submitted_at") or ""),
        ):
            best[str(trade_id)] = row
    return best


def stamp_trades(sb: Any, *, days: int = STAMP_WINDOW_DAYS, now: datetime | None = None) -> dict[str, int]:
    """Copy the canonical receipt onto its trade row — the UI reads `trades.alpaca_status`.

    Before this, `order_attestations` knew a receipt had filled while the trade still
    read EXPIRED (2026-12-01) or SUBMITTED (2026-12-02), and the portfolio page showed a
    trade with no broker evidence even though Alpaca held a fill.
    """
    moment = now or datetime.now(UTC)
    cutoff = (moment - timedelta(days=days)).isoformat()
    try:
        res = (
            sb.table("order_attestations")
            .select(
                "client_order_id,trade_id,order_id,status,submitted_at,filled_at,filled_qty,filled_price,activity_id,duplicate_of"
            )
            .or_(f"submitted_at.gte.{cutoff},status.eq.PENDING_OPEN")
            .execute()
        )
        rows = getattr(res, "data", None) or []
    except Exception:
        logger.exception("Could not read receipts for stamping")
        return {"stamped": 0, "duplicates": 0}
    if not rows:
        return {"stamped": 0, "duplicates": 0}

    duplicates = mark_duplicate_fills(sb, rows)

    stamped = 0
    for trade_id, receipt in canonical_by_trade(rows).items():
        payload: dict[str, Any] = {}
        if receipt["status"] in _TRADE_STATUSES:
            payload["alpaca_status"] = receipt["status"]
        if receipt.get("order_id"):
            payload["alpaca_order_id"] = receipt["order_id"]
        if receipt.get("submitted_at"):
            payload["alpaca_submitted_at"] = receipt["submitted_at"]
        if receipt.get("filled_at"):
            payload["alpaca_filled_at"] = receipt["filled_at"]
        if receipt.get("filled_price") is not None:
            payload["alpaca_note"] = (
                f"1-share receipt filled @ {receipt['filled_price']} (activity {receipt.get('activity_id') or 'n/a'})"
            )
        try:
            sb.table("trades").update(payload).eq("id", trade_id).execute()
            stamped += 1
        except Exception as exc:
            if "Invalid alpaca_status transition" in str(exc):
                # The trade is already terminal (FILLED) and the receipt wants to say
                # EXPIRED/CANCELED — the guard is right. Keep the status, write the note.
                note_only = {k: v for k, v in payload.items() if k != "alpaca_status"}
                if note_only:
                    try:
                        sb.table("trades").update(note_only).eq("id", trade_id).execute()
                    except Exception:
                        logger.exception("Could not write note for trade %s", trade_id)
                logger.debug("Status guard kept %s on trade %s", payload.get("alpaca_status"), trade_id)
                continue
            logger.exception("Could not stamp trade %s from its receipt", trade_id)
    if stamped:
        logger.info("Stamped %d trade(s) from the receipt book (%d duplicate fill(s) marked)", stamped, duplicates)
    return {"stamped": stamped, "duplicates": duplicates}
