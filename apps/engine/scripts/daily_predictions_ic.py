"""Offline Pearson IC, Spearman Rank-IC, and sized PnL audit for daily_predictions."""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Any

import numpy as np
from scipy import stats

from local_autoresearch.quant_analytics import calculate_sized_trading_pnl
from scripts.reconcile_common import base_receipt, safe_float


def _safe_stat(xs: list[float], ys: list[float], fn: Any) -> float | None:
    if len(xs) < 3 or len(xs) != len(ys):
        return None
    x_arr, y_arr = np.asarray(xs, dtype=float), np.asarray(ys, dtype=float)
    if np.all(x_arr == x_arr[0]) or np.all(y_arr == y_arr[0]):
        return None
    try:
        val = float(fn(x_arr, y_arr).statistic)
    except (TypeError, ValueError, OverflowError):
        return None
    return round(val, 4) if math.isfinite(val) else None


def _norm_label(val: Any, default: str) -> str:
    cleaned = str(val or "").strip()
    return cleaned if cleaned else default


def audit_daily_predictions_ic(
    *,
    rows: list[dict[str, Any]],
    model_name: str | None = None,
    ticker: str | None = None,
) -> dict[str, Any]:
    """Compute Pearson IC, Spearman Rank-IC, and single-slice sized PnL over daily_predictions."""
    target_model = _norm_label(model_name, "UNKNOWN") if model_name is not None else None
    target_ticker = _norm_label(ticker, "UNKNOWN").upper() if ticker is not None else None

    sanitized, sig_strengths, exp_rets, real_sig, real_exp = [], [], [], [], []
    ordered = sorted((r for r in rows if isinstance(r, dict)), key=lambda x: str(x.get("target_date") or ""))
    for r in ordered:
        row_model, row_tkr = (
            _norm_label(r.get("model_name"), "UNKNOWN"),
            _norm_label(r.get("ticker"), "UNKNOWN").upper(),
        )
        if (target_model is not None and row_model != target_model) or (
            target_ticker is not None and row_tkr != target_ticker
        ):
            continue
        open_p, close_p = safe_float(r.get("open_price")), safe_float(r.get("close_price"))
        direction = str(r.get("predicted_direction") or "").upper().strip()
        if (
            open_p is None
            or close_p is None
            or open_p <= 0.0
            or close_p <= 0.0
            or direction not in {"UP", "DOWN", "HOLD"}
        ):
            continue
        raw_ret = (close_p - open_p) / open_p
        if not math.isfinite(raw_ret) or abs(raw_ret) > 1e6:
            continue
        raw_conf = safe_float(r.get("confidence"))
        sized_conf = 50.0 if raw_conf is None else max(50.0, min(100.0, raw_conf))
        sanitized.append(
            {
                "target_date": r.get("target_date"),
                "open_price": open_p,
                "close_price": close_p,
                "predicted_direction": direction,
                "confidence": sized_conf,
            }
        )
        if direction == "HOLD":
            continue
        sign = 1.0 if direction == "UP" else -1.0
        if raw_conf is not None:
            sig_strengths.append(sign * max(0.0, min(50.0, raw_conf - 50.0)))
            real_sig.append(raw_ret)
        if (exp_ret := safe_float(r.get("expected_return_pct"))) is not None:
            exp_rets.append(sign * abs(exp_ret))
            real_exp.append(raw_ret)

    sig_ic = _safe_stat(sig_strengths, real_sig, stats.pearsonr)
    sig_rank_ic = _safe_stat(sig_strengths, real_sig, stats.spearmanr)
    exp_rank_ic = _safe_stat(exp_rets, real_exp, stats.spearmanr)
    is_single_slice = target_model is not None and target_ticker is not None
    sized = calculate_sized_trading_pnl(sanitized) if (is_single_slice and sanitized) else None
    sized_ret = safe_float(sized["cumulative_return_pct"]) if sized else None
    sized_sharpe = safe_float(sized["annualized_sharpe"]) if sized else None
    dates = [str(r.get("target_date") or "") for r in sanitized]
    return {
        **base_receipt(
            "daily_predictions",
            "scipy-stats + quant_analytics",
            dates,
            len(sanitized),
            0.0,
            "open_to_close_unweighted_vs_kelly_sized",
            "excluded_from_ic_included_as_zero_in_sized_pnl",
        ),
        "model_name": target_model or "ALL",
        "ticker": target_ticker or "ALL",
        "active_signal_count": sum(1 for r in sanitized if r["predicted_direction"] != "HOLD"),
        "signal_ic_pearson": sig_ic,
        "signal_rank_ic_spearman": sig_rank_ic,
        "expected_return_rank_ic_spearman": exp_rank_ic,
        "sized_cumulative_return_pct": round(sized_ret, 4) if sized_ret is not None else None,
        "sized_annualized_sharpe": round(sized_sharpe, 4) if sized_sharpe is not None else None,
    }


def group_daily_prediction_rows(
    rows: list[Any], *, model_filter: str | None, ticker_filter: str | None
) -> list[dict[str, Any]]:
    """Group daily_predictions rows by normalized (model_name, ticker) and audit each slice."""
    m_flt = _norm_label(model_filter, "UNKNOWN") if model_filter is not None else None
    t_flt = _norm_label(ticker_filter, "UNKNOWN").upper() if ticker_filter is not None else None
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        if not isinstance(row, dict):
            continue
        m, t = _norm_label(row.get("model_name"), "UNKNOWN"), _norm_label(row.get("ticker"), "UNKNOWN").upper()
        if (m_flt and m != m_flt) or (t_flt and t != t_flt):
            continue
        grouped[(m, t)].append(row)
    if not grouped:
        return [audit_daily_predictions_ic(rows=[], model_name=m_flt, ticker=t_flt)]
    return [audit_daily_predictions_ic(rows=grp, model_name=m, ticker=t) for (m, t), grp in sorted(grouped.items())]
