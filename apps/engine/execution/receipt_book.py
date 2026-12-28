"""The receipt book's read and claim primitives.

Every order this engine sends to a venue is evidence, and the row that records it has to
exist *before* the order does. That ordering is now enforced by a claim rather than implied
by a guard read: on 2026-12-10 and 2026-12-11 a lane's one-share order filled while its row
did not land (the reconciler wrote it minutes later from the venue record), so the unattested
sweep read "no receipt" 63-89 s later and sent a *second* order for the same trade. Alpaca
has no idempotency on our behalf, so the second order filled too. `client_order_id` is
UNIQUE, which makes the insert the lock: exactly one caller gets a row back, and the loser
submits nothing.

Nothing here retries an order. A claim that outlives its process leaves a `SUBMITTING` row
with no order id, which is a visible gap the close check alerts on — strictly better than an
invisible second fill.
"""

from __future__ import annotations

from typing import Any

from core.config import logger

RECEIPT_UNKNOWN = "UNKNOWN"
#: Claimed, order not yet confirmed. The row is later rewritten with the venue's answer.
SUBMITTING = "SUBMITTING"
_NON_TERMINAL_STATUSES = frozenset({"PENDING_OPEN", "SUBMITTING", "SUBMITTED", "ERROR"})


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
            .select("client_order_id,status,order_id,attest_qty,attempts")
            .eq("trade_id", str(trade_id))
            .eq("kind", "trade")
            .execute()
        )
    except Exception:
        # Fail closed: a receipt we could not read is not a receipt that does not exist. The
        # caller refuses to submit on UNKNOWN, because a PostgREST blip must not become a
        # second venue order for one ledger trade.
        logger.exception("[Alpaca] Could not check for an existing receipt on trade %s", trade_id)
        return {"client_order_id": None, "status": RECEIPT_UNKNOWN, "order_id": None, "attest_qty": None}
    data = getattr(res, "data", None)
    rows = data if isinstance(data, list) else []
    if not rows:
        return None
    # An ERROR row means our side failed before the venue saw it, so a fresh attempt is
    # the right move; every other status is evidence that an order already exists. Two
    # spellings of one portfolio can produce both, so prefer the non-ERROR evidence: a
    # retry that adopts the ERROR row would open a second cid while an order is live.
    return next((row for row in rows if row.get("status") != "ERROR"), rows[0])


def claim_receipt(sb: Any, row: dict[str, Any], *, replace: bool = False, expected_status: str = "ERROR") -> bool:
    """Take ownership of a trade's receipt row; False when another caller already owns it.

    Both branches must be atomic, because both answer "may I send this order?":

    * a fresh receipt is an INSERT with ``resolution=ignore-duplicates`` on the UNIQUE
      ``client_order_id``, so the row comes back to exactly one caller;
    * a retry over a row whose last attempt is in ``expected_status`` (``ERROR`` or
      ``PENDING_OPEN``) is a conditional UPDATE that only matches while the row still
      holds that status.
    """
    if sb is None:
        return True
    try:
        table = sb.table("order_attestations")
        if replace:
            pending = table.update(row).eq("client_order_id", row["client_order_id"]).eq("status", expected_status)
        else:
            pending = table.upsert(row, on_conflict="client_order_id", ignore_duplicates=True)
        res = pending.execute()
    except Exception:
        # No claim means no order: an unreadable book must not become a second fill.
        logger.exception("[Alpaca] Could not claim receipt %s; refusing to send", row.get("client_order_id"))
        return False
    return bool(getattr(res, "data", None))


def is_filled_receipt(sb: Any, cid: str | None) -> bool | None:
    """True if FILLED, False if confirmed non-FILLED/absent, None if unreadable."""
    if sb is None or not cid:
        return False
    try:
        res = sb.table("order_attestations").select("status").eq("client_order_id", str(cid)).limit(1).execute()
        data = getattr(res, "data", None)
        if isinstance(data, list) and data and isinstance(data[0], dict):
            return str(data[0].get("status") or "").upper() == "FILLED"
        return False
    except Exception:
        logger.exception("[Alpaca] Could not check existing receipt status for %s", cid)
        return None


def write_row(sb: Any, row: dict[str, Any]) -> None:
    """Upsert the receipt row with the venue's answer (never downgrades terminal FILLED)."""
    if sb is None:
        return
    cid = row.get("client_order_id")
    incoming_status = str(row.get("status") or "").upper()
    if incoming_status != "FILLED":
        filled_state = is_filled_receipt(sb, cid)
        if filled_state is True:
            logger.info("[Alpaca] Preserving terminal FILLED status on receipt %s (ignoring %s)", cid, incoming_status)
            return
        if filled_state is None:
            logger.warning(
                "[Alpaca] Refusing to overwrite receipt %s with %s: existing status unreadable",
                cid,
                incoming_status,
            )
            return
    try:
        sb.table("order_attestations").upsert(row, on_conflict="client_order_id").execute()
    except Exception:
        logger.exception("[Alpaca] Failed to write attestation row %s", cid)


def lane_for_trade(sb: Any, trade: dict[str, Any]) -> str | None:
    """The lane string the owning lane uses for itself, so both callers build one cid.

    Every lane attests under `portfolios.owner_id` (`Portfolio.execute_trade`), while the
    unattested sweep used to attest under `trades.portfolio_id` — the same portfolio spelled
    two ways, which is how one trade got two filled one-share orders on 2026-12-10/11. A claim
    only collides when the ids match, so an unreadable owner is a refusal: attesting under the
    uuid would send an order the lane's own receipt cannot block.
    """
    if str(trade.get("reasoning_source") or "").strip().lower() == "swarm":
        return None
    pid = trade.get("portfolio_id")
    if not pid:
        return "sys"
    try:
        res = sb.table("portfolios").select("owner_id,cohort").eq("id", str(pid)).limit(1).execute()
        rows = getattr(res, "data", None) or []
        row = rows[0] if rows else {}
        owner = str(row.get("owner_id") or "")
        cohort = str(row.get("cohort") or "").strip().lower()
    except Exception:
        logger.exception("[Alpaca] Could not read the owner of portfolio %s", pid)
        return None
    if cohort == "swarm" or owner.strip().lower().startswith("swarm-"):
        return None
    if not owner:
        logger.warning("[Alpaca] Portfolio %s has no owner_id; leaving its leg for the next pass", pid)
        return None
    return owner
