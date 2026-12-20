#!/usr/bin/env python3
"""Assert that a restored database does not fall below the shape of production.

Row counts alone are not enough: restoring into a bare cluster drops every RLS
policy and grant while all the rows arrive, so a row-count check passes on a
restore that is silently unprotected. This compares object counts against a
baseline floor as well, and checks that the data is recent enough to prove the
dump was not taken from a stale or frozen source.

    verify_restore.py --expected expected_objects.json --actual actual.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

# Counts a restore must not fall below. The baseline is a floor, not an equality:
# a dump taken after a migration that added objects may legitimately exceed it,
# and exact matching turned that into a failed drill on a correct backup. Losing
# any object class is still a hard failure. Re-measure with the object-count SQL
# in scripts/restore_drill.sh after a migration that drops objects.
OBJECT_KEYS = (
    "tables",
    "views",
    "indexes",
    "policies",
    "triggers",
    "rls_tables",
    "extensions",
    "functions",
)
GRANT_ROLES = ("anon", "authenticated")


def compare_objects(expected: dict[str, int], actual: dict[str, int]) -> list[str]:
    """Return a failure per object class that fell below the recorded baseline."""
    failures: list[str] = []
    for key in OBJECT_KEYS:
        want = expected.get(key)
        got = actual.get(key)
        if want is None:
            failures.append(f"{key}: no expected value recorded")
        elif got is None:
            failures.append(f"{key}: missing from the restored database")
        elif int(got) < int(want):
            failures.append(f"{key}: expected at least {want}, restored {got}")
    return failures


def compare_grants(
    actual_grants: dict[str, int] | None,
    expected_grants: dict[str, int] | None,
) -> list[str]:
    """Verify table grants exist for API roles (backwards-compatible when both omit grants)."""
    if expected_grants:
        if actual_grants is None:
            return ["grants: missing from the restored database"]
        failures: list[str] = []
        for role, want in expected_grants.items():
            got = actual_grants.get(role)
            if got is None:
                failures.append(f"grants.{role}: missing from the restored database")
            elif int(got) < int(want):
                failures.append(
                    f"grants.{role}: expected at least {want}, restored {got}"
                )
        return failures
    if actual_grants is None:
        return []
    failures = []
    for role in GRANT_ROLES:
        got = actual_grants.get(role)
        if got is None:
            failures.append(f"grants.{role}: missing from the restored database")
        elif int(got) < 1:
            failures.append(
                f"grants.{role}: expected at least 1 table grant, restored {got}"
            )
    return failures


def compare_recency(ages_days: dict[str, float], limits: dict[str, float]) -> list[str]:
    """Return a failure per table whose newest row is older than its limit."""
    failures: list[str] = []
    for table, limit in limits.items():
        age = ages_days.get(table)
        if age is None:
            failures.append(f"{table}: no timestamp returned")
        elif float(age) > float(limit):
            failures.append(
                f"{table}: newest row is {float(age):.1f} days old, limit {float(limit):.1f} "
                "(dump is stale or came from a frozen source)"
            )
    return failures


def evaluate(expected: dict[str, Any], actual: dict[str, Any]) -> list[str]:
    failures = compare_objects(expected.get("objects", {}), actual.get("objects", {}))
    failures += compare_grants(actual.get("grants"), expected.get("grants"))
    failures += compare_recency(
        actual.get("age_days", {}), expected.get("recency_days", {})
    )
    return failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expected", required=True, type=Path)
    parser.add_argument("--actual", required=True, type=Path)
    args = parser.parse_args(argv)

    expected = json.loads(args.expected.read_text())
    actual = json.loads(args.actual.read_text())

    failures = evaluate(expected, actual)
    if failures:
        for failure in failures:
            print(f"FAIL {failure}", file=sys.stderr)
        return 1

    print(
        f"ok: {len(OBJECT_KEYS)} object classes meet the baseline and recency is current"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
