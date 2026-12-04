"""Hermetic unit tests for offline ledger oracle reconciliation and CLI."""

from __future__ import annotations

import json

from recipes.backtest_accounting import BacktestAccumulator
from recipes.portfolio_engine import PortfolioState, apply_portfolio_step, enrich_open_positions
from scripts.reconcile_common import format_receipt_markdown
from scripts.reconcile_ledger_oracle import (
    main,
    reconcile_live_recipe_paper,
    reconcile_recipe_backtest,
)


def _run_backtest(
    slots: list[tuple[str, list[dict[str, str]], dict[str, float | None]]],
    *,
    concurrency_config: dict[str, object] | None = None,
    slippage_bps: float = 5.0,
    liquidate_final: bool = True,
) -> tuple[dict[str, object], list[dict[str, object]]]:
    cfg = concurrency_config or {"max_open_trades": 4, "max_equity_pct_per_trade": 25.0}
    acc = BacktestAccumulator(
        window_dates=[s[0] for s in slots], starting_capital=10000.0, slippage_bps=slippage_bps, concurrency_config=cfg
    )
    recorded_steps: list[dict[str, object]] = []
    for idx, (label, signals, raw_prices) in enumerate(slots):
        clean_prices = {k: float(v) for k, v in raw_prices.items() if v is not None}
        acc.settle_slot(
            idx=idx,
            slot_label=label,
            signals=signals,
            slot_prices=clean_prices,
            tool_calls=[],
            output_text="",
            day_status="completed",
            is_final_step=(liquidate_final and idx == len(slots) - 1),
        )
        recorded_steps.append({"slot_label": label, "signals": signals, "slot_prices": raw_prices})
    last_clean = {k: float(v) for k, v in slots[-1][2].items() if v is not None}
    return acc.snapshot(days_completed=len(slots), current_day=slots[-1][0], latest_prices=last_clean), recorded_steps


def test_reconcile_recipe_backtest_end_of_window_non_liquidated_and_snapshot_only():
    slots = [
        ("2026-04-06 09:30 ET", [{"action": "BUY", "ticker": "NVDA"}], {"NVDA": 100.0, "AMD": None}),
        ("2026-04-06 12:30 ET", [], {"NVDA": 104.0}),
    ]
    snap_liq, steps_liq = _run_backtest(slots, liquidate_final=True)
    rep = reconcile_recipe_backtest(snapshot=snap_liq, recorded_steps=steps_liq, tolerance_bps=0.5)
    assert rep["passed"] is True and rep["final_equity_drift_bps"] <= 0.1 and rep["trade_count_delta"] == 0
    assert reconcile_recipe_backtest(snapshot=snap_liq)["passed"] is True

    snap_open, steps_open = _run_backtest(slots, liquidate_final=False)
    rep_open = reconcile_recipe_backtest(snapshot=snap_open, recorded_steps=steps_open, liquidate_final_step=False)
    assert rep_open["passed"] is True and rep_open["hold_handling"] == "held_positions_marked"
    assert reconcile_recipe_backtest(snapshot=snap_open)["passed"] is True

    bad_pnl_snap = {
        **snap_liq,
        "day_steps": [dict(snap_liq["day_steps"][0]), {**snap_liq["day_steps"][1], "day_pnl_net": 999.0}],
    }
    assert reconcile_recipe_backtest(snapshot=bad_pnl_snap)["passed"] is False


def test_reconcile_recipe_backtest_short_concurrency_and_fail_closed_guards():
    cfg = {"max_open_trades": 3, "max_equity_pct_per_trade": 33.3}
    slots = [
        ("2026-04-06 09:30 ET", [{"action": "SELL", "ticker": "TSLA"}], {"TSLA": 200.0}),
        ("2026-04-06 12:30 ET", [{"action": "COVER", "ticker": "TSLA"}], {"TSLA": 185.0}),
    ]
    snap, steps = _run_backtest(slots, concurrency_config=cfg)
    assert reconcile_recipe_backtest(snapshot=snap, recorded_steps=steps, concurrency_config=cfg)["passed"] is True

    snap_zero, steps_zero = _run_backtest(slots, concurrency_config={"max_equity_pct_per_trade": 0})
    assert (
        reconcile_recipe_backtest(
            snapshot=snap_zero, recorded_steps=steps_zero, concurrency_config={"max_equity_pct_per_trade": 0}
        )["passed"]
        is True
    )

    assert reconcile_recipe_backtest(snapshot=snap, recorded_steps=[])["passed"] is False
    assert reconcile_recipe_backtest(snapshot=snap, recorded_steps=steps[:-1])["passed"] is False
    assert reconcile_recipe_backtest(snapshot={**snap, "total_trades": 99}, recorded_steps=steps)["passed"] is False
    assert reconcile_recipe_backtest(snapshot=snap, recorded_steps=[{"slot_label": "s1"}])["passed"] is False
    assert reconcile_recipe_backtest(snapshot={**snap, "day_steps": 123})["passed"] is False
    assert reconcile_recipe_backtest(snapshot={**snap, "day_steps": "bad"})["passed"] is False
    assert reconcile_recipe_backtest(snapshot=snap, recorded_steps=steps, oracle_slippage_bps=30.0)["passed"] is False
    assert reconcile_recipe_backtest(snapshot={}, recorded_steps=steps)["passed"] is False
    assert (
        reconcile_recipe_backtest(snapshot={**snap, "starting_capital": 0.0}, recorded_steps=steps)["passed"] is False
    )
    assert reconcile_recipe_backtest(snapshot={**snap, "total_trades": True}, recorded_steps=steps)["passed"] is False
    assert (
        reconcile_recipe_backtest(
            snapshot=snap, recorded_steps=steps, concurrency_config={"max_equity_pct_per_trade": float("nan")}
        )["passed"]
        is False
    )

    # OracleBook overflow (alloc // fill_px == inf) fails closed rather than raising OverflowError
    ov_snap = {
        "starting_capital": 1e308,
        "total_equity": 1e308,
        "total_trades": 0,
        "day_steps": [{"total_equity": 1e308}],
    }
    ov_steps = [{"slot_label": "s1", "signals": [{"action": "BUY", "ticker": "NVDA"}], "slot_prices": {"NVDA": 0.5}}]
    assert reconcile_recipe_backtest(snapshot=ov_snap, recorded_steps=ov_steps)["passed"] is False


def test_reconcile_live_recipe_paper_from_recipe_row_and_overflow_guards():
    s1 = PortfolioState.from_recipe_row(None)
    apply_portfolio_step(s1, slot_label="s1", signals=[{"action": "BUY", "ticker": "NVDA"}], prices={"NVDA": 100.0})
    row_after_s1 = {
        "id": "live-rt",
        "name": "RoundTrip",
        "paper_cash": round(s1.cash, 2),
        "paper_positions": enrich_open_positions(s1, {"NVDA": 102.0}),
        "paper_trades": s1.trades,
        "paper_equity_curve": s1.equity_curve,
    }
    s2 = PortfolioState.from_recipe_row(row_after_s1)
    apply_portfolio_step(
        s2,
        slot_label="s2",
        signals=[{"action": "EXIT", "ticker": "NVDA"}, {"action": "SELL", "ticker": "TSLA"}],
        prices={"NVDA": 110.0, "TSLA": 200.0},
    )
    row = {
        "id": "live-rt",
        "name": "RoundTrip",
        "paper_cash": round(s2.cash, 2),
        "paper_positions": enrich_open_positions(s2, {"TSLA": 195.0}),
        "paper_trades": s2.trades,
        "paper_equity_curve": s2.equity_curve[:-1] + [{"time": "s2", "equity": round(s2.cash, 2) - (12 * 195.0)}],
    }
    assert reconcile_live_recipe_paper(recipe_row=row)["passed"] is True
    assert (
        reconcile_live_recipe_paper(recipe_row={**row, "paper_equity_curve": [{"time": "s2", "equity": None}]})[
            "passed"
        ]
        is False
    )
    assert (
        reconcile_live_recipe_paper(
            recipe_row={
                **row,
                "paper_positions": [{"ticker": "BAD", "shares": 0, "entry_price": 10.0, "cost_basis": 0.0}],
            }
        )["passed"]
        is False
    )
    assert (
        reconcile_live_recipe_paper(
            recipe_row={**row, "paper_positions": [{"ticker": "BAD", "shares": 10, "entry_price": 10.0}]}
        )["passed"]
        is False
    )
    assert reconcile_live_recipe_paper(recipe_row=row, slippage_bps=float("nan"))["passed"] is False
    assert reconcile_live_recipe_paper(recipe_row=row, starting_capital=1e-10)["passed"] is False

    # Extreme finite pnl_net / entry_price overflow must fail closed (never emit inf to JSON)
    max_excess_ov = {
        "id": "ov",
        "paper_cash": 1e308,
        "paper_positions": [],
        "paper_trades": [
            {"ticker": "A", "action": "BUY", "entry_price": 9e307, "exit_price": 1.0, "shares": 1, "pnl_net": 1e308}
        ],
        "paper_equity_curve": [],
    }
    ov_rep = reconcile_live_recipe_paper(recipe_row=max_excess_ov)
    assert ov_rep["passed"] is False
    assert json.dumps(ov_rep, allow_nan=False)


def test_cli_backtest_live_recipes_malformed_empty_and_overflow_json(tmp_path, capsys):
    slots = [
        ("2026-04-06 09:30 ET", [{"action": "BUY", "ticker": "NVDA"}], {"NVDA": 100.0}),
        ("2026-04-06 12:30 ET", [], {"NVDA": 104.0}),
    ]
    snap_open, steps_open = _run_backtest(slots, liquidate_final=False)
    payload = {
        "backtest": {"snapshot": snap_open, "recorded_steps": steps_open, "liquidate_final_step": False},
        "live_recipes": [
            {
                "id": "lr1",
                "name": "OkLive",
                "paper_cash": 10000.0,
                "paper_positions": [],
                "paper_trades": [],
                "paper_equity_curve": [],
            }
        ],
        "live_recipe": {
            "id": "lr2",
            "name": "OkSingle",
            "paper_cash": 10000.0,
            "paper_positions": [],
            "paper_trades": [],
            "paper_equity_curve": [],
        },
        "daily_predictions": [
            {
                "target_date": "2026-11-02",
                "ticker": "SPY",
                "model_name": "",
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
    assert [r["dataset_source"] for r in out] == [
        "recipe_backtest",
        "live_recipe_paper",
        "live_recipe_paper",
        "daily_predictions",
    ]
    assert "OkLive" in format_receipt_markdown(out)

    in_file.write_text("[]", encoding="utf-8")
    assert main(["--json-input", str(in_file), "--format", "json"]) == 1
    assert json.loads(capsys.readouterr().out)[0]["passed"] is False

    in_file.write_text("{}", encoding="utf-8")
    assert main(["--json-input", str(in_file), "--fail-on-drift"]) == 1
    assert "`NA`" in capsys.readouterr().out

    in_file.write_text(
        '{"live_recipe": {"paper_cash": '
        + str(10**400)
        + '}, "backtest": {"snapshot": {"starting_capital": 100.0, "total_equity": 1e308}, "recorded_steps": []}}',
        encoding="utf-8",
    )
    assert main(["--json-input", str(in_file), "--format", "json", "--fail-on-drift"]) == 1
    big_out = json.loads(capsys.readouterr().out)
    assert big_out[0]["passed"] is False and big_out[1]["passed"] is False
