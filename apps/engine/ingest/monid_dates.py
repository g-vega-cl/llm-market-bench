"""Publisher-date normalisation for the Monid lanes.

Extracted from ``ingest/monid_news.py`` to keep that module under the 800-LOC hard ceiling.
The rule it encodes is one sentence long: trust a parseable publisher date, refuse anything
older than a day or dated in the future, and never re-stamp a dateless item as "now".
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Any

MAX_AGE = timedelta(hours=24)
MAX_FUTURE_SKEW = timedelta(minutes=5)

RELATIVE_DATE = re.compile(r"^(?P<value>\d+)\s+(?P<unit>minute|hour|day|week)s?\s+ago$", re.IGNORECASE)
_RELATIVE_UNITS = {
    "minute": timedelta(minutes=1),
    "hour": timedelta(hours=1),
    "day": timedelta(days=1),
    "week": timedelta(weeks=1),
}


def parse_published(raw: Any, now: datetime, window_start: datetime, index: int) -> str | None:
    """Normalise a publisher date to ISO-8601 UTC, or decide the item is unusable.

    Returns ``None`` when a date is present but unparseable (never re-stamp an article as
    fresh), when the item is older than :data:`MAX_AGE`, or when it claims a future date.
    The fallback is the search-window start, advanced by ``index`` seconds so a batch cannot
    collide on one timestamp inside a ``limit 15`` brief.
    """
    if isinstance(raw, str) and raw.strip():
        parsed = _parse_date_text(raw, now)
        if parsed is None:
            return None
        if parsed > now + MAX_FUTURE_SKEW or now - parsed > MAX_AGE:
            return None
        return parsed.isoformat()

    stamp = window_start + timedelta(seconds=max(index, 0))
    if now - stamp > MAX_AGE:
        return None
    return stamp.isoformat()


def _parse_date_text(raw: str, now: datetime) -> datetime | None:
    text = raw.strip()
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        match = RELATIVE_DATE.match(text)
        if match:
            unit = _RELATIVE_UNITS[match.group("unit").lower()]
            return now - unit * int(match.group("value"))
        try:
            parsed = parsedate_to_datetime(text)
        except (TypeError, ValueError):
            return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)
