"""Acceptance check for the daily session lanes on a given date.

Every portfolio that entered must have an exit stamped on its family's minute and be
flat afterwards. Covers both lanes: SPY (`sys-daily-spy-*`, exit at close-3 or close-10
for the `-close-` family) and TLT (`sys-daily-tlt-close-*`, exit at close-10). The
session close comes from the exchange calendar, so a half day expects 12:57/12:50 on a
13:00 close instead of the regular 15:57/15:50.

Run after the bell — before the exit window it is expected to fail.

    ./apps/engine/.venv/bin/python3 specs/daily-spy-session/verify_close.py
    ./apps/engine/.venv/bin/python3 specs/daily-spy-session/verify_close.py --date 2026-12-04
"""

import argparse
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

ENGINE = Path(__file__).resolve().parents[2] / "apps" / "engine"
sys.path.insert(0, str(ENGINE))

from core.config import ARCHIVE_DB_SERVICE_ROLE_KEY, ARCHIVE_DB_URL  # noqa: E402
from trading.market_calendar import session_bounds  # noqa: E402

ET = ZoneInfo("America/New_York")
SPY_CLOSE_FAMILY = "sys-daily-spy-close-"
TLT_CLOSE_FAMILY = "sys-daily-tlt-close-"
LANES = (
    {"ticker": "SPY", "pattern": "sys-daily-spy%", "eq": "eq.SPY"},
    {"ticker": "TLT", "pattern": "sys-daily-tlt-close%", "eq": "eq.TLT"},
)
URL = (ARCHIVE_DB_URL or "").rstrip("/")
KEY = ARCHIVE_DB_SERVICE_ROLE_KEY or ""
H = {"apikey": KEY, "Authorization": f"Bearer {KEY}"}


def get(table, **params):
    r = requests.get(f"{URL}/rest/v1/{table}", headers=H, params=params, timeout=30)
    r.raise_for_status()
    return r.json()


def session_close(day: date) -> time:
    """ET close for `day`: 13:00 on a scheduled half day, 16:00 otherwise."""
    session = session_bounds(day)
    return session[1].time() if session is not None else time(16, 0)


def expected_exit(owner: str, day: date) -> time:
    """`-close-` families and TLT leave at close-10; the SPY intraday lane at close-3."""
    lead = (
        10
        if owner.startswith(SPY_CLOSE_FAMILY) or owner.startswith(TLT_CLOSE_FAMILY)
        else 3
    )
    close_at = datetime.combine(day, session_close(day))
    return (close_at - timedelta(minutes=lead)).time()


def main(argv: list[str] | None = None) -> int:
    if not URL or not KEY:
        sys.exit(
            "ARCHIVE_DB_URL / ARCHIVE_DB_SERVICE_ROLE_KEY missing; set them in apps/engine/.env"
        )

    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default=datetime.now(ET).date().isoformat())
    args = parser.parse_args(argv)
    DAY = args.date
    day = date.fromisoformat(DAY)
    close_time = session_close(day)

    rows, failures = [], 0
    for lane in LANES:
        ports = get(
            "portfolios",
            owner_id=f"like.{lane['pattern']}",
            select="id,owner_id,cash_balance,total_equity",
        )
        for port in sorted(ports, key=lambda p: p["owner_id"]):
            owner = port["owner_id"]
            trades = get(
                "trades",
                portfolio_id=f"eq.{port['id']}",
                executed_at=f"gte.{DAY}T00:00:00Z",
                select="id,signal,quantity,price,executed_at,realized_pnl,alpaca_status",
            )
            trades = [t for t in trades if str(t["executed_at"])[:10] == DAY]
            entries = [t for t in trades if t["signal"] in ("BUY", "SHORT")]
            if not entries:
                continue

            entry = entries[0]
            exit_signal = "SELL" if entry["signal"] == "BUY" else "COVER"
            exits = [t for t in trades if t["signal"] == exit_signal]
            position = get(
                "portfolio_positions",
                portfolio_id=f"eq.{port['id']}",
                ticker=lane["eq"],
                select="quantity",
            )

            entry_at = datetime.fromisoformat(entry["executed_at"]).astimezone(ET)
            # Both lanes went live on 2026-12-04 (SPY at ~11:51 ET, TLT the same night), after
            # that morning's entries were written by the retired MOO paths (09:30 stamp, no
            # cash debit, OPG receipt). Those are historical: only the exit is asserted for
            # them. Every later session must enter at 09:31 and settle.
            legacy_entry = DAY == "2026-12-04" and entry_at.strftime("%H:%M") == "09:30"
            problems: list[str] = []
            notes: list[str] = []
            if not exits:
                problems.append("no exit")
            else:
                exit_at = datetime.fromisoformat(exits[0]["executed_at"]).astimezone(ET)
                wanted = expected_exit(owner, day)
                exit_minute = exit_at.replace(second=0, microsecond=0).time()
                # The lane stamps the instant it acted, so a late tick shows as a late fill
                # rather than pretending it ran on the minute. Anything at or after its slot is
                # acceptable; nothing before it, and nothing after the bell.
                if exit_minute < wanted:
                    problems.append(
                        f"exit at {exit_at:%H:%M}, before its {wanted:%H:%M} slot"
                    )
                elif exit_minute > close_time:
                    problems.append(f"exit at {exit_at:%H:%M}, after the close")
                elif exit_minute != wanted:
                    # Stamped with the instant it ran, so a late tick is expected to look late.
                    notes.append(f"late exit at {exit_at:%H:%M} (slot {wanted:%H:%M})")
                if not legacy_entry and not (
                    "09:31" <= entry_at.strftime("%H:%M") < "09:36"
                ):
                    problems.append(
                        f"entry at {entry_at:%H:%M}, outside the 09:31-09:36 window"
                    )
                if entry.get("realized_pnl") is None:
                    problems.append("entry row not stamped with realized pnl")
            if position:
                problems.append(f"position still open ({position[0]['quantity']})")
            if not legacy_entry and entry.get("alpaca_status") == "EXPIRED":
                problems.append("broker receipt EXPIRED")

            failures += bool(problems)
            rows.append(
                {
                    "lane": lane["ticker"],
                    "owner": owner,
                    "entry": (
                        f"{entry['signal']} {entry['quantity']} @ {entry['price']} {entry_at:%H:%M}"
                        + (" (legacy)" if legacy_entry else "")
                    ),
                    "exit": (
                        f"{exits[0]['signal']} {exits[0]['quantity']} @ {exits[0]['price']}"
                        f" {datetime.fromisoformat(exits[0]['executed_at']).astimezone(ET):%H:%M} "
                        f"pnl {exits[0]['realized_pnl']:+.2f}"
                        if exits and exits[0].get("realized_pnl") is not None
                        else "—"
                    ),
                    "cash": round(float(port["cash_balance"]), 2),
                    "equity": round(float(port["total_equity"]), 2),
                    "problems": problems,
                    "notes": notes,
                }
            )

    if not rows:
        print(f"{DAY}: no daily session entries — nothing to verify")
        return 0

    print(f"daily session lanes, {DAY}\n")
    for row in rows:
        flag = "FAIL" if row["problems"] else "ok  "
        print(
            f"{flag} {row['lane']:<4} {row['owner']:<45} {row['entry']:<26} -> {row['exit']:<38} "
            f"cash {row['cash']:>9.2f}"
        )
        for problem in row["problems"]:
            print(f"       - {problem}")
        for note in row["notes"]:
            print(f"       · {note}")

    print(f"\n{len(rows) - failures}/{len(rows)} portfolios closed cleanly")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
