"""Offline IC / Rank-IC statistical audit CLI for recorded daily predictions."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ENGINE_ROOT = Path(__file__).resolve().parents[1]
if str(ENGINE_ROOT) not in sys.path:
    sys.path.insert(0, str(ENGINE_ROOT))

from scripts.daily_predictions_ic import group_daily_prediction_rows  # noqa: E402
from scripts.reconcile_common import base_receipt, format_receipt_markdown  # noqa: E402


def _collect_cli_reports(payload: dict[str, Any], *, model: str | None, ticker: str | None) -> list[dict[str, Any]]:
    reports: list[dict[str, Any]] = []
    if "daily_predictions" in payload:
        dp = payload["daily_predictions"]
        reports.extend(
            group_daily_prediction_rows(dp, model_filter=model, ticker_filter=ticker)
            if isinstance(dp, list)
            else [
                {
                    **base_receipt(
                        "daily_predictions", "scipy-stats + quant_analytics", [], 0, 0.0, "invalid", "invalid"
                    ),
                    "passed": False,
                }
            ]
        )
    return reports


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for running read-only IC audit on recorded JSON snapshots."""
    parser = argparse.ArgumentParser(description="Offline IC / Rank-IC audit for daily predictions")
    parser.add_argument("--json-input", type=Path, required=True, help="Path to read-only JSON payload")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")
    parser.add_argument("--model", default=None, help="Filter daily_predictions by model_name")
    parser.add_argument("--ticker", default=None, help="Filter daily_predictions by ticker")
    parser.add_argument("--fail-on-drift", action="store_true", help="Exit 1 if any audit fails")
    args = parser.parse_args(argv)

    payload = json.loads(args.json_input.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        err = [
            {
                **base_receipt("unknown", "independent-python-ledger-oracle", [], 0, None, "invalid", "non_dict_root"),
                "passed": False,
            }
        ]
        print(json.dumps(err, indent=2, allow_nan=False) if args.format == "json" else format_receipt_markdown(err))
        return 1
    reports = _collect_cli_reports(payload, model=args.model, ticker=args.ticker) or [
        {
            **base_receipt("unknown", "independent-python-ledger-oracle", [], 0, None, "invalid", "empty_payload"),
            "passed": False,
        }
    ]
    print(json.dumps(reports, indent=2, allow_nan=False) if args.format == "json" else format_receipt_markdown(reports))
    return 1 if args.fail_on_drift and any(rep.get("passed") is False for rep in reports) else 0


if __name__ == "__main__":
    raise SystemExit(main())
