"""Append-only VOID/AMEND outbox hook for legitimate trade repairs."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from anchoring.canonical import compute_content_key, is_anchored_owner
from core.config import logger


def enqueue_void_anchors(
    client: Any,
    *,
    owner_id: str,
    portfolio_id: str,
    legs: list[dict[str, Any]],
    reason: str,
) -> int:
    """Append explicit kind='void' outbox rows referencing each voided leg's content key.

    Never raises: a missing outbox table in a unit-test double or transient DB error
    must not block a legitimate ledger repair.
    """
    if not legs or not is_anchored_owner(owner_id):
        return 0
    rows: list[dict[str, Any]] = []
    now_iso = datetime.now(UTC).isoformat()
    for leg in legs:
        exec_at = leg.get("executed_at") or now_iso
        base_row = {
            "portfolio_id": portfolio_id,
            "ticker": str(leg.get("ticker") or "").upper(),
            "signal": str(leg.get("signal") or "").upper(),
            "quantity": leg.get("quantity", 0),
            "price": leg.get("price", 0),
            "realized_pnl": leg.get("realized_pnl"),
            "executed_at": exec_at,
        }
        ck = compute_content_key(base_row)
        rows.append(
            {
                "trade_id": leg.get("id"),
                "portfolio_id": portfolio_id,
                "owner_id": owner_id,
                "kind": "void",
                "content_key": ck,
                "ref_content_key": ck,
                "ticker": base_row["ticker"],
                "signal": base_row["signal"],
                "quantity": base_row["quantity"],
                "price": base_row["price"],
                "realized_pnl": base_row["realized_pnl"],
                "executed_at": exec_at,
                "reason": reason[:200],
                "status": "pending",
            }
        )
    try:
        client.table("ledger_anchor_outbox").upsert(rows, on_conflict="content_key,kind").execute()
        return len(rows)
    except Exception:
        logger.warning("[AnchorVoid] Could not enqueue %d void anchor(s) for %s", len(rows), owner_id, exc_info=True)
        return 0
