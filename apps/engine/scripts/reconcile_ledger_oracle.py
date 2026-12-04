"""Offline ledger reconciliation oracle and IC / Rank-IC statistical audit CLI.

Read-only verification script covering three clearly labeled datasets:
1. ``recipe_backtest``: supports signal replay (``recorded_steps``) and persisted
   ``BacktestAccumulator.snapshot()`` self-consistency reconciliation.
2. ``live_recipe_paper``: per-trade PnL, per-position cost_basis, and cash/MTM checks.
3. ``daily_predictions``: grouped ``(model_name, ticker)`` Pearson IC, Rank-IC, and sized PnL.
"""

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
from scripts.reconcile_common import (  # noqa: E402
    OracleBook,
    audit_ledger_state,
    base_receipt,
    bps_diff,
    format_receipt_markdown,
    safe_float,
    safe_int,
    step_book,
    valid_slippage_bps,
)

DEFAULT_SLIPPAGE_BPS = 5.0
DEFAULT_STARTING_CAPITAL = 10000.0


def _valid_tolerance(raw: Any) -> float | None:
    tol = safe_float(raw)
    return tol if tol is not None and tol >= 0.0 else None


def _parse_concurrency(concurrency_config: Any) -> tuple[int, float] | None:
    if concurrency_config is None:
        return 4, 25.0
    if not isinstance(concurrency_config, dict):
        return None
    raw_max, raw_pct = concurrency_config.get("max_open_trades"), concurrency_config.get("max_equity_pct_per_trade")
    max_open = 4 if raw_max is None else (max(1, m or 4) if (m := safe_int(raw_max)) is not None else None)
    pct = (
        25.0
        if raw_pct is None
        else (max(1.0, min(100.0, p or 25.0)) if (p := safe_float(raw_pct)) is not None else None)
    )
    return (max_open, pct) if (max_open is not None and pct is not None) else None


def _reconcile_snapshot_accounting(
    snapshot: dict[str, Any], *, starting_capital: float, slip_bps: float, tol_bps: float, base: dict[str, Any]
) -> dict[str, Any]:
    trades, positions, steps = snapshot.get("trades"), snapshot.get("open_positions"), snapshot.get("day_steps")
    cash, final_eq, total_tr = (
        safe_float(snapshot.get("cash")),
        safe_float(snapshot.get("total_equity")),
        safe_int(snapshot.get("total_trades")),
    )
    if (
        not (isinstance(trades, list) and isinstance(positions, list) and isinstance(steps, list))
        or cash is None
        or final_eq is None
        or total_tr is None
    ):
        return {**base, "final_equity_drift_bps": None, "max_step_drift_bps": None, "passed": False}

    audit = audit_ledger_state(
        trades=trades,
        positions=positions,
        recorded_cash=cash,
        recorded_equity=final_eq,
        starting_capital=starting_capital,
        slip_bps=slip_bps,
    )
    step_pnls = [safe_float(s.get("day_pnl_net")) for s in steps if isinstance(s, dict)]
    step_eqs = [safe_float(s.get("total_equity")) for s in steps if isinstance(s, dict)]
    bad_step = len(step_pnls) != len(steps) or any(p is None for p in step_pnls) or any(eq is None for eq in step_eqs)
    step_pnl_drift = (
        abs(sum(p for p in step_pnls if p is not None) - audit["recorded_pnl"]) if not bad_step else float("inf")
    )
    last_step_eq = step_eqs[-1] if step_eqs else final_eq
    last_step_drift = bps_diff(last_step_eq, final_eq, starting_capital) if last_step_eq is not None else None
    final_drift = audit["final_equity_drift_bps"]
    passed = (
        audit["ledger_ok"]
        and (not bad_step)
        and final_drift is not None
        and last_step_drift is not None
        and total_tr == len(trades)
        and step_pnl_drift <= 0.05 * max(1, len(steps))
        and max(final_drift, last_step_drift) <= (tol_bps + audit["rounding_slack_bps"])
    )
    return {
        **base,
        "engine_return_pct": audit["engine_return_pct"],
        "oracle_return_pct": audit["oracle_return_pct"],
        "final_equity_drift_bps": audit["final_equity_drift_bps"],
        "max_step_drift_bps": None,
        "passed": passed,
    }


def _check_replay_accounting(
    snapshot: dict[str, Any], book: OracleBook, starting_capital: float, slip_bps: float, tol_bps: float
) -> bool:
    if any(k not in snapshot for k in ("cash", "open_positions", "trades")):
        return False
    snap_cash, op, tr = safe_float(snapshot["cash"]), snapshot["open_positions"], snapshot["trades"]
    cash_drift = bps_diff(snap_cash, book.cash, starting_capital) if snap_cash is not None else None
    if cash_drift is None or cash_drift > tol_bps or not isinstance(op, list) or not isinstance(tr, list):
        return False
    snap_book = {
        str(p.get("ticker") or "").upper().strip(): safe_float(p.get("shares")) for p in op if isinstance(p, dict)
    }
    if (
        len(snap_book) != len(op)
        or snap_book != {k: v["shares"] for k, v in book.positions.items()}
        or len(tr) != book.closed_trades
    ):
        return False
    return _reconcile_snapshot_accounting(
        snapshot, starting_capital=starting_capital, slip_bps=slip_bps, tol_bps=tol_bps, base={}
    )["passed"]


def reconcile_recipe_backtest(
    *,
    snapshot: Any,
    recorded_steps: Any = None,
    oracle_slippage_bps: Any = DEFAULT_SLIPPAGE_BPS,
    tolerance_bps: Any = 0.5,
    concurrency_config: Any = None,
    liquidate_final_step: bool = True,
) -> dict[str, Any]:
    """Reconcile BacktestAccumulator.snapshot() via slot_prices replay or snapshot accounting."""
    raw_steps = snapshot.get("day_steps") if isinstance(snapshot, dict) else None
    steps_in = (
        recorded_steps if isinstance(recorded_steps, list) else (raw_steps if isinstance(raw_steps, list) else [])
    )
    labels = [str(s.get("slot_label") or s.get("day") or "") for s in steps_in if isinstance(s, dict)]
    slip_bps = valid_slippage_bps(oracle_slippage_bps)
    tol_bps = _valid_tolerance(tolerance_bps)
    start_cap = safe_float(snapshot.get("starting_capital")) if isinstance(snapshot, dict) else None
    final_eq = safe_float(snapshot.get("total_equity")) if isinstance(snapshot, dict) else None
    has_prices = (
        isinstance(recorded_steps, list)
        and len(recorded_steps) > 0
        and all(isinstance(s, dict) and isinstance(s.get("slot_prices"), dict) for s in recorded_steps)
    )
    hold = (
        ("end_of_window_liquidated" if liquidate_final_step else "held_positions_marked")
        if has_prices
        else "snapshot_accounting"
    )
    base = base_receipt(
        "recipe_backtest", "independent-python-ledger-oracle", labels, len(steps_in), slip_bps, "net_equity", hold
    )
    if (
        not isinstance(snapshot, dict)
        or start_cap is None
        or start_cap < 1e-6
        or slip_bps is None
        or final_eq is None
        or tol_bps is None
    ):
        return {**base, "final_equity_drift_bps": None, "max_step_drift_bps": None, "passed": False}
    if not has_prices:
        if recorded_steps is not None or not isinstance(raw_steps, list):
            return {**base, "final_equity_drift_bps": None, "max_step_drift_bps": None, "passed": False}
        return _reconcile_snapshot_accounting(
            snapshot, starting_capital=start_cap, slip_bps=slip_bps, tol_bps=tol_bps, base=base
        )

    cc, raw_trades = _parse_concurrency(concurrency_config), safe_int(snapshot.get("total_trades"))
    if cc is None or not isinstance(raw_steps, list) or raw_trades is None:
        return {**base, "final_equity_drift_bps": None, "max_step_drift_bps": None, "passed": False}

    book = OracleBook(cash=start_cap, slip=slip_bps / 10000.0, max_open=cc[0], pct_per_trade=cc[1])
    step_eqs_orc = [
        step_book(book, step, liquidate_now=(liquidate_final_step and idx == len(steps_in) - 1))
        for idx, step in enumerate(steps_in)
    ]
    orc_final = step_eqs_orc[-1] if step_eqs_orc else start_cap
    step_eqs = [safe_float(s.get("total_equity")) if isinstance(s, dict) else None for s in raw_steps]
    step_drifts = [
        bps_diff(eq, o_eq, start_cap)
        for eq, o_eq in zip(step_eqs, step_eqs_orc, strict=False)
        if eq is not None and o_eq is not None
    ]
    invalid_step = len(step_drifts) != len(step_eqs) or any(d is None for d in step_drifts) or orc_final is None
    max_step_drift = None if invalid_step else max((d for d in step_drifts if d is not None), default=0.0)
    final_drift = bps_diff(final_eq, orc_final, start_cap) if orc_final is not None else None
    eng_ret = safe_float(((final_eq - start_cap) / start_cap) * 100.0)
    orc_ret = safe_float(((orc_final - start_cap) / start_cap) * 100.0) if orc_final is not None else None
    trade_delta, step_delta = raw_trades - book.closed_trades, len(raw_steps) - len(steps_in)
    acct_ok = _check_replay_accounting(snapshot, book, start_cap, slip_bps, tol_bps)
    if final_drift is None or eng_ret is None or orc_ret is None:
        return {**base, "final_equity_drift_bps": None, "max_step_drift_bps": None, "passed": False}
    return {
        **base,
        "engine_return_pct": round(eng_ret, 4),
        "oracle_return_pct": round(orc_ret, 4),
        "final_equity_drift_bps": final_drift,
        "max_step_drift_bps": max_step_drift,
        "step_count_delta": step_delta,
        "trade_count_delta": trade_delta,
        "passed": (
            (not invalid_step)
            and acct_ok
            and max(final_drift, max_step_drift or 0.0) <= tol_bps
            and trade_delta == 0
            and step_delta == 0
        ),
    }


def reconcile_live_recipe_paper(
    *,
    recipe_row: Any,
    starting_capital: Any = DEFAULT_STARTING_CAPITAL,
    slippage_bps: Any = DEFAULT_SLIPPAGE_BPS,
    tolerance_bps: Any = 1.0,
) -> dict[str, Any]:
    """Reconcile a live strategy_recipes row per-trade, per-position, and vs equity curve."""
    if not isinstance(recipe_row, dict):
        return {
            **base_receipt(
                "live_recipe_paper", "independent-python-ledger-oracle", [], 0, None, "net_equity", "invalid"
            ),
            "final_equity_drift_bps": None,
            "passed": False,
        }
    trades = [] if (raw_tr := recipe_row.get("paper_trades")) is None else raw_tr
    positions = [] if (raw_pos := recipe_row.get("paper_positions")) is None else raw_pos
    curve = [] if (raw_cv := recipe_row.get("paper_equity_curve")) is None else raw_cv
    labels = [str(pt.get("time") or "") for pt in curve if isinstance(pt, dict)] if isinstance(curve, list) else []
    slip_bps, tol_bps = valid_slippage_bps(slippage_bps), _valid_tolerance(tolerance_bps)
    start_cap, cash = safe_float(starting_capital), safe_float(recipe_row.get("paper_cash"))
    base = {
        **base_receipt(
            "live_recipe_paper",
            "independent-python-ledger-oracle",
            labels,
            len(trades) if isinstance(trades, list) else 0,
            slip_bps,
            "net_equity",
            "open_positions_marked_at_latest_price",
        ),
        "recipe_id": str(recipe_row.get("id") or "unknown"),
        "recipe_name": str(recipe_row.get("name") or "unknown"),
    }
    if (
        not (isinstance(trades, list) and isinstance(positions, list) and isinstance(curve, list))
        or start_cap is None
        or start_cap < 1e-6
        or cash is None
        or slip_bps is None
        or tol_bps is None
    ):
        return {**base, "final_equity_drift_bps": None, "passed": False}
    if curve and (not isinstance(curve[-1], dict) or (last_eq := safe_float(curve[-1].get("equity"))) is None):
        return {**base, "final_equity_drift_bps": None, "passed": False}

    audit = audit_ledger_state(
        trades=trades,
        positions=positions,
        recorded_cash=cash,
        recorded_equity=(last_eq if curve else None),
        starting_capital=start_cap,
        slip_bps=slip_bps,
    )
    drift = audit["final_equity_drift_bps"]
    return {
        **base,
        "engine_return_pct": audit["engine_return_pct"],
        "oracle_return_pct": audit["oracle_return_pct"],
        "final_equity_drift_bps": drift,
        "max_trade_pnl_excess_drift": audit["max_trade_pnl_excess_drift"],
        "passed": audit["ledger_ok"] and drift is not None and drift <= (tol_bps + audit["rounding_slack_bps"]),
    }


def _collect_cli_reports(payload: dict[str, Any], *, model: str | None, ticker: str | None) -> list[dict[str, Any]]:
    reports: list[dict[str, Any]] = []
    if "backtest" in payload:
        bt = payload["backtest"]
        raw_liq = bt.get("liquidate_final_step", True) if isinstance(bt, dict) else None
        if isinstance(bt, dict) and isinstance(raw_liq, bool):
            reports.append(
                reconcile_recipe_backtest(
                    snapshot=bt.get("snapshot"),
                    recorded_steps=bt.get("recorded_steps"),
                    oracle_slippage_bps=bt.get("slippage_bps", DEFAULT_SLIPPAGE_BPS),
                    tolerance_bps=bt.get("tolerance_bps", 0.5),
                    concurrency_config=bt.get("concurrency_config"),
                    liquidate_final_step=raw_liq,
                )
            )
        else:
            reports.append(
                {
                    **base_receipt(
                        "recipe_backtest", "independent-python-ledger-oracle", [], 0, None, "net_equity", "invalid"
                    ),
                    "passed": False,
                }
            )
    live_rows: list[Any] = []
    if "live_recipes" in payload:
        raw_live = payload["live_recipes"]
        live_rows.extend(raw_live if isinstance(raw_live, list) else [None])
    if "live_recipe" in payload:
        live_rows.append(payload["live_recipe"])
    for lr in live_rows:
        kw = (
            {
                "starting_capital": lr.get("starting_capital", DEFAULT_STARTING_CAPITAL),
                "slippage_bps": lr.get("slippage_bps", DEFAULT_SLIPPAGE_BPS),
                "tolerance_bps": lr.get("tolerance_bps", 1.0),
            }
            if isinstance(lr, dict)
            else {}
        )
        reports.append(reconcile_live_recipe_paper(recipe_row=lr, **kw))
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
    """CLI entrypoint for running read-only reconciliation on recorded JSON snapshots."""
    parser = argparse.ArgumentParser(description="Offline ledger reconciliation & IC audit")
    parser.add_argument("--json-input", type=Path, required=True, help="Path to read-only JSON payload")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")
    parser.add_argument("--model", default=None, help="Filter daily_predictions by model_name")
    parser.add_argument("--ticker", default=None, help="Filter daily_predictions by ticker")
    parser.add_argument("--fail-on-drift", action="store_true", help="Exit 1 if any reconciliation fails")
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
