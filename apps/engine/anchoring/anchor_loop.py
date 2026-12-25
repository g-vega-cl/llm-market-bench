"""MiniPC live Base anchor daemon loop + single-signer daily seal coordinator."""

from __future__ import annotations

import asyncio
import os
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from anchoring.base_client import DEFAULT_BASE_RPC, BaseAnchorClient
from anchoring.canonical import (
    build_batch_payload,
    compute_item_hash,
    encode_batch_calldata,
)
from anchoring.daily_seal import seal_session, upgrade_pending_seals
from anchoring.ots_client import OpenTimestampsClient
from core.config import logger
from core.db import get_db_client

ANCHOR_INTERVAL_SECONDS = 20
DELAYED_LAG_THRESHOLD_SECONDS = 60
ALERT_LAG_THRESHOLD_SECONDS = 120
DEFAULT_LOW_ETH_THRESHOLD = 0.002
_ET = ZoneInfo("America/New_York")


def _parse_ts(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)
    raw = str(value).strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    return datetime.fromisoformat(raw).astimezone(UTC)


def _send_telegram_alert(message: str) -> None:
    """Best-effort operational alert via existing Telegram bot env vars."""
    token = (os.getenv("TELEGRAM_OPERATOR_BOT_TOKEN") or os.getenv("TELEGRAM_BOT_TOKEN") or "").strip()
    chat_id = (os.getenv("TELEGRAM_OPERATOR_CHAT_ID") or os.getenv("TELEGRAM_CHAT_ID") or "").strip()
    if not token or not chat_id:
        logger.warning("[AnchorAlert] %s", message)
        return
    try:
        import httpx

        httpx.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": f"[Benchify On-Chain Anchor] {message}"},
            timeout=10.0,
        )
    except Exception:
        logger.warning("[AnchorAlert] Telegram send failed: %s", message, exc_info=True)


def _finalize_confirmed_batch(
    sb: Any,
    *,
    batch_id: str,
    payload: dict[str, Any],
    receipt: Any,
    trade_id_by_key: dict[tuple[str, str], str | None],
    outbox_ids: list[str] | None,
) -> int:
    """Persist confirmed block metadata, ledger_anchor_items, and mark outbox rows anchored."""
    sb.table("ledger_anchor_batches").update(
        {
            "status": "confirmed",
            "tx_hash": receipt.tx_hash,
            "block_number": receipt.block_number,
            "block_timestamp": receipt.block_timestamp.isoformat(),
            "raw_tx_hex": None,
        }
    ).eq("id", batch_id).execute()

    max_lag = 0
    item_rows: list[dict[str, Any]] = []
    for norm in payload.get("items") or []:
        exec_ts = _parse_ts(norm["executed_at"])
        lag_sec = max(0, int((receipt.block_timestamp - exec_ts).total_seconds()))
        max_lag = max(max_lag, lag_sec)
        ck = str(norm["content_key"])
        kind = str(norm["kind"])
        item_rows.append(
            {
                "batch_id": batch_id,
                "trade_id": trade_id_by_key.get((ck, kind)),
                "portfolio_id": norm["portfolio_id"],
                "owner_id": norm["owner_id"],
                "content_key": ck,
                "kind": kind,
                "item_hash": compute_item_hash(norm),
                "ref_item_hash": norm.get("ref_content_key"),
                "reasoning_sha256": norm.get("reasoning_sha256"),
                "executed_at": exec_ts.isoformat(),
                "block_timestamp": receipt.block_timestamp.isoformat(),
                "anchor_lag_seconds": lag_sec,
                "is_delayed": lag_sec > DELAYED_LAG_THRESHOLD_SECONDS,
                "tx_hash": receipt.tx_hash,
                "nonce": receipt.nonce,
            }
        )

    if item_rows:
        sb.table("ledger_anchor_items").upsert(item_rows, on_conflict="content_key,kind").execute()

    if outbox_ids:
        sb.table("ledger_anchor_outbox").update({"status": "anchored", "last_error": None}).in_(
            "id", outbox_ids
        ).execute()
    elif item_rows:
        keys = [r["content_key"] for r in item_rows]
        sb.table("ledger_anchor_outbox").update({"status": "anchored", "last_error": None}).in_(
            "content_key", keys
        ).execute()
    return max_lag


async def reconcile_broadcasting_batches(sb: Any, base_client: Any) -> int:
    """Reconcile any in-flight 'broadcasting' batch before minting a new nonce.

    Never mints a new nonce: either confirms the existing tx_hash or re-broadcasts
    the exact same signed raw_tx_hex.
    """
    inflight = (
        sb.table("ledger_anchor_batches")
        .select("id, nonce, tx_hash, raw_tx_hex, payload_kind, payload_json")
        .eq("status", "broadcasting")
        .order("nonce", desc=False)
        .execute()
        .data
        or []
    )
    reconciled = 0
    for row in inflight:
        nonce = int(row["nonce"])
        tx_hash = str(row["tx_hash"])
        receipt = await base_client.get_confirmed_receipt(tx_hash, nonce=nonce)
        if receipt is None and row.get("raw_tx_hex"):
            try:
                await base_client.broadcast_raw(row["raw_tx_hex"])
            except Exception as exc:
                logger.warning("[BaseAnchor] Re-broadcast of nonce %d (%s) returned: %s", nonce, tx_hash, exc)
            receipt = await base_client.wait_for_confirmed_receipt(tx_hash, nonce=nonce)
        if receipt is None:
            continue
        payload = row.get("payload_json") or {}
        if row.get("payload_kind", "batch") == "batch":
            _finalize_confirmed_batch(
                sb,
                batch_id=row["id"],
                payload=payload,
                receipt=receipt,
                trade_id_by_key={},
                outbox_ids=None,
            )
        else:
            sb.table("ledger_anchor_batches").update(
                {
                    "status": "confirmed",
                    "tx_hash": receipt.tx_hash,
                    "block_number": receipt.block_number,
                    "block_timestamp": receipt.block_timestamp.isoformat(),
                    "raw_tx_hex": None,
                }
            ).eq("id", row["id"]).execute()
        reconciled += 1
    return reconciled


async def drain_outbox_once(
    sb: Any,
    base_client: Any,
    *,
    batch_limit: int = 50,
    alert_fn: Callable[[str], None] | None = None,
    low_eth_threshold: float = DEFAULT_LOW_ETH_THRESHOLD,
) -> dict[str, Any]:
    """Reconcile in-flight batches, then claim pending outbox rows and commit one Base batch tx."""
    reconciled = await reconcile_broadcasting_batches(sb, base_client)
    claimed_resp = sb.rpc("claim_ledger_anchor_outbox", {"p_limit": batch_limit}).execute()
    claimed: list[dict[str, Any]] = claimed_resp.data or []
    if not claimed:
        return {"anchored": 0, "reconciled": reconciled, "error": None}

    ids = [row["id"] for row in claimed]
    persisted_intent = False
    try:
        prev_resp = sb.table("ledger_anchor_batches").select("batch_root").order("nonce", desc=True).limit(1).execute()
        prev_root = prev_resp.data[0]["batch_root"] if prev_resp.data else None

        payload = build_batch_payload(items=claimed, prev_batch_root=prev_root)
        calldata = encode_batch_calldata(payload)
        prepared = await base_client.prepare_calldata(calldata)

        # Write-before-broadcast: record intent row with precomputed tx_hash/nonce first.
        batch_insert = (
            sb.table("ledger_anchor_batches")
            .insert(
                {
                    "nonce": prepared.nonce,
                    "chain_id": prepared.chain_id,
                    "anchor_address": prepared.anchor_address,
                    "payload_kind": "batch",
                    "status": "broadcasting",
                    "tx_hash": prepared.tx_hash,
                    "raw_tx_hex": prepared.raw_hex,
                    "batch_root": payload["root"],
                    "prev_batch_root": prev_root,
                    "payload_json": payload,
                    "item_count": len(claimed),
                }
            )
            .execute()
        )
        batch_id = batch_insert.data[0]["id"]
        persisted_intent = True

        tx_hash = await base_client.broadcast_raw(prepared.raw_hex)
        receipt = await base_client.wait_for_confirmed_receipt(tx_hash, nonce=prepared.nonce)

        trade_id_by_key = {
            (norm["content_key"], norm["kind"]): raw_row.get("trade_id")
            for raw_row, norm in zip(claimed, payload["items"], strict=True)
        }
        max_lag = _finalize_confirmed_batch(
            sb,
            batch_id=batch_id,
            payload=payload,
            receipt=receipt,
            trade_id_by_key=trade_id_by_key,
            outbox_ids=ids,
        )

        notify = alert_fn or _send_telegram_alert
        if max_lag > ALERT_LAG_THRESHOLD_SECONDS:
            notify(f"Base anchor lag {max_lag}s on tx {receipt.tx_hash} ({len(claimed)} items).")

        try:
            bal = await base_client.get_balance_eth()
            if bal < low_eth_threshold:
                notify(f"Low Base anchor ETH balance: {bal:.6f} ETH on {base_client.address}.")
        except Exception:
            logger.warning("[BaseAnchor] Balance probe failed", exc_info=True)

        return {
            "anchored": len(claimed),
            "reconciled": reconciled,
            "tx_hash": receipt.tx_hash,
            "max_lag": max_lag,
            "error": None,
        }
    except Exception as exc:
        logger.exception("[BaseAnchor] Batch commit failed for %d outbox row(s)", len(claimed))
        # Only release outbox rows back to pending if we failed BEFORE persisting the broadcasting intent.
        # Otherwise leave them 'anchoring' so reconcile_broadcasting_batches resolves the exact same nonce.
        if not persisted_intent:
            sb.table("ledger_anchor_outbox").update({"status": "pending", "last_error": str(exc)[:500]}).in_(
                "id", ids
            ).execute()
        return {"anchored": 0, "reconciled": reconciled, "error": str(exc)}


async def run_anchor_loop(
    *,
    interval_seconds: int = ANCHOR_INTERVAL_SECONDS,
    broadcaster: Any = None,
) -> None:
    """Single-signer daemon loop for live Base bursts, daily post-close seals, and OTS upgrades."""
    priv_key = os.getenv("BASE_ANCHOR_PRIVATE_KEY", "").strip()
    if not priv_key:
        logger.info("[BaseAnchor] BASE_ANCHOR_PRIVATE_KEY unset; on-chain anchor loop idling.")
        while True:
            await asyncio.sleep(300)

    rpc_url = os.getenv("BASE_RPC_URL", DEFAULT_BASE_RPC).strip()
    fallback_url = os.getenv("BASE_RPC_FALLBACK_URL", DEFAULT_BASE_RPC).strip()
    base_client = BaseAnchorClient(private_key=priv_key, rpc_url=rpc_url, fallback_rpc_url=fallback_url)
    ots_client = OpenTimestampsClient()
    sb = get_db_client()
    sealed_dates: set[str] = set()
    last_upgrade_check = 0.0

    logger.info("[BaseAnchor] Started single-signer loop for %s (every %ds)", base_client.address, interval_seconds)
    while True:
        try:
            await drain_outbox_once(sb, base_client)

            now_et = datetime.now(_ET)
            session_str = now_et.strftime("%Y-%m-%d")
            if (
                now_et.weekday() < 5
                and (now_et.hour > 16 or (now_et.hour == 16 and now_et.minute >= 15))
                and session_str not in sealed_dates
            ):
                existing = (
                    sb.table("daily_ledger_seals")
                    .select("session_date, base_block_number")
                    .eq("session_date", session_str)
                    .limit(1)
                    .execute()
                )
                row = existing.data[0] if isinstance(existing.data, list) and existing.data else None
                if row is None or row.get("base_block_number") is None:
                    sealed = await seal_session(
                        sb, base_client, ots_client, session_date=session_str, seal_kind="daily"
                    )
                    if isinstance(sealed, dict) and sealed.get("base_block_number") is not None:
                        sealed_dates.add(session_str)
                else:
                    sealed_dates.add(session_str)

            now_mono = asyncio.get_running_loop().time()
            if now_mono - last_upgrade_check >= 1800:
                await upgrade_pending_seals(sb, ots_client)
                last_upgrade_check = now_mono

            if broadcaster is not None and hasattr(broadcaster, "record_loop_ok"):
                broadcaster.record_loop_ok("onchain_anchor", interval_seconds)
        except Exception:
            logger.exception("[BaseAnchor] Unhandled error in anchor loop tick")
        await asyncio.sleep(interval_seconds)
