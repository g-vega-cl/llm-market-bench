"""Hermetic tests for the ledger receipt publisher."""

from __future__ import annotations

import json
from unittest.mock import MagicMock

from recipes.portfolio_engine import PortfolioState, apply_portfolio_step
from scripts.publish_ledger_receipts import (
    build_receipt_rows,
    publish_receipts,
    run_publisher,
)

AUDITED_AT = "2026-12-04T21:00:00+00:00"


def _live_recipe() -> dict:
    state = PortfolioState(cash=10000.0, peak_equity=10000.0)
    apply_portfolio_step(state, slot_label="s1", signals=[{"action": "BUY", "ticker": "NVDA"}], prices={"NVDA": 100.0})
    apply_portfolio_step(state, slot_label="s2", signals=[{"action": "EXIT", "ticker": "NVDA"}], prices={"NVDA": 110.0})
    return {
        "id": "recipe-1",
        "name": "Quality Value Screener",
        "paper_cash": round(state.cash, 2),
        "paper_positions": [],
        "paper_trades": state.trades,
        "paper_equity_curve": state.equity_curve,
    }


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


def test_build_rows_covers_all_three_datasets_with_labels_and_strict_json():
    rows = build_receipt_rows(
        live_recipes=[_live_recipe()],
        backtest_jobs=[],
        prediction_rows=_predictions(),
        audited_at=AUDITED_AT,
    )

    by_source = {r["dataset_source"]: r for r in rows}
    live = by_source["live_recipe_paper"]
    assert live["subject_key"] == "recipe-1" and live["subject_label"] == "Quality Value Screener"
    assert live["passed"] is True and live["oracle_engine"] == "independent-python-ledger-oracle"
    assert live["slippage_bps"] == 5.0 and live["audited_at"] == AUDITED_AT
    assert "final_equity_drift_bps" in live["metrics"]

    ic = by_source["daily_predictions"]
    assert ic["subject_key"] == "deepseek-flash|SPY" and ic["passed"] is None
    assert ic["sample_size"] == 3
    assert "signal_ic_pearson" in ic["metrics"]

    json.dumps(rows, allow_nan=False)


def test_backtest_jobs_use_snapshot_accounting_and_bad_snapshots_fail_closed():
    good = {
        "id": "job-1",
        "recipe_id": "recipe-1",
        "result_json": {
            "starting_capital": 10000.0,
            "total_equity": 10000.0,
            "cash": 10000.0,
            "total_trades": 0,
            "trades": [],
            "open_positions": [],
            "day_steps": [],
        },
    }
    bad = {"id": "job-2", "recipe_id": "recipe-2", "result_json": {"starting_capital": 10000.0}}
    rows = build_receipt_rows(live_recipes=[], backtest_jobs=[good, bad], prediction_rows=[], audited_at=AUDITED_AT)

    by_key = {r["subject_key"]: r for r in rows}
    assert by_key["job-1"]["passed"] is True and by_key["job-1"]["dataset_source"] == "recipe_backtest"
    assert by_key["job-2"]["passed"] is False


def test_empty_prediction_slice_publishes_no_row_and_missing_names_group_as_unknown():
    rows = build_receipt_rows(live_recipes=[], backtest_jobs=[], prediction_rows=[], audited_at=AUDITED_AT)
    assert rows == []

    unnamed = [{**p, "model_name": None} for p in _predictions()]
    rows = build_receipt_rows(live_recipes=[], backtest_jobs=[], prediction_rows=unnamed, audited_at=AUDITED_AT)
    assert rows[0]["subject_key"] == "UNKNOWN|SPY"


def test_publish_receipts_upserts_on_composite_key_and_skips_empty():
    sb = MagicMock()
    assert publish_receipts(sb, []) == 0
    sb.table.assert_not_called()

    rows = [{"dataset_source": "live_recipe_paper", "subject_key": "recipe-1"}]
    assert publish_receipts(sb, rows) == 1
    sb.table.assert_called_once_with("ledger_reconciliation_receipts")
    sb.table.return_value.upsert.assert_called_once_with(rows, on_conflict="dataset_source,subject_key")


def test_run_publisher_reads_bounded_sources_and_only_writes_receipts():
    sb = MagicMock()
    sb.table.return_value.select.return_value.eq.return_value.eq.return_value.limit.return_value.execute.return_value = MagicMock(
        data=[_live_recipe()]
    )
    sb.table.return_value.select.return_value.eq.return_value.eq.return_value.order.return_value.limit.return_value.execute.return_value = MagicMock(
        data=[]
    )
    sb.table.return_value.select.return_value.not_.is_.return_value.gte.return_value.order.return_value.limit.return_value.execute.return_value = MagicMock(
        data=_predictions()
    )

    written = run_publisher(sb, audited_at=AUDITED_AT)

    assert written >= 1
    touched = {c.args[0] for c in sb.table.call_args_list}
    assert touched <= {
        "strategy_recipes",
        "recipe_execution_queue",
        "daily_predictions",
        "ledger_reconciliation_receipts",
    }
    for call in sb.table.return_value.method_calls:
        assert call[0] not in {"insert", "update", "delete"}
