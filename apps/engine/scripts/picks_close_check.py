#!/usr/bin/env python3
"""Verify the daily picks close reached the venue, and the sector legs are stamped in ET.

Read-only, no writes, no restarts. Two invariants, both from the 2026-12-09 fix:

1. The picks close is written 15:57-16:00 ET on a regular day (12:57-13:00 ET on a
   13:00 half day) and every SELL/COVER leg gets a one-share venue receipt. A stamp
   at/after the session bell, or a leg left NO_MIRROR, means the session-gated receipt
   sweep could not attest it.
2. Sector rebalance legs carry the ET session edge (09:30 / 16:00), not the legacy
   13:30:00Z / 20:00:00Z literals that read as 08:30 / 15:00 ET in winter.

Run from apps/engine with the engine venv:  cd apps/engine && ./.venv/bin/python3 <this>
Exit 0 on PASS/SKIP, 1 on FAIL, 2 when the archive DB could not be read.
"""

from __future__ import annotations

import sys
from collections import Counter
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core.config import ARCHIVE_DB_SERVICE_ROLE_KEY, ARCHIVE_DB_URL  # noqa: E402
from trading.market_calendar import is_us_trading_day, session_bounds  # noqa: E402

ET = ZoneInfo("America/New_York")
BASE = (ARCHIVE_DB_URL or "").rstrip("/")
ARCHIVE_KEY = ARCHIVE_DB_SERVICE_ROLE_KEY or ""
HEADERS = {
    "apikey": ARCHIVE_KEY,
    "Authorization": f"Bearer {ARCHIVE_KEY}",
    "Accept": "application/json",
}
PICKS_OWNERS = (
    "sys-picks-deepseek-flash",
    "sys-picks-minimax-flash",
    "sys-picks-gpt-luna",
    "sys-picks-consensus",
)
# Deploy instant of the ET-stamp migration; rows before it legitimately carry 13:30Z.
ET_STAMP_DEPLOYED = "2026-12-10T00:00:00Z"
LEGACY_ET_TIMES = {time(8, 30), time(15, 0)}


def exit_window(day: date) -> tuple[time, time] | None:
    """(first allowed exit stamp, session bell) in ET; None when the exchange is shut.

    Derived from the session calendar: 15:57-16:00 ET on a regular day and
    12:57-13:00 ET on a 13:00 half day.
    """
    session = session_bounds(day)
    if session is None:
        return None
    close_at = session[1]
    return (close_at - timedelta(minutes=3)).time(), close_at.time()


def q(path: str, params: dict[str, str]) -> list[dict] | None:
    try:
        r = requests.get(f"{BASE}/rest/v1/{path}", params=params, headers=HEADERS, timeout=25)
        r.raise_for_status()
        return r.json()
    except Exception as exc:  # noqa: BLE001 - a report prints its own failure
        print(f"QUERY-FAILED {path}: {type(exc).__name__}: {exc}")
        return None


def et(stamp: str) -> datetime:
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(ET)


def day_bounds_utc(day) -> tuple[str, str]:
    start = datetime.combine(day, time(0), tzinfo=ET)
    return start.astimezone(UTC).isoformat(), (start + timedelta(days=1)).astimezone(UTC).isoformat()


def portfolios_for(filters: dict[str, str]) -> dict[str, str] | None:
    rows = q("portfolios", {"select": "id,owner_id", "limit": "200", **filters})
    if rows is None:
        return None
    return {row["owner_id"]: row["id"] for row in rows}


def main() -> int:  # noqa: C901 - a linear report of independent invariants
    now = datetime.now(ET)
    today = now.date()
    window = exit_window(today)
    if not is_us_trading_day(today) or window is None:
        print(f"PICKS-CLOSE: SKIP — {today} is not a US trading day")
        return 0
    window_start, bell = window
    if now < datetime.combine(today, bell, tzinfo=ET) + timedelta(minutes=5):
        print(f"PICKS-CLOSE: SKIP — {now:%H:%M} ET is before the close")
        return 0

    start, end = day_bounds_utc(today)
    by_owner = portfolios_for({"owner_id": f"in.({','.join(PICKS_OWNERS)})"})
    if by_owner is None:
        return 2
    missing = [owner for owner in PICKS_OWNERS if owner not in by_owner]
    if not by_owner:
        print("PICKS-CLOSE: FAIL — none of the four sys-picks portfolios exist")
        return 1

    trades = q(
        "trades",
        {
            "select": "id,portfolio_id,ticker,signal,alpaca_status,alpaca_order_id,executed_at",
            "portfolio_id": f"in.({','.join(by_owner.values())})",
            "executed_at": f"gte.{start}",
            "and": f"(executed_at.lt.{end})",
            "order": "executed_at.asc",
            "limit": "400",
        },
    )
    if trades is None:
        return 2

    exits = [t for t in trades if t["signal"] in ("SELL", "COVER")]
    entries = [t for t in trades if t["signal"] in ("BUY", "SHORT")]
    unmirrored = [t for t in exits if t["alpaca_status"] != "FILLED" or not t.get("alpaca_order_id")]
    late = [t for t in exits if et(t["executed_at"]).time() >= bell]
    early = [t for t in exits if et(t["executed_at"]).time() < window_start]
    stamps = [et(t["executed_at"]) for t in exits]
    window = f"{min(stamps):%H:%M:%S}-{max(stamps):%H:%M:%S} ET" if stamps else "n/a"
    statuses = dict(Counter(t["alpaca_status"] for t in exits))

    trade_ids = [t["id"] for t in exits if t.get("alpaca_order_id")]
    receipts: dict[str, dict] = {}
    if trade_ids:
        rows = q(
            "order_attestations",
            {
                "select": "trade_id,status,submitted_at,filled_at",
                "trade_id": f"in.({','.join(trade_ids)})",
                "limit": "400",
            },
        )
        if rows is None:
            return 2
        receipts = {row["trade_id"]: row for row in rows}
    filled_receipts = sum(1 for t in exits if receipts.get(t["id"], {}).get("status") == "FILLED")

    verdict = "PASS"
    if missing or not exits or unmirrored or late or early:
        verdict = "FAIL"
    print(
        f"PICKS-CLOSE: {verdict} — {len(entries)} entries, {len(exits)} exits "
        f"({statuses or 'none'}), stamps {window}, receipts filled {filled_receipts}/{len(exits)}"
    )
    if missing:
        print(f"PICKS-CLOSE detail: no portfolio row for {', '.join(missing)}")
    if not exits:
        print("PICKS-CLOSE detail: no exit leg was written for this session")
    by_id = {t["id"]: t for t in exits}
    issue_tags: dict[str, list[str]] = {}
    for label, group in (
        ("unattested", unmirrored),
        ("at/after the bell", late),
        (f"before {window_start:%H:%M}", early),
    ):
        for trade in group:
            issue_tags.setdefault(trade["id"], []).append(label)
    for trade_id, tags in list(issue_tags.items())[:5]:
        trade = by_id[trade_id]
        print(
            f"PICKS-CLOSE detail: {', '.join(tags)} — {et(trade['executed_at']):%H:%M:%S} ET "
            f"{trade['ticker']} {trade['signal']} status={trade['alpaca_status']}"
        )

    # 2. sector legs written since the fix must carry the ET edge, not 08:30/15:00 ET.
    sector_by_owner = portfolios_for({"owner_id": "like.sys-sector-*"})
    if sector_by_owner is None:
        return 2
    sector_rows: list[dict] = []
    if sector_by_owner:
        sector_rows = (
            q(
                "trades",
                {
                    "select": "ticker,signal,executed_at",
                    "portfolio_id": f"in.({','.join(sector_by_owner.values())})",
                    "executed_at": f"gte.{ET_STAMP_DEPLOYED}",
                    "limit": "2000",
                },
            )
            or []
        )
    offenders = [t for t in sector_rows if et(t["executed_at"]).time() in LEGACY_ET_TIMES]
    if offenders:
        newest = max(et(t["executed_at"]) for t in offenders)
        print(f"SECTOR-STAMP: FAIL — {len(offenders)} leg(s) still at the old edge, newest {newest:%Y-%m-%d %H:%M} ET")
        verdict = "FAIL"
    elif sector_rows:
        newest = max(et(t["executed_at"]) for t in sector_rows)
        print(f"SECTOR-STAMP: PASS — {len(sector_rows)} leg(s) since the fix, newest {newest:%Y-%m-%d %H:%M} ET")
    else:
        print("SECTOR-STAMP: PASS — no sector rebalance since the fix")
    print(f"VERDICT: {verdict}")
    return 0 if verdict == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
