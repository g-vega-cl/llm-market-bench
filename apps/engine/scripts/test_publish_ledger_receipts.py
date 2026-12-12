"""Hermetic tests for the ledger receipt publisher."""

from __future__ import annotations

import json
from unittest.mock import MagicMock

from scripts.publish_ledger_receipts import (
    build_receipt_rows,
    publish_receipts,
    run_publisher,
)

AUDITED_AT = "2026-12-04T21:00:00+00:00"


def _predictions() -> list[dict]:
    base = {"ticker": "SPY", "model_name": "deepseek-flash", "expected_return_pct": 0.5}
    return [
        {
            **base,
            "target_date": "2026-11-02",
            "predicted_direction": "UP",
            "confidence": 80.0,
            "open_price": 500.0,
            "close_price": 505.0,
        },
        {
            **base,
            "target_date": "2026-11-03",
            "predicted_direction": "UP",
            "confidence": 65.0,
            "open_price": 505.0,
            "close_price": 507.0,
        },
        {
            **base,
            "target_date": "2026-11-04",
            "predicted_direction": "DOWN",
            "confidence": 75.0,
            "open_price": 507.0,
            "close_price": 501.0,
        },
    ]


def test_build_rows_covers_daily_predictions_with_labels_and_strict_json():
    rows = build_receipt_rows(
        prediction_rows=_predictions(),
        audited_at=AUDITED_AT,
    )

    assert len(rows) == 1
    ic = rows[0]
    assert ic["dataset_source"] == "daily_predictions"
    assert ic["subject_key"] == "deepseek-flash|SPY"
    assert ic["passed"] is None
    assert ic["sample_size"] == 3
    assert "signal_ic_pearson" in ic["metrics"]
    assert ic["audited_at"] == AUDITED_AT
    json.dumps(rows, allow_nan=False)


def test_empty_prediction_slice_publishes_no_row_and_missing_names_group_as_unknown():
    rows = build_receipt_rows(prediction_rows=[], audited_at=AUDITED_AT)
    assert rows == []

    unnamed = [{**p, "model_name": None} for p in _predictions()]
    rows = build_receipt_rows(prediction_rows=unnamed, audited_at=AUDITED_AT)
    assert rows[0]["subject_key"] == "UNKNOWN|SPY"


def test_publish_receipts_upserts_on_composite_key_and_skips_empty():
    sb = MagicMock()
    assert publish_receipts(sb, []) == 0
    sb.table.assert_not_called()

    rows = [{"dataset_source": "daily_predictions", "subject_key": "deepseek-flash|SPY"}]
    assert publish_receipts(sb, rows) == 1
    sb.table.assert_called_once_with("ledger_reconciliation_receipts")
    sb.table.return_value.upsert.assert_called_once_with(rows, on_conflict="dataset_source,subject_key")


def test_run_publisher_reads_bounded_sources_and_only_writes_receipts():
    sb = MagicMock()
    sb.table.return_value.select.return_value.not_.is_.return_value.gte.return_value.order.return_value.limit.return_value.execute.return_value = MagicMock(
        data=_predictions()
    )

    written = run_publisher(sb, audited_at=AUDITED_AT)

    assert written >= 1
    touched = {c.args[0] for c in sb.table.call_args_list}
    assert touched <= {"daily_predictions", "ledger_reconciliation_receipts"}
    for call in sb.table.return_value.method_calls:
        assert call[0] not in {"insert", "update", "delete"}
