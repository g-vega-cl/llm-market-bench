"""Void picks legs stamped on a session that never traded (dry-run first).

    PYTHONPATH=. python3 scripts/void_phantom_legs.py --session 2026-11-26
    PYTHONPATH=. python3 scripts/void_phantom_legs.py --session 2026-11-26 --apply

The session must not be a US trading day: a real session's leftovers are settled at a
print, never deleted. ``--owner`` narrows the scope; without it every ``sys-picks-*``
book is planned. ``--apply`` deletes the entry rows, clears their long position rows
and writes the ledger-derived cash, then re-reads the DB to report post-conditions.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date

from core.db import get_db_client
from execution.picks_void import apply_void, plan_void, verify_void


def _session_date(value: str) -> str:
    """argparse type: a malformed date is a usage error, not a traceback."""
    try:
        return date.fromisoformat(value.strip()[:10]).isoformat()
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"--session must be YYYY-MM-DD (got {value!r})") from exc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Void picks legs stamped on a non-trading day.")
    parser.add_argument(
        "--session",
        required=True,
        type=_session_date,
        help="Session date stamped on the phantom legs (YYYY-MM-DD)",
    )
    parser.add_argument("--owner", action="append", default=[], help="Limit to one owner id (repeatable)")
    parser.add_argument("--apply", action="store_true", help="Write the repair (default: print the plan)")
    parser.add_argument(
        "--allow-trading-day",
        action="store_true",
        help="Void legs on a real session whose ticker could not be priced (abandons the position)",
    )
    args = parser.parse_args(argv)

    client = get_db_client()
    plan = plan_void(client, args.session, args.owner or None, allow_trading_day=args.allow_trading_day)
    print(json.dumps(plan, indent=2, default=str))
    if plan["status"] != "planned":
        return 1
    if not plan["plans"]:
        print("Nothing to void.")
        return 0

    drifted = [p for p in plan["plans"] if p["drift"] is None or abs(p["drift"]) > 0.01]
    if drifted:
        # A non-zero drift means another cash mover exists in the ledger; voiding would
        # write a balance the rows do not support.
        print(f"Refusing: derived cash disagrees with the stored balance for {[p['owner_id'] for p in drifted]}")
        return 2
    if not args.apply:
        print("Dry run: pass --apply to void.")
        return 0

    result = apply_void(client, plan)
    print(json.dumps(result, indent=2, default=str))
    post = verify_void(client, args.session, args.owner or None)
    print(json.dumps(post, indent=2, default=str))
    return 0 if post["status"] == "clean" else 3


if __name__ == "__main__":
    sys.exit(main())
