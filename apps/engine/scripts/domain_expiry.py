"""Domain expiry watch: RDAP against the registry, with the bootstrap as the fast path.

`rdap.org` is a bootstrap in front of the registries. It rate-limits and 503s, and on
2026-12-11 it answered nothing for `clvg.uk` while Nominet published `expiration 2027-02-25`
normally — so the watch reported a failed check for a domain that is fine for another 76
days, and every failure of that kind trains the reader to ignore the one that matters.

So: ask the bootstrap first, ask the registry itself second, and report `UNKNOWN` only when
both are unreachable. Silence stays the healthy state; a line means read it.

Prints one line per domain inside ``threshold_days`` of expiry, one `UNKNOWN` line per domain
the registries would not answer for, and nothing when everything is far away. Read-only.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Callable, Iterable
from datetime import UTC, date, datetime

import requests

BOOTSTRAP = "https://rdap.org/domain/{domain}"
#: TLD -> that registry's own RDAP base. Only what this watch actually asks about.
REGISTRY: dict[str, str] = {
    "uk": "https://rdap.nominet.uk/uk/domain/{domain}",
    "dev": "https://pubapi.registry.google/rdap/domain/{domain}",
}
TIMEOUT_SECONDS = 20
_ACCEPT = {"accept": "application/rdap+json"}


def expiration_date(doc: dict) -> str | None:
    """``YYYY-MM-DD`` from an RDAP document's expiration event, or None when it has none."""
    for event in doc.get("events") or []:
        if str(event.get("eventAction") or "").lower() != "expiration":
            continue
        raw = str(event.get("eventDate") or "")
        if not raw:
            continue
        return raw.split("T", 1)[0]
    return None


def registry_url(domain: str) -> str | None:
    """The registry's own RDAP endpoint for ``domain``, when this watch knows the TLD."""
    tld = domain.rsplit(".", 1)[-1].lower()
    template = REGISTRY.get(tld)
    return template.format(domain=domain) if template else None


def _fetch_expiry(url: str, get: Callable) -> str | None:
    try:
        response = get(url, headers=_ACCEPT, timeout=TIMEOUT_SECONDS)
        response.raise_for_status()
        return expiration_date(response.json())
    except Exception:
        return None


def expiry_of(domain: str, get: Callable = requests.get) -> str | None:
    """Expiration date from the bootstrap, else from the registry, else None."""
    for url in (BOOTSTRAP.format(domain=domain), registry_url(domain)):
        if not url:
            continue
        found = _fetch_expiry(url, get)
        if found:
            return found
    return None


def days_left(expiry: str, today: date) -> int:
    return (date.fromisoformat(expiry) - today).days


def line_for(domain: str, expiry: str | None, today: date, threshold_days: int) -> str | None:
    """The one line this domain deserves today, or None for silence."""
    if not expiry:
        return f"Domain expiry check UNKNOWN for {domain}: RDAP unreachable (bootstrap and registry)"
    remaining = days_left(expiry, today)
    if remaining <= threshold_days:
        return f"{domain} expires {expiry} ({remaining} days)"
    return None


def main(
    argv: list[str] | None = None,
    *,
    get: Callable = requests.get,
    today: date | None = None,
    domains: Iterable[str] | None = None,
    threshold_days: int | None = None,
    out: Callable[[str], None] = print,
) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "-h" in argv or "--help" in argv:
        out(__doc__ or "")
        return 0
    names = list(domains) if domains is not None else os.getenv("DOMAINS", "clvg.uk benchify.dev").split()
    threshold = threshold_days if threshold_days is not None else int(os.getenv("THRESHOLD_DAYS", "7"))
    day = today or datetime.now(UTC).date()
    for domain in names:
        line = line_for(domain, expiry_of(domain, get=get), day, threshold)
        if line:
            out(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
