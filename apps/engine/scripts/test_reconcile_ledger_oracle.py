"""Hermetic unit tests for daily predictions IC audit CLI."""

from __future__ import annotations

import json

from scripts.reconcile_common import format_receipt_markdown
from scripts.reconcile_ledger_oracle import main


def test_cli_daily_predictions_and_malformed_empty_json(tmp_path, capsys):
    payload = {
        "daily_predictions": [
            {
                "target_date": "2026-11-02",
                "ticker": "SPY",
                "model_name": "deepseek-flash",
                "predicted_direction": "UP",
                "confidence": 75.0,
                "open_price": 500.0,
                "close_price": 503.0,
            }
        ],
    }
    in_file = tmp_path / "audit.json"
    in_file.write_text(json.dumps(payload), encoding="utf-8")

    assert main(["--json-input", str(in_file), "--format", "json", "--fail-on-drift"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert [r["dataset_source"] for r in out] == ["daily_predictions"]
    assert "deepseek-flash" in format_receipt_markdown(out)

    in_file.write_text("[]", encoding="utf-8")
    assert main(["--json-input", str(in_file), "--format", "json"]) == 1
    assert json.loads(capsys.readouterr().out)[0]["passed"] is False

    in_file.write_text("{}", encoding="utf-8")
    assert main(["--json-input", str(in_file), "--fail-on-drift"]) == 1
    assert "`NA`" in capsys.readouterr().out
