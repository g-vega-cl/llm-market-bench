"""Chained daily (and genesis) ledger seal builder, Base + OTS publisher, and OTS upgrader."""

from __future__ import annotations

import base64
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from anchoring.canonical import (
    build_seal_calldata_payload,
    build_session_manifest,
    compute_content_key,
    encode_batch_calldata,
    is_anchored_owner,
    reasoning_sha256,
)
from core.config import logger

PAGE_SIZE = 1000
MAX_PAGES = 200


def _fetch_all_pages(
    query_factory: Callable[[], Any],
    *,
    order_col: str,
    page_size: int = PAGE_SIZE,
    max_pages: int = MAX_PAGES,
) -> list[dict[str, Any]]:
    """Deterministically paginate PostgREST reads so genesis/daily seals never truncate at 1,000 rows."""
    out: list[dict[str, Any]] = []
    for page_idx in range(max_pages):
        start = page_idx * page_size
        end = start + page_size - 1
        q = query_factory().order(order_col, desc=False)
        if hasattr(q, "range"):
            q = q.range(start, end)
        raw = q.execute().data
        page = raw if isinstance(raw, list) else []
        out.extend(page)
        if len(page) < page_size or not hasattr(q, "range"):
            break
    return out


def _public_portfolio_map(sb: Any) -> dict[str, str]:
    rows = _fetch_all_pages(lambda: sb.table("portfolios").select("id, owner_id"), order_col="id")
    return {str(r["id"]): str(r["owner_id"]) for r in rows if is_anchored_owner(r.get("owner_id"))}


def _project_trade(row: dict[str, Any], owner_id: str) -> dict[str, Any]:
    signal = str(row.get("signal") or "").upper()
    pnl = row.get("realized_pnl") if signal in {"SELL", "COVER"} else None
    projected = {
        "trade_id": str(row.get("id") or ""),
        "portfolio_id": str(row["portfolio_id"]),
        "owner_id": owner_id,
        "ticker": str(row.get("ticker") or "").upper(),
        "signal": signal,
        "quantity": float(row.get("quantity") or 0),
        "price": float(row.get("price") or 0),
        "realized_pnl": float(pnl) if pnl is not None else None,
        "executed_at": str(row.get("executed_at") or ""),
        "reasoning_sha256": reasoning_sha256(row.get("reasoning")),
        "alpaca_order_id": row.get("alpaca_order_id"),
        "alpaca_status": row.get("alpaca_status"),
    }
    projected["content_key"] = compute_content_key(projected)
    return projected


def _session_bounds_utc(session_date: str) -> tuple[str, str]:
    day = datetime.strptime(session_date, "%Y-%m-%d").replace(tzinfo=UTC)
    return day.isoformat(), (day + timedelta(days=1)).isoformat()


async def _anchor_seal_on_base(
    sb: Any,
    base_client: Any,
    *,
    calldata_payload: dict[str, Any],
    manifest_root: str,
    session_date: str | None = None,
) -> Any:
    """Record a 'seal' tx in the shared ledger_anchor_batches nonce sequence (write-before-broadcast)."""
    prev_batch_resp = (
        sb.table("ledger_anchor_batches").select("batch_root").order("nonce", desc=True).limit(1).execute()
    )
    prev_batch_root = prev_batch_resp.data[0]["batch_root"] if prev_batch_resp.data else None
    encoded = encode_batch_calldata(calldata_payload)

    if hasattr(base_client, "prepare_calldata"):
        prepared = await base_client.prepare_calldata(encoded)
        inserted = (
            sb.table("ledger_anchor_batches")
            .insert(
                {
                    "nonce": prepared.nonce,
                    "chain_id": prepared.chain_id,
                    "anchor_address": prepared.anchor_address,
                    "payload_kind": "seal",
                    "status": "broadcasting",
                    "tx_hash": prepared.tx_hash,
                    "raw_tx_hex": prepared.raw_hex,
                    "batch_root": manifest_root,
                    "prev_batch_root": prev_batch_root,
                    "payload_json": calldata_payload,
                    "item_count": 0,
                }
            )
            .execute()
        )
        batch_id = inserted.data[0]["id"]
        if session_date is not None:
            sb.table("daily_ledger_seals").update(
                {
                    "base_tx_hash": prepared.tx_hash,
                    "base_nonce": prepared.nonce,
                    "anchor_address": prepared.anchor_address,
                }
            ).eq("session_date", session_date).execute()
        tx_hash = await base_client.broadcast_raw(prepared.raw_hex)
        receipt = await base_client.wait_for_confirmed_receipt(tx_hash, nonce=prepared.nonce)
        sb.table("ledger_anchor_batches").update(
            {
                "status": "confirmed",
                "tx_hash": receipt.tx_hash,
                "block_number": receipt.block_number,
                "block_timestamp": receipt.block_timestamp.isoformat(),
                "raw_tx_hex": None,
            }
        ).eq("id", batch_id).execute()
        return receipt

    receipt = await base_client.send_calldata(encoded)
    sb.table("ledger_anchor_batches").insert(
        {
            "nonce": receipt.nonce,
            "chain_id": receipt.chain_id,
            "anchor_address": receipt.anchor_address,
            "payload_kind": "seal",
            "status": "confirmed",
            "tx_hash": receipt.tx_hash,
            "block_number": receipt.block_number,
            "block_timestamp": receipt.block_timestamp.isoformat(),
            "batch_root": manifest_root,
            "prev_batch_root": prev_batch_root,
            "payload_json": calldata_payload,
            "item_count": 0,
        }
    ).execute()
    return receipt


async def _resume_pending_seal_on_base(sb: Any, base_client: Any, existing: dict[str, Any]) -> Any:
    """Resume a pending Base seal tx by checking receipt, re-broadcasting raw_tx_hex if needed, and confirming batch."""
    tx_hash = str(existing["base_tx_hash"])
    nonce = existing.get("base_nonce")
    receipt = None
    get_receipt_fn = getattr(base_client, "get_confirmed_receipt", None)
    if callable(get_receipt_fn):
        receipt = await get_receipt_fn(tx_hash, nonce=nonce)

    batch_rows = (
        sb.table("ledger_anchor_batches")
        .select("id, raw_tx_hex, status")
        .eq("tx_hash", tx_hash)
        .limit(1)
        .execute()
        .data
        or []
    )
    batch_row = batch_rows[0] if isinstance(batch_rows, list) and batch_rows else None

    if receipt is None:
        raw_hex = batch_row.get("raw_tx_hex") if isinstance(batch_row, dict) else None
        broadcast_fn = getattr(base_client, "broadcast_raw", None)
        if raw_hex and callable(broadcast_fn):
            try:
                await broadcast_fn(raw_hex)
            except Exception as exc:
                logger.warning("[DailySeal] Re-broadcast of %s returned: %s", tx_hash, exc)
        receipt = await base_client.wait_for_confirmed_receipt(tx_hash, nonce=nonce)

    if isinstance(batch_row, dict) and batch_row.get("id") is not None:
        sb.table("ledger_anchor_batches").update(
            {
                "status": "confirmed",
                "tx_hash": receipt.tx_hash,
                "block_number": receipt.block_number,
                "block_timestamp": receipt.block_timestamp.isoformat(),
                "raw_tx_hex": None,
            }
        ).eq("id", batch_row["id"]).execute()
    return receipt


async def _complete_resumed_seal(
    sb: Any, base_client: Any, ots_client: Any, existing: dict[str, Any], session_date: str
) -> dict[str, Any]:
    """Finish confirming an already-broadcast pending seal and stamp OTS if still unstamped."""
    receipt = await _resume_pending_seal_on_base(sb, base_client, existing)
    resumed_row = dict(existing)
    resumed_row.update(
        {
            "base_tx_hash": receipt.tx_hash,
            "base_nonce": receipt.nonce,
            "base_block_number": receipt.block_number,
            "base_block_timestamp": receipt.block_timestamp.isoformat(),
            "anchor_address": receipt.anchor_address,
            "ots_status": existing.get("ots_status") or "UNSTAMPED",
            "ots_proof_b64": existing.get("ots_proof_b64"),
            "sealed_at": datetime.now(UTC).isoformat(),
        }
    )
    sb.table("daily_ledger_seals").upsert(resumed_row, on_conflict="session_date").execute()
    if resumed_row["ots_status"] == "UNSTAMPED":
        try:
            ots_bytes = await ots_client.stamp(str(resumed_row["merkle_root"]))
            ots_b64 = base64.b64encode(ots_bytes).decode("ascii")
            sb.table("daily_ledger_seals").update({"ots_status": "PENDING_BTC", "ots_proof_b64": ots_b64}).eq(
                "session_date", session_date
            ).execute()
            resumed_row["ots_status"] = "PENDING_BTC"
            resumed_row["ots_proof_b64"] = ots_b64
        except Exception:
            logger.warning(
                "[DailySeal] OTS stamp failed for resumed %s (Base tx %s persisted; will retry)",
                session_date,
                receipt.tx_hash,
                exc_info=True,
            )
    return resumed_row


async def seal_session(
    sb: Any,
    base_client: Any,
    ots_client: Any,
    *,
    session_date: str,
    seal_kind: str = "daily",
    page_size: int = PAGE_SIZE,
) -> dict[str, Any]:
    """Build chained daily/genesis manifest, anchor root on Base, persist seal, then stamp OTS."""
    if seal_kind not in {"genesis", "daily"}:
        raise ValueError(f"Invalid seal_kind: {seal_kind}")

    existing_resp = sb.table("daily_ledger_seals").select("*").eq("session_date", session_date).limit(1).execute()
    existing_rows = getattr(existing_resp, "data", None)
    existing = existing_rows[0] if isinstance(existing_rows, list) and existing_rows else None

    if existing is not None and existing.get("base_tx_hash") and existing.get("base_block_number") is None:
        return await _complete_resumed_seal(sb, base_client, ots_client, existing, session_date)

    prev_resp = (
        sb.table("daily_ledger_seals")
        .select("merkle_root, session_date, seal_kind, base_block_number, ots_status")
        .order("sealed_at", desc=True)
        .limit(10)
        .execute()
    )
    prev_rows = prev_resp.data if isinstance(prev_resp.data, list) else []
    prev_root = next(
        (
            r.get("merkle_root")
            for r in prev_rows
            if r.get("session_date") != session_date
            and (r.get("seal_kind") == "genesis" or str(r.get("session_date") or "") < session_date)
            and (r.get("base_block_number") is not None or r.get("ots_status") == "CONFIRMED")
        ),
        None,
    )

    public_portfolios = _public_portfolio_map(sb)

    def _trades_q() -> Any:
        q = sb.table("trades").select(
            "id, portfolio_id, ticker, signal, quantity, price, realized_pnl, executed_at, reasoning, alpaca_order_id, alpaca_status"
        )
        if seal_kind == "daily":
            start_iso, end_iso = _session_bounds_utc(session_date)
            q = q.gte("executed_at", start_iso).lt("executed_at", end_iso)
        return q

    def _atts_q() -> Any:
        q = sb.table("order_attestations").select(
            "client_order_id, trade_id, kind, order_id, symbol, side, status, filled_price, submitted_at"
        )
        if seal_kind == "daily":
            start_iso, end_iso = _session_bounds_utc(session_date)
            q = q.gte("submitted_at", start_iso).lt("submitted_at", end_iso)
        return q

    def _perf_q() -> Any:
        q = sb.table("portfolio_performance").select("portfolio_id, date, total_equity, cash_balance")
        if seal_kind == "daily":
            q = q.eq("date", session_date)
        return q

    raw_trades = _fetch_all_pages(_trades_q, order_col="id", page_size=page_size)
    cohort_trades = [
        _project_trade(t, public_portfolios[str(t["portfolio_id"])])
        for t in raw_trades
        if str(t.get("portfolio_id")) in public_portfolios
    ]
    cohort_trade_ids = {t["trade_id"] for t in cohort_trades}

    raw_atts = _fetch_all_pages(_atts_q, order_col="client_order_id", page_size=page_size)
    cohort_atts = [
        {
            "client_order_id": str(a.get("client_order_id") or ""),
            "trade_id": a.get("trade_id"),
            "kind": str(a.get("kind") or "trade"),
            "order_id": a.get("order_id"),
            "symbol": str(a.get("symbol") or "").upper(),
            "side": str(a.get("side") or "").lower(),
            "status": str(a.get("status") or ""),
            "filled_price": float(a["filled_price"]) if a.get("filled_price") is not None else None,
            "submitted_at": a.get("submitted_at"),
        }
        for a in raw_atts
        if (a.get("trade_id") is not None and str(a.get("trade_id")) in cohort_trade_ids)
        or str(a.get("kind") or "").lower() == "flatten"
    ]

    raw_perf = _fetch_all_pages(_perf_q, order_col="portfolio_id", page_size=page_size)
    cohort_perf = [
        {
            "portfolio_id": str(p["portfolio_id"]),
            "owner_id": public_portfolios[str(p["portfolio_id"])],
            "date": str(p.get("date") or ""),
            "total_equity": float(p.get("total_equity") or 0),
            "cash_balance": float(p.get("cash_balance") or 0),
        }
        for p in raw_perf
        if str(p.get("portfolio_id")) in public_portfolios
    ]

    manifest = build_session_manifest(
        session_date=session_date,
        seal_kind=seal_kind,
        prev_seal_root=prev_root,
        trades=cohort_trades,
        attestations=cohort_atts,
        performance=cohort_perf,
    )

    calldata_payload = build_seal_calldata_payload(
        session_date=session_date,
        seal_kind=seal_kind,
        prev_seal_root=prev_root,
        seal_merkle_root=manifest["merkle_root"],
        trade_count=len(cohort_trades),
        attestation_count=len(cohort_atts),
        portfolio_count=len(cohort_perf),
    )
    if existing is not None:
        is_anchored_or_inflight = bool(
            existing.get("base_tx_hash")
            or existing.get("base_block_number") is not None
            or existing.get("ots_status") not in (None, "UNSTAMPED")
        )
        if is_anchored_or_inflight and str(existing.get("merkle_root")) != str(manifest["merkle_root"]):
            raise RuntimeError(f"Refusing to overwrite anchored seal for {session_date} with a conflicting merkle root")
        if existing.get("base_tx_hash") and existing.get("base_block_number") is not None:
            return existing

    pending_anchor = (
        existing.get("anchor_address")
        if existing and existing.get("anchor_address")
        else getattr(base_client, "address", None) or getattr(base_client, "anchor_address", None) or "pending"
    )
    seal_row: dict[str, Any] = {
        "session_date": session_date,
        "seal_kind": seal_kind,
        "prev_seal_root": prev_root,
        "merkle_root": manifest["merkle_root"],
        "trade_count": len(cohort_trades),
        "attestation_count": len(cohort_atts),
        "portfolio_count": len(cohort_perf),
        "base_tx_hash": existing.get("base_tx_hash") if existing else None,
        "base_nonce": existing.get("base_nonce") if existing else None,
        "base_block_number": None,
        "base_block_timestamp": None,
        "anchor_address": pending_anchor,
        "ots_status": (existing.get("ots_status") if existing else None) or "UNSTAMPED",
        "ots_proof_b64": existing.get("ots_proof_b64") if existing else None,
        "manifest_json": manifest,
        "sealed_at": datetime.now(UTC).isoformat(),
    }
    # Write the pending seal before broadcasting so a crash cannot trigger a second Base tx.
    sb.table("daily_ledger_seals").upsert(seal_row, on_conflict="session_date").execute()

    receipt = await _anchor_seal_on_base(
        sb,
        base_client,
        calldata_payload=calldata_payload,
        manifest_root=manifest["merkle_root"],
        session_date=session_date,
    )

    # Persist the Base-anchored seal BEFORE OTS stamping so an OTS outage never re-triggers a second Base tx.
    seal_row.update(
        {
            "base_tx_hash": receipt.tx_hash,
            "base_nonce": receipt.nonce,
            "base_block_number": receipt.block_number,
            "base_block_timestamp": receipt.block_timestamp.isoformat(),
            "anchor_address": receipt.anchor_address,
            "sealed_at": datetime.now(UTC).isoformat(),
        }
    )
    sb.table("daily_ledger_seals").upsert(seal_row, on_conflict="session_date").execute()

    try:
        ots_bytes = await ots_client.stamp(manifest["merkle_root"])
        ots_b64 = base64.b64encode(ots_bytes).decode("ascii")
        sb.table("daily_ledger_seals").update({"ots_status": "PENDING_BTC", "ots_proof_b64": ots_b64}).eq(
            "session_date", session_date
        ).execute()
        seal_row["ots_status"] = "PENDING_BTC"
        seal_row["ots_proof_b64"] = ots_b64
    except Exception:
        logger.warning(
            "[DailySeal] OTS stamp failed for %s (Base tx %s persisted as UNSTAMPED; will retry)",
            session_date,
            receipt.tx_hash,
            exc_info=True,
        )

    logger.info(
        "[DailySeal] Sealed %s (%s): root=%s base_tx=%s trades=%d ots=%s",
        session_date,
        seal_kind,
        manifest["merkle_root"][:12],
        receipt.tx_hash,
        len(cohort_trades),
        seal_row["ots_status"],
    )
    return seal_row


async def upgrade_pending_seals(sb: Any, ots_client: Any) -> int:
    """Stamp UNSTAMPED seals and upgrade PENDING_BTC seals once Bitcoin blocks confirm."""
    unstamped = (
        sb.table("daily_ledger_seals")
        .select("id, session_date, merkle_root, base_block_number")
        .eq("ots_status", "UNSTAMPED")
        .execute()
        .data
        or []
    )
    progressed = 0
    for row in unstamped:
        if row.get("base_block_number") is None:
            continue
        try:
            ots_bytes = await ots_client.stamp(str(row["merkle_root"]))
            sb.table("daily_ledger_seals").update(
                {
                    "ots_status": "PENDING_BTC",
                    "ots_proof_b64": base64.b64encode(ots_bytes).decode("ascii"),
                }
            ).eq("session_date", row["session_date"]).execute()
            progressed += 1
        except Exception:
            logger.warning("[DailySeal] OTS retry stamp failed for %s", row.get("session_date"), exc_info=True)

    rows = (
        sb.table("daily_ledger_seals")
        .select("id, session_date, ots_proof_b64")
        .eq("ots_status", "PENDING_BTC")
        .execute()
        .data
        or []
    )
    for row in rows:
        b64 = row.get("ots_proof_b64")
        if not b64:
            continue
        try:
            raw = base64.b64decode(b64)
            new_ots, btc_height = await ots_client.upgrade(raw)
            if btc_height is not None:
                sb.table("daily_ledger_seals").update(
                    {
                        "ots_status": "CONFIRMED",
                        "ots_proof_b64": base64.b64encode(new_ots).decode("ascii"),
                        "btc_block_height": btc_height,
                        "upgraded_at": datetime.now(UTC).isoformat(),
                    }
                ).eq("session_date", row["session_date"]).execute()
                progressed += 1
        except Exception:
            logger.warning("[DailySeal] OTS upgrade failed for %s", row.get("session_date"), exc_info=True)
    return progressed
