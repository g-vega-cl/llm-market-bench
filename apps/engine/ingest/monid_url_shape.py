"""URL-shape rules for the Monid lane's pre-reserve junk filter.

A calendar page, a quote table or a two-segment listing costs a fetch exactly like an
article does, so the shape is judged before ``monid_reserve`` is called and the vendor unit
is never spent. Nothing here judges relevance — Jev does that after the fetch.

Deliberately absent: a path-depth rule and an opaque-ID rule. Both were measured against the
stored corpus and rejected real articles (7 of the first 36 stored rows are single-segment
slugs; ``tokenpost.com/news/investing/70815`` and ``mtimes.net/article/1848`` are numeric).
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

# Hosts whose every path is either a social post, a pure calendar or an evergreen hub.
DENY_HOSTS: frozenset[str] = frozenset(
    {
        "facebook.com",
        "instagram.com",
        "threads.com",
        "forexfundamentals.com",
        "helious.io",
        "macrobullseye.com",
        "exalytics.ai",
    }
)

# Exact, lowercased path segments. `calendars` covers the ECB, `mpmsche_minu` the BoJ.
DENY_SEGMENTS: frozenset[str] = frozenset(
    {
        "economic-calendar",
        "calendar",
        "calendars",
        "schedule",
        "schedules",
        "quote",
        "quotes",
        "indices",
        "topics",
        "topic",
        "mpmsche",
        "mpmsche_minu",
    }
)

# A listing is a shallow path whose last segment names the collection, not an item.
DENY_LISTING_LAST: frozenset[str] = frozenset({"banks", "central-banks", "indices"})
MAX_LISTING_SEGMENTS = 2

# Release listings whose shape no segment name can express.
DENY_HOST_PATH_PREFIXES: tuple[tuple[str, str], ...] = (
    ("bankofengland.co.uk", "/monetary-policy/upcoming-mpc-dates"),
    ("rbi.org.in", "/scripts/bs_pressreleasedisplay.aspx"),
    ("rbi.org.in", "/scripts/bs_viewbulletin.aspx"),
)
PBC_INDEX_PATH = re.compile(r"^/en/\d+/index\.html$", re.IGNORECASE)
PBC_HOST = "pbc.gov.cn"

# `forbes.com/advisor/...` is a publisher section; another site's `/advisor/` may be an article.
FORBES_ADVISOR_HOST = "forbes.com"


def url_junk_reason(url: str) -> str | None:
    """Why this URL cannot be an article, or ``None`` when it may be one."""
    parts = urlsplit(url)
    host = parts.netloc.casefold()
    segments = [segment for segment in parts.path.split("/") if segment]
    if not segments:
        return "root"

    for denied in DENY_HOSTS:
        if host == denied or host.endswith("." + denied):
            return f"host:{denied}"

    lowered = [segment.casefold() for segment in segments]
    for token in lowered:
        if token in DENY_SEGMENTS:
            return f"segment:{token}"
        if token == "advisor" and (host == FORBES_ADVISOR_HOST or host.endswith("." + FORBES_ADVISOR_HOST)):
            return "segment:advisor"

    if len(segments) <= MAX_LISTING_SEGMENTS and lowered[-1] in DENY_LISTING_LAST:
        return "listing"

    path = parts.path.casefold()
    for suffix, prefix in DENY_HOST_PATH_PREFIXES:
        # A listing has no identifying query string; `BS_PressReleaseDisplay.aspx?prid=56038`
        # is the release itself and must survive.
        if parts.query:
            break
        if (host == suffix or host.endswith("." + suffix)) and path.startswith(prefix):
            return f"path:{prefix}"
    if PBC_HOST in host and PBC_INDEX_PATH.fullmatch(path):
        return "pbc-index"
    return None
