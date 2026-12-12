"""Refuse to write a leg the venue cannot receive.

A trade stamped after the bell cannot carry a venue order: the sweep is session-gated and
an order sent post-close fills at the next open, which the product copy calls a backfilled
trade. So every writer checks here before its first insert.

Two things this deliberately does not do:

* it never treats an unreadable calendar as "closed" for writes — a clock blip at 09:31
  must not cost a session's entries. Unknown is resolved by offline ET arithmetic and
  logged;
* it does not look at the venue. The venue's own rejection is evidence and is recorded;
  this guard is only about the clock.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime, time

from core.config import logger
from core.time_utils import EASTERN_TZ

NOMINAL_OPEN = time(9, 30)
NOMINAL_CLOSE = time(16, 0)
ENFORCE = "enforce"


class OutOfSessionLegError(RuntimeError):
    """A writer tried to write a leg that no in-session sweep could ever attest."""


def _mode() -> str:
    return (os.getenv("MIRROR_SESSION_GUARD") or "log").strip().lower()


def session_state(now_utc: datetime) -> str:
    """``open`` / ``closed`` / ``unknown`` for the regular session."""
    try:
        from trading.market_calendar import get_market_calendar

        session = get_market_calendar().session_for(now_utc.astimezone(EASTERN_TZ).date())
        if session is None:
            return "closed"
        return "open" if session[0] <= now_utc < session[1] else "closed"
    except Exception:
        logger.exception("[mirror-guard] Session lookup failed")
        return "unknown"


def require_session(now_utc: datetime | None = None) -> None:
    """Raise (enforce) or warn (log) when the current instant is outside the session."""
    now = now_utc or datetime.now(UTC)
    state = session_state(now)
    if state == "open":
        return
    if state == "unknown":
        local = now.astimezone(EASTERN_TZ)
        if local.weekday() < 5 and NOMINAL_OPEN <= local.time() < NOMINAL_CLOSE:
            logger.warning("[mirror-guard] Calendar unavailable at %s; nominal hours say open", local)
            return
    message = f"leg refused: {state} session at {now.isoformat()}"
    if _mode() == ENFORCE:
        raise OutOfSessionLegError(message)
    logger.warning("[mirror-guard] would_refuse: %s", message)
