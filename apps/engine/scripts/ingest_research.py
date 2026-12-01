#!/usr/bin/env python3
"""Store one last30days research run in the archive DB.

Usage:
    ./.venv/bin/python3 scripts/ingest_research.py --payload /path/run.json

The payload contract (written by the research cron job after the skill finishes):

    {
      "run_id": "2026-11-30T16:30Z",
      "slot": "16:30",
      "topic": "...",
      "status": "ok" | "empty" | "failed",
      "brief_markdown": "...",
      "source_status": {"reddit": "ok", "x": "auth-failed"},
      "plan": {...},
      "claims": [{"text": "...", "summary": "...", "tickers": ["SPY"], "relevance": 82,
                  "support_urls": ["https://..."], "source": "r/options"}],
      "items": [{"source": "r/options", "url": "https://...", "author": "u/x",
                 "title": "...", "body": "...", "published_at": "..."}]
    }
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from analysis.research_ingest import ingest_research_payload


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--payload", required=True, help="Path to the run payload JSON")
    parser.add_argument("--dry-run", action="store_true", help="Print counts without writing")
    args = parser.parse_args()

    payload = json.loads(Path(args.payload).read_text())
    if args.dry_run:
        print(
            f"dry-run: {len(payload.get('claims') or [])} claims, "
            f"{len(payload.get('items') or [])} items, brief={'yes' if payload.get('brief_markdown') else 'no'}"
        )
        return 0

    result = ingest_research_payload(payload)
    print(
        f"run {payload.get('run_id')}: status {result['status']}, claims stored {result['claims_stored']}, "
        f"duplicates suppressed {result['duplicates']}, raw receipts {result['raw_stored']}"
    )
    return 0 if result["status"] in ("ok", "empty") else 1


if __name__ == "__main__":
    sys.exit(main())
