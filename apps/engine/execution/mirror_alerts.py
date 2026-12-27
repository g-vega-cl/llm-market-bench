"""Mirror-alert digests: the one message a lane gets when a leg has no venue order.

Separate from `attestation.py` only for size: the receipt sweep and the digest are the
same concern, but the sweep is already at the file ceiling.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from core.config import logger

ALERT_SLOT_FIRST = "first"
ALERT_SLOT_CLOSE = "close"
ALERT_TTL_HOURS = 4
ALERT_TICKER_PREFIX = "MIRROR_ALERT_"


def _et_session_date(now: datetime) -> str:
    from core.time_utils import EASTERN_TZ

    return now.astimezone(EASTERN_TZ).date().isoformat()


def enqueue_mirror_alert(
    sb: Any,
    *,
    lane: str,
    trade: dict[str, Any],
    now: datetime | None = None,
    slot: str = ALERT_SLOT_FIRST,
    trade_ids: list[str] | None = None,
) -> bool:
    """One Telegram digest per (lane, session, slot), carrying the leg ids.

    The row is a broadcast, not a trade: `kind='mirror_alert'`, a pre-rendered `body`,
    and `meta.trade_ids` so the close check can join it. A deterministic trade_id makes
    `(trade_id, channel)` dedupe the digest; a sent digest is immutable, so a later
    failure opens the next generation instead of being lost. The same legs never open a
    second generation: a sent digest already names them (2026-12-14: four lanes re-sent
    the same alert, because the generation came from the leg count and the sweep ran
    every 30 s).
    """
    if sb is None:
        return False
    now = now or datetime.now(UTC)
    session = _et_session_date(now)
    ids = sorted({str(t) for t in (trade_ids or [trade.get("id")]) if t})
    marker = f"{ALERT_TICKER_PREFIX}{str(slot).upper()}"
    try:
        from core.time_utils import EASTERN_TZ
        from trading.market_calendar import get_market_calendar

        local = now.astimezone(EASTERN_TZ)
        bounds = get_market_calendar().session_for(local.date())
        session_start = (
            bounds[0].astimezone(UTC).isoformat()
            if bounds is not None
            else local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(UTC).isoformat()
        )
        prior = (
            sb.table("trade_broadcasts")
            .select("trade_id,status,meta,quantity", count="exact")
            .eq("owner_id", lane)
            .eq("kind", "mirror_alert")
            .eq("ticker", marker)
            .gte("executed_at", session_start)
            .order("created_at", desc=True)
            .execute()
        )
        history = list(getattr(prior, "data", None) or [])
        prior_count = getattr(prior, "count", None)
    except Exception:
        logger.exception("[Alpaca] Could not read prior mirror alerts for %s", lane)
        history = []
        prior_count = None

    pending = next((row for row in history if row.get("status") == "pending"), None)
    already_named: set[str] = set()
    for row in history:
        if row.get("status") not in ("sent", "sending"):
            continue
        meta = row.get("meta") if isinstance(row.get("meta"), dict) else {}
        already_named |= {str(leg) for leg in meta.get("trade_ids", [])}

    merged: list[str] = list(ids)
    digest_id: str
    if pending is not None:
        digest_id = str(pending["trade_id"])
        old_meta = pending.get("meta") if isinstance(pending.get("meta"), dict) else {}
        merged = sorted({*old_meta.get("trade_ids", []), *ids})
    elif set(ids) <= already_named:
        logger.info("[Alpaca] Mirror alert for %s already names these legs; not resending", lane)
        return False
    else:
        generation = (prior_count if isinstance(prior_count, int) else len(history)) + 1
        digest_id = str(uuid5(NAMESPACE_URL, f"{lane}|{session}|{slot}|{generation}"))
        # A new generation names everything so far, not only the newly found leg.
        merged = sorted({*already_named, *ids})

    prices = [t.get("ticker") for t in [trade] if t.get("ticker")]
    body = f"Mirror alert [{lane}] {len(merged)} leg(s) without a venue order — {', '.join(str(p) for p in prices)}"
    row = {
        "trade_id": digest_id,
        "channel": "telegram",
        "portfolio_id": str(trade.get("portfolio_id")),
        "owner_id": lane,
        "ticker": marker,
        "quantity": len(merged),
        "executed_at": now.isoformat(),
        "status": "pending",
        "kind": "mirror_alert",
        "body": body,
        "meta": {"trade_ids": merged, "count": len(merged), "slot": slot},
        # The live table defaults deliver_by to two minutes; an alert cut off that fast
        # is a message nobody sees.
        "deliver_by": (now + timedelta(hours=ALERT_TTL_HOURS)).isoformat(),
    }
    try:
        sb.table("trade_broadcasts").upsert(row, on_conflict="trade_id,channel").execute()
        return True
    except Exception:
        logger.exception("[Alpaca] Could not enqueue mirror alert for %s", lane)
        return False


def alert_unmirrored_session(sb: Any, *, now: datetime | None = None, slot: str = ALERT_SLOT_CLOSE) -> int:
    """Name every leg of the session that never got a venue order, once per lane."""
    if sb is None:
        return 0
    now = now or datetime.now(UTC)
    try:
        from core.time_utils import EASTERN_TZ
        from trading.market_calendar import get_market_calendar

        local = now.astimezone(EASTERN_TZ)
        session = get_market_calendar().session_for(local.date())
        open_iso = (
            session[0].astimezone(UTC).isoformat()
            if session is not None
            else local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(UTC).isoformat()
        )
        trades = (
            sb.table("trades")
            .select("id,portfolio_id,ticker,signal,alpaca_status")
            .gte("executed_at", open_iso)
            .is_("alpaca_order_id", "null")
            .order("executed_at", desc=False)
            .limit(500)
            .execute()
        )
        portfolios = sb.table("portfolios").select("id,owner_id,cohort").execute()
    except Exception:
        logger.exception("[Alpaca] Could not read the session's unmirrored legs")
        return 0
    owners = {
        str(p["id"]): (str(p.get("owner_id") or ""), str(p.get("cohort") or "").strip().lower())
        for p in (getattr(portfolios, "data", None) or [])
    }
    by_lane: dict[str, list[dict[str, Any]]] = {}
    for t in getattr(trades, "data", None) or []:
        if str(t.get("alpaca_status") or "") in ("BACKFILLED", "DISABLED", "NO_MIRROR"):
            continue
        lane, cohort = owners.get(str(t.get("portfolio_id")), ("", ""))
        if lane and cohort != "swarm" and not lane.strip().lower().startswith("swarm-"):
            by_lane.setdefault(lane, []).append(t)
    sent = 0
    for lane, legs in by_lane.items():
        if enqueue_mirror_alert(
            sb, lane=lane, trade=legs[0], now=now, slot=slot, trade_ids=[str(t["id"]) for t in legs]
        ):
            sent += 1
    if sent:
        logger.info("[Alpaca] Mirror alert queued for %d lane(s)", sent)
    return sent
