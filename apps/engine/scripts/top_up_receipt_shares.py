"""Buy the primary's missing receipt shares for open non-shortable long legs.

The close flatten keeps one share per open long leg in a ticker the venue will not
short (``execution.flatten.keep_targets``), so a later long-exit receipt routed to
the primary finds a share to sell. This runs the same target check on demand, e.g.
for legs that predate that rule or after a missed close. Buys only, never sells.

Usage (from apps/engine):
    .venv/bin/python3 scripts/top_up_receipt_shares.py           # dry run
    .venv/bin/python3 scripts/top_up_receipt_shares.py --apply   # submit the buys
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import argparse
import asyncio
import json

from execution.flatten import top_up_receipt_shares


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--apply", action="store_true", help="submit the buys (default: dry run)")
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    plan = asyncio.run(top_up_receipt_shares(apply=args.apply))
    print(json.dumps(plan, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
