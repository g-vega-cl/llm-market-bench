"""Max Pain portfolio audit island: leftover detection and live-first auto-heal.

Detects 0DTE positions left open past the session close and, in auto-heal mode,
prefers a real exit pass over a modeled exit. Extracted from the general
portfolio auditor to keep that island under the 800-LOC ceiling.
"""

from datetime import datetime
from typing import Any

from core.config import logger
from execution.max_pain import SYS_MAX_PAIN_OWNER_ID


async def _attempt_live_max_pain_exit(client: Any, portfolio_id: str) -> bool:
    """Run one live Max Pain exit pass; return True when the book is flat afterwards."""
    try:
        from tasks.max_pain_task import run_max_pain_task

        await run_max_pain_task(action="exit", dry_run=False)
    except Exception:
        logger.exception("Live Max Pain exit pass failed; falling back to modeled exit")
        return False

    res = client.table("portfolio_positions").select("quantity").eq("portfolio_id", portfolio_id).execute()
    remaining = [p for p in (res.data or []) if int(p.get("quantity") or 0) > 0]
    open_shorts_res = (
        client.table("trades")
        .select("ticker")
        .eq("portfolio_id", portfolio_id)
        .eq("signal", "SHORT")
        .is_("realized_pnl", "null")
        .execute()
    )
    return not remaining and not (open_shorts_res.data or [])


async def audit_max_pain_portfolio(
    client: Any,
    port_by_owner: dict[str, Any],
    target_date: str | None,
    dates_to_check: list[str],
    now_ny: datetime,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Flag unliquidated sys-max-pain positions; never exit them from the auditor."""
    anomalies: list[dict[str, Any]] = []
    healed: list[dict[str, Any]] = []
    flagged: list[dict[str, Any]] = []

    mp_port = port_by_owner.get(SYS_MAX_PAIN_OWNER_ID)
    if not mp_port:
        return anomalies, healed, flagged

    mp_pid = mp_port["id"]
    mp_pos_res = (
        client.table("portfolio_positions")
        .select("ticker, quantity, average_cost_basis, last_updated_at")
        .eq("portfolio_id", mp_pid)
        .execute()
    )
    mp_positions = [pos for pos in (mp_pos_res.data or []) if int(pos.get("quantity") or 0) > 0]
    mp_shorts_res = (
        client.table("trades")
        .select("ticker, quantity, price, executed_at")
        .eq("portfolio_id", mp_pid)
        .eq("signal", "SHORT")
        .is_("realized_pnl", "null")
        .execute()
    )
    mp_shorts = mp_shorts_res.data or []
    if not mp_positions and not mp_shorts:
        return anomalies, healed, flagged

    today_ny_str = now_ny.date().isoformat()
    is_after_daily_close = (
        now_ny.hour >= 16
        or now_ny.weekday() in (5, 6)
        or now_ny.hour < 9
        or (now_ny.hour == 9 and now_ny.minute < 30)
        or bool(target_date and target_date < today_ny_str)
        or any(str(pos.get("last_updated_at") or "")[:10] < today_ny_str for pos in mp_positions)
        or any(str(short.get("executed_at") or "")[:10] < today_ny_str for short in mp_shorts)
    )
    if is_after_daily_close:
        mp_audit_date = target_date or (dates_to_check[-1] if dates_to_check else today_ny_str)
        held = [x["ticker"] for x in mp_positions] + [str(x.get("ticker") or "").upper() for x in mp_shorts]
        anomaly = {
            "date": mp_audit_date,
            "portfolio_id": mp_pid,
            "owner_id": SYS_MAX_PAIN_OWNER_ID,
            "type": "UNLIQUIDATED_MAX_PAIN_POSITION",
            "details": f"Max Pain portfolio holds {len(held)} unliquidated 0DTE position(s) after session close: {held}",
        }
        anomalies.append(anomaly)
        flagged.append(anomaly)

    return anomalies, healed, flagged
