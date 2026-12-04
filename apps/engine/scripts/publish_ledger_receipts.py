"""Publish offline ledger reconciliation and IC receipts for the /audits page.

Reads recorded ledgers (never mutates them), runs the verified reconciliation helpers, and
upserts one row per (dataset_source, subject_key) into ledger_reconciliation_receipts.
Piggybacked on .github/workflows/audit.yml.

    ./apps/engine/.venv/bin/python3 apps/engine/scripts/publish_ledger_receipts.py
"""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.config import logger  # noqa: E402
from core.db import get_supabase_client  # noqa: E402
from scripts.reconcile_ledger_oracle import (  # noqa: E402
    reconcile_live_recipe_paper,
    reconcile_recipe_backtest,
)

TABLE = "ledger_reconciliation_receipts"
MAX_LIVE_RECIPES = 200
MAX_BACKTEST_JOBS = 50
MAX_PREDICTION_ROWS = 5000
PREDICTION_LOOKBACK_DAYS = 90

_HEADER_KEYS = {
    "dataset_source",
    "oracle_engine",
    "date_window",
    "sample_size",
    "slippage_bps",
    "return_basis",
    "hold_handling",
    "passed",
}


def _row_from_report(
    report: dict[str, Any], *, subject_key: str, subject_label: str, audited_at: str
) -> dict[str, Any]:
    """Split a reconciliation report into labeled header columns and a metrics blob."""
    row: dict[str, Any] = {
        "dataset_source": report["dataset_source"],
        "subject_key": subject_key,
        "subject_label": subject_label,
        "oracle_engine": report.get("oracle_engine", "unknown"),
        "date_window": report.get("date_window", "NA"),
        "sample_size": int(report.get("sample_size", 0)),
        "slippage_bps": report.get("slippage_bps"),
        "return_basis": report.get("return_basis", "NA"),
        "hold_handling": report.get("hold_handling", "NA"),
        "passed": report.get("passed"),
        "metrics": {
            k: v
            for k, v in report.items()
            if k not in _HEADER_KEYS and k not in {"model_name", "ticker", "recipe_id", "recipe_name"}
        },
        "audited_at": audited_at,
    }
    return row


def build_receipt_rows(
    *,
    live_recipes: list[dict[str, Any]],
    backtest_jobs: list[dict[str, Any]],
    prediction_rows: list[dict[str, Any]],
    audited_at: str,
) -> list[dict[str, Any]]:
    """Pure transformation from recorded ledgers to receipt rows (strict-JSON safe)."""
    from scripts.daily_predictions_ic import group_daily_prediction_rows

    rows: list[dict[str, Any]] = []
    for recipe in live_recipes:
        report = reconcile_live_recipe_paper(recipe_row=recipe)
        rows.append(
            _row_from_report(
                report,
                subject_key=str(recipe.get("id") or "unknown"),
                subject_label=str(recipe.get("name") or "unknown"),
                audited_at=audited_at,
            )
        )
    for job in backtest_jobs:
        report = reconcile_recipe_backtest(snapshot=job.get("result_json"))
        rows.append(
            _row_from_report(
                report,
                subject_key=str(job.get("id") or "unknown"),
                subject_label=f"backtest of recipe {job.get('recipe_id') or 'unknown'}",
                audited_at=audited_at,
            )
        )
    for report in group_daily_prediction_rows(prediction_rows, model_filter=None, ticker_filter=None):
        if report.get("sample_size", 0) == 0:
            continue
        rows.append(
            _row_from_report(
                report,
                subject_key=f"{report['model_name']}|{report['ticker']}",
                subject_label=f"{report['model_name']} on {report['ticker']}",
                audited_at=audited_at,
            )
        )
    json.dumps(rows, allow_nan=False)
    return rows


def publish_receipts(sb: Any, rows: list[dict[str, Any]]) -> int:
    """Upsert receipt rows on the composite key; the only write this script performs."""
    if not rows:
        return 0
    sb.table(TABLE).upsert(rows, on_conflict="dataset_source,subject_key").execute()
    return len(rows)


def run_publisher(sb: Any, *, audited_at: str | None = None) -> int:
    """Fetch bounded read-only sources, build receipts, and publish them."""
    now = datetime.now(UTC)
    stamp = audited_at or now.isoformat()
    since = (now - timedelta(days=PREDICTION_LOOKBACK_DAYS)).date().isoformat()

    live = (
        sb.table("strategy_recipes")
        .select("id, name, paper_cash, paper_positions, paper_trades, paper_equity_curve")
        .eq("is_live", True)
        .eq("is_public", True)
        .limit(MAX_LIVE_RECIPES)
        .execute()
        .data
        or []
    )
    jobs = (
        sb.table("recipe_execution_queue")
        .select("id, recipe_id, result_json")
        .eq("mode", "backtest")
        .eq("status", "completed")
        .order("completed_at", desc=True)
        .limit(MAX_BACKTEST_JOBS)
        .execute()
        .data
        or []
    )
    predictions = (
        sb.table("daily_predictions")
        .select(
            "target_date, ticker, model_name, predicted_direction, confidence, expected_return_pct, open_price, close_price"
        )
        .not_.is_("close_price", "null")
        .gte("target_date", since)
        .order("target_date", desc=True)
        .limit(MAX_PREDICTION_ROWS)
        .execute()
        .data
        or []
    )
    rows = build_receipt_rows(live_recipes=live, backtest_jobs=jobs, prediction_rows=predictions, audited_at=stamp)
    return publish_receipts(sb, rows)


def main() -> int:
    try:
        written = run_publisher(get_supabase_client())
    except Exception:
        logger.exception("Ledger receipt publisher failed")
        return 1
    logger.info("Published %d ledger reconciliation receipts", written)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
