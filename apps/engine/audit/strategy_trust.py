"""Live SPY statistical significance, promotion verdict, and CUSUM decay engine."""

from __future__ import annotations

import math
from datetime import UTC, date, datetime
from typing import Any

import numpy as np

from core.config import is_archived_portfolio, logger
from core.db import get_db_client

MIN_LIVE_DAYS_FOR_VERDICT = 60
MIN_LIVE_TRADES_FOR_VERDICT = 10
PROMOTE_P_THRESHOLD = 0.05
MIN_ALPACA_MATCH_PCT = 95.0
STALE_TRADE_DAYS = 30
DECAY_CUSUM_Z = 2.0
DECAY_MIN_PEAK_EXCESS_PCT = 1.0
TRADING_DAYS_PER_YEAR = 252
Z_POWER_80_ALPHA_05 = 2.486
MSPRT_TAU = 1.0 / math.sqrt(TRADING_DAYS_PER_YEAR)
# The attestation window starts at the deploy that made every writer mirror inline.
# Before it, 534 of 1,007 trades carried no order id; those stay as history but must not
# drag the mirror bar down for the lane that fixed it.
ATTESTATION_INCEPTION = "2026-12-14T00:00:00+00:00"
TRUST_TABLE = "portfolio_trust_audits"
TRUST_HISTORY_TABLE = "portfolio_trust_audit_history"
TRUST_VERDICT_TIER = {
    "PROMOTED": 0,
    "COLLECTING DATA": 1,
    "NO EDGE": 2,
    "DECAYING": 3,
}


def one_sided_normal_p(t_stat: float) -> float:
    """Upper-tail normal p-value P(Z >= t_stat), clamped to [0, 1]."""
    if not math.isfinite(t_stat):
        return 1.0
    p = 0.5 * math.erfc(t_stat / math.sqrt(2.0))
    return float(min(1.0, max(0.0, p)))


def compute_active_returns(
    equity_series: list[tuple[date, float]],
    spy_closes: dict[date, float],
) -> list[tuple[date, float, float, float]]:
    """Return [(date, r_p, r_spy, d_t)] over overlapping dates with positive values."""
    clean_eq = sorted(
        ((d, float(v)) for d, v in equity_series if v is not None and math.isfinite(v) and v > 0 and d in spy_closes),
        key=lambda item: item[0],
    )
    out: list[tuple[date, float, float, float]] = []
    for idx in range(1, len(clean_eq)):
        prev_d, prev_eq = clean_eq[idx - 1]
        cur_d, cur_eq = clean_eq[idx]
        prev_spy = spy_closes.get(prev_d, 0.0)
        cur_spy = spy_closes.get(cur_d, 0.0)
        if prev_eq <= 0 or not math.isfinite(prev_spy) or not math.isfinite(cur_spy) or prev_spy <= 0 or cur_spy <= 0:
            continue
        r_p = (cur_eq / prev_eq) - 1.0
        r_spy = (cur_spy / prev_spy) - 1.0
        out.append((cur_d, r_p, r_spy, r_p - r_spy))
    return out


def compute_continuous_active_returns(
    equity_series: list[tuple[date, float]],
    spy_closes: dict[date, float],
) -> list[tuple[date, float, float, float]]:
    """Return [(session_date, r_p, r_spy, d_t)] for a 24/7 book on the SPY session grid.

    The first mark is the base, priced against the latest SPY close on/before its date.
    Each later SPY close uses the book's latest mark at/before that close, so weekend and
    holiday P&L is counted in the next session's excess return.
    """
    marks = sorted(
        ((d, float(v)) for d, v in equity_series if v is not None and math.isfinite(v) and v > 0),
        key=lambda item: item[0],
    )
    if not marks or not spy_closes:
        return []
    start_date, start_eq = marks[0]
    prior_sessions = [d for d in spy_closes if d <= start_date and spy_closes[d] > 0]
    if not prior_sessions:
        return []
    base_session = max(prior_sessions)
    session_dates = sorted(d for d, px in spy_closes.items() if px > 0 and d > start_date)
    if not session_dates:
        return []

    out: list[tuple[date, float, float, float]] = []
    prev_eq = start_eq
    prev_spy = spy_closes[base_session]
    mark_idx = 0
    latest_eq = start_eq
    for session_date in session_dates:
        while mark_idx < len(marks) and marks[mark_idx][0] <= session_date:
            latest_eq = marks[mark_idx][1]
            mark_idx += 1
        cur_spy = spy_closes[session_date]
        r_p = (latest_eq / prev_eq) - 1.0
        r_spy = (cur_spy / prev_spy) - 1.0
        out.append((session_date, r_p, r_spy, r_p - r_spy))
        prev_eq = latest_eq
        prev_spy = cur_spy
    return out


def compute_max_drawdown_pct(equity_series: list[float]) -> float:
    """Unmasked peak-to-trough percentage drop (non-negative)."""
    peak = 0.0
    max_dd = 0.0
    for val in equity_series:
        if val is None or not math.isfinite(val) or val <= 0:
            continue
        if val > peak:
            peak = val
        if peak > 0:
            dd = ((peak - val) / peak) * 100.0
            if dd > max_dd:
                max_dd = dd
    return round(max_dd, 4)


def _newey_west_mean_se(series: np.ndarray) -> float:
    """Newey-West HAC standard error of the sample mean."""
    n = len(series)
    if n < 2:
        return 0.0
    centered = series - np.mean(series)
    gamma0 = float(np.dot(centered, centered) / n)
    lag = max(1, int(4.0 * ((n / 100.0) ** (2.0 / 9.0))))
    var = gamma0
    for k in range(1, min(lag, n - 1) + 1):
        weight = 1.0 - (k / (lag + 1.0))
        gamma_k = float(np.dot(centered[k:], centered[:-k]) / n)
        var += 2.0 * weight * gamma_k
    var = max(var, 1e-16)
    return math.sqrt(var / n)


def compute_capm_hac(r_p: np.ndarray, r_spy: np.ndarray) -> tuple[float, float, float]:
    """OLS r_p = alpha + beta * r_spy + eps with Newey-West HAC alpha p-value."""
    n = len(r_p)
    if n < 5 or np.std(r_spy) < 1e-12:
        return 0.0, 1.0, 1.0
    x_mean = float(np.mean(r_spy))
    y_mean = float(np.mean(r_p))
    dx = r_spy - x_mean
    denom = float(np.dot(dx, dx))
    if denom <= 1e-16:
        return 0.0, 1.0, 1.0
    beta = float(np.dot(dx, r_p - y_mean) / denom)
    alpha_daily = y_mean - beta * x_mean
    resid = r_p - (alpha_daily + beta * r_spy)

    # HAC variance for OLS intercept via influence function: (1 - x_mean * dx / var_x) * resid
    var_x = denom / n
    score = (1.0 - (x_mean * dx) / var_x) * resid
    se_alpha = _newey_west_mean_se(score)
    t_alpha = alpha_daily / se_alpha if se_alpha > 1e-12 else 0.0
    return round(alpha_daily * TRADING_DAYS_PER_YEAR * 100.0, 4), round(beta, 4), one_sided_normal_p(t_alpha)


def moving_block_bootstrap_p(d: np.ndarray, *, n_boot: int = 2000, seed: int = 42) -> float:
    """One-sided moving-block bootstrap p-value for H1: mean(d) > 0."""
    n = len(d)
    if n < 5:
        return 1.0
    obs_mean = float(np.mean(d))
    if obs_mean <= 0:
        return 1.0
    centered = d - obs_mean
    block_len = max(5, min(10, int(round(n ** (1.0 / 3.0)))))
    max_start = max(1, n - block_len + 1)
    n_blocks = math.ceil(n / block_len)
    rng = np.random.default_rng(seed)

    starts = rng.integers(0, max_start, size=(n_boot, n_blocks))
    offsets = np.arange(block_len)
    indices = (starts[..., None] + offsets).reshape(n_boot, -1)[:, :n]
    boot_means = np.mean(centered[indices], axis=1)
    hits = int(np.sum(boot_means >= obs_mean))
    return float((hits + 1) / (n_boot + 1))


def always_valid_seq_p(d: np.ndarray) -> float:
    """Always-valid sequential p-value via mixture SPRT (safe under daily peeking)."""
    n = len(d)
    if n < 10:
        return 1.0
    tau2 = MSPRT_TAU * MSPRT_TAU
    sum_z = 0.0
    max_e = 1.0
    # Expanding scale from prior days avoids lookahead while stabilizing early steps.
    for t in range(5, n):
        hist = d[:t]
        sigma = float(np.std(hist, ddof=1))
        if sigma <= 1e-12 or not math.isfinite(sigma):
            continue
        z_t = float(d[t]) / sigma
        sum_z += z_t
        k = t - 4
        if sum_z > 0:
            denom = 1.0 + tau2 * k
            exponent = min(50.0, (tau2 * sum_z * sum_z) / (2.0 * denom))
            e_k = math.exp(exponent) / math.sqrt(denom)
            if e_k > max_e:
                max_e = e_k
    return float(min(1.0, 1.0 / max_e))


def adjust_p_values(p_values: list[float]) -> tuple[list[float], list[float]]:
    """Return (q_bh, p_holm) across the full cohort."""
    m = len(p_values)
    if m == 0:
        return [], []
    order = sorted(range(m), key=lambda i: p_values[i])

    # Benjamini-Hochberg
    q_bh = [1.0] * m
    running_min = 1.0
    for rank_rev, idx in enumerate(reversed(order)):
        rank = m - rank_rev
        val = min(1.0, (p_values[idx] * m) / rank)
        running_min = min(running_min, val)
        q_bh[idx] = running_min

    # Holm-Bonferroni
    p_holm = [1.0] * m
    running_max = 0.0
    for rank_zero, idx in enumerate(order):
        val = min(1.0, p_values[idx] * (m - rank_zero))
        running_max = max(running_max, val)
        p_holm[idx] = running_max

    return q_bh, p_holm


def detect_cusum_decay(d: np.ndarray) -> tuple[bool, float, float]:
    """Return (is_decaying, cusum_z, rolling_60d_excess_pct)."""
    n = len(d)
    if n < 20:
        return False, 0.0, 0.0
    cum = np.cumsum(d)
    peak_idx = int(np.argmax(cum))
    peak_val = float(cum[peak_idx])
    cur_val = float(cum[-1])
    rolling_60 = float(np.sum(d[-min(60, n) :])) * 100.0
    sigma = float(np.std(d, ddof=1))
    if sigma <= 1e-12 or peak_val * 100.0 < DECAY_MIN_PEAK_EXCESS_PCT:
        return False, 0.0, round(rolling_60, 4)

    elapsed = max(20, (n - 1) - peak_idx)
    cusum_z = max(0.0, (peak_val - cur_val) / (sigma * math.sqrt(elapsed)))
    is_decaying = cusum_z >= DECAY_CUSUM_Z and rolling_60 < 0.0
    return is_decaying, round(cusum_z, 4), round(rolling_60, 4)


def classify_verdict(
    *,
    live_days: int,
    total_trades: int,
    is_stale: bool,
    is_decaying: bool,
    excess_return_pct: float,
    capm_alpha_annualized: float,
    p_seq: float,
    q_bh: float,
    alpaca_match_pct: float,
    auditor_passed: bool,
) -> tuple[str, str]:
    """Mutually exclusive 4-state promotion verdict."""
    if is_decaying:
        return "DECAYING", "CUSUM active-return drawdown breached threshold with negative 60d excess."
    if live_days < MIN_LIVE_DAYS_FOR_VERDICT or total_trades < MIN_LIVE_TRADES_FOR_VERDICT:
        return (
            "COLLECTING DATA",
            f"Needs >= {MIN_LIVE_DAYS_FOR_VERDICT} live days and >= {MIN_LIVE_TRADES_FOR_VERDICT} trades.",
        )
    if (
        not is_stale
        and excess_return_pct > 0
        and capm_alpha_annualized > 0
        and p_seq < PROMOTE_P_THRESHOLD
        and q_bh < PROMOTE_P_THRESHOLD
        and alpaca_match_pct >= MIN_ALPACA_MATCH_PCT
        and auditor_passed
    ):
        return "PROMOTED", "Passes always-valid, FDR-adjusted, alpha, and Alpaca receipt bars (since Dec 14)."
    return "NO EDGE", "Does not yet beat SPY past luck and audit requirements."


def _evaluate_single_raw(
    entry: dict[str, Any],
    spy_closes: dict[date, float],
    as_of_date: date,
    *,
    include_bootstrap: bool = True,
) -> dict[str, Any]:
    eq_series = entry.get("equity_series") or []
    aligned = (
        compute_continuous_active_returns(eq_series, spy_closes)
        if entry.get("continuous")
        else compute_active_returns(eq_series, spy_closes)
    )
    live_days = len(aligned)
    r_p = np.array([row[1] for row in aligned], dtype=float)
    r_spy = np.array([row[2] for row in aligned], dtype=float)
    d = np.array([row[3] for row in aligned], dtype=float)

    port_ret = float(np.prod(1.0 + r_p) - 1.0) * 100.0 if live_days else 0.0
    spy_ret = float(np.prod(1.0 + r_spy) - 1.0) * 100.0 if live_days else 0.0
    excess_ret = port_ret - spy_ret

    sd = float(np.std(d, ddof=1)) if live_days >= 2 else 0.0
    ir = float((np.mean(d) / sd) * math.sqrt(TRADING_DAYS_PER_YEAR)) if sd > 1e-12 else 0.0
    days_needed = int(math.ceil(TRADING_DAYS_PER_YEAR * ((Z_POWER_80_ALPHA_05 / ir) ** 2))) if ir > 0.05 else None

    se_d = _newey_west_mean_se(d) if live_days >= 5 else 0.0
    p_hac = one_sided_normal_p(float(np.mean(d)) / se_d) if se_d > 1e-12 else 1.0
    capm_alpha, capm_beta, _ = compute_capm_hac(r_p, r_spy)
    p_boot = moving_block_bootstrap_p(d, seed=42) if include_bootstrap else 1.0
    p_seq = always_valid_seq_p(d)
    is_decaying, cusum_z, rolling_60d = detect_cusum_decay(d)

    up_mask = r_spy > 0
    down_mask = r_spy < 0
    up_bps = round(float(np.mean(d[up_mask])) * 10000.0, 2) if np.any(up_mask) else 0.0
    down_bps = round(float(np.mean(d[down_mask])) * 10000.0, 2) if np.any(down_mask) else 0.0

    last_trade_raw = entry.get("last_trade_at")
    is_stale = True
    if isinstance(last_trade_raw, str) and last_trade_raw:
        last_d = datetime.fromisoformat(last_trade_raw.replace("Z", "+00:00")).date()
        is_stale = (as_of_date - last_d).days > STALE_TRADE_DAYS

    return {
        "portfolio_id": entry["portfolio_id"],
        "as_of_date": as_of_date.isoformat(),
        "live_days": live_days,
        "days_needed": days_needed,
        "total_trades": int(entry.get("total_trades") or 0),
        "last_trade_at": last_trade_raw,
        "portfolio_return_pct": round(port_ret, 4),
        "spy_return_pct": round(spy_ret, 4),
        "excess_return_pct": round(excess_ret, 4),
        "max_drawdown_pct": compute_max_drawdown_pct([v for _, v in eq_series]),
        "info_ratio": round(ir, 4),
        "capm_alpha_annualized": capm_alpha,
        "capm_beta": capm_beta,
        "p_hac": round(p_hac, 6),
        "p_boot": round(p_boot, 6),
        "p_seq": round(p_seq, 6),
        "is_decaying": is_decaying,
        "cusum_z": cusum_z,
        "rolling_60d_excess_pct": rolling_60d,
        "up_day_excess_bps": up_bps,
        "down_day_excess_bps": down_bps,
        "alpaca_match_pct": round(float(entry.get("alpaca_match_pct") or 0.0), 2),
        "alpaca_all_time_match_pct": round(float(entry.get("alpaca_all_time_match_pct") or 0.0), 2),
        "auditor_passed": bool(entry.get("auditor_passed", True)),
        "auditor_checked_at": entry.get("auditor_checked_at"),
        "_is_stale": is_stale,
    }


def evaluate_portfolio_cohort(
    *,
    portfolios: list[dict[str, Any]],
    spy_closes: dict[date, float],
    as_of_date: date,
    include_bootstrap: bool = True,
) -> list[dict[str, Any]]:
    """Compute cohort-adjusted significance and promotion verdicts for all portfolios."""
    if not portfolios:
        return []
    raw_rows = [
        _evaluate_single_raw(p, spy_closes, as_of_date, include_bootstrap=include_bootstrap) for p in portfolios
    ]
    q_bh, p_holm = adjust_p_values([r["p_hac"] for r in raw_rows])
    computed_at = datetime.now(UTC).isoformat()
    cohort_size = len(raw_rows)
    out: list[dict[str, Any]] = []
    for idx, row in enumerate(raw_rows):
        is_stale = bool(row.pop("_is_stale"))
        verdict, reason = classify_verdict(
            live_days=row["live_days"],
            total_trades=row["total_trades"],
            is_stale=is_stale,
            is_decaying=row["is_decaying"],
            excess_return_pct=row["excess_return_pct"],
            capm_alpha_annualized=row["capm_alpha_annualized"],
            p_seq=row["p_seq"],
            q_bh=q_bh[idx],
            alpaca_match_pct=row["alpaca_match_pct"],
            auditor_passed=row["auditor_passed"],
        )
        out.append(
            {
                **row,
                "computed_at": computed_at,
                "q_bh": round(q_bh[idx], 6),
                "p_holm": round(p_holm[idx], 6),
                "cohort_size": cohort_size,
                "verdict": verdict,
                "verdict_reason": reason,
            }
        )
    return out


def _fetch_all_rows(
    sb: Any,
    table: str,
    columns: str,
    *,
    eq_filters: tuple[tuple[str, str], ...] = (),
    order_col: str | None = None,
    page_size: int = 1000,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    offset = 0
    while True:
        q = sb.table(table).select(columns)
        for col, val in eq_filters:
            q = q.eq(col, val)
        if order_col:
            q = q.order(order_col, desc=False)
        batch = q.range(offset, offset + page_size - 1).execute().data or []
        if not isinstance(batch, list) or not batch:
            break
        rows.extend(batch)
        if len(batch) < page_size:
            break
        offset += page_size
    return rows


def _fetch_spy_closes(sb: Any) -> dict[date, float]:
    rows = _fetch_all_rows(
        sb, "price_history", "fetched_at, close, price", eq_filters=(("ticker", "SPY"),), order_col="fetched_at"
    )
    out: dict[date, float] = {}
    for row in rows:
        raw_d = row.get("fetched_at")
        raw_c = row.get("close") if row.get("close") is not None else row.get("price")
        if raw_d and raw_c is not None:
            val = float(raw_c)
            if math.isfinite(val) and val > 0:
                dt = datetime.fromisoformat(str(raw_d).replace("Z", "+00:00")).date()
                out[dt] = val
    return out


def rank_trust_cohort(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Rank audited portfolios identically to get_leaderboard_page(p_sort_by='trust')."""
    ordered = sorted(
        rows,
        key=lambda r: (
            TRUST_VERDICT_TIER.get(str(r.get("verdict") or ""), 4),
            float(r.get("p_seq", 1.0)),
            -float(r.get("excess_return_pct", -999999.0)),
            -float(r.get("alpaca_match_pct", 0.0)),
            -int(r.get("live_days", 0)),
            str(r.get("portfolio_id") or ""),
        ),
    )
    return [{**row, "trust_rank": idx + 1} for idx, row in enumerate(ordered)]


def _to_history_rows(evaluated: list[dict[str, Any]], session_date: date) -> list[dict[str, Any]]:
    ranked = rank_trust_cohort(evaluated)
    iso_date = session_date.isoformat()
    return [
        {
            "session_date": iso_date,
            "portfolio_id": row["portfolio_id"],
            "trust_rank": row["trust_rank"],
            "verdict": row["verdict"],
            "live_days": row["live_days"],
            "days_needed": row["days_needed"],
            "total_trades": row["total_trades"],
            "excess_return_pct": row["excess_return_pct"],
            "p_seq": row["p_seq"],
            "q_bh": row["q_bh"],
            "alpaca_match_pct": row["alpaca_match_pct"],
            "computed_at": row["computed_at"],
        }
        for row in ranked
    ]


def _alpaca_match_pct(trades: list[dict[str, Any]], filled_trade_ids: set[str]) -> float:
    att_trades = [t for t in trades if str(t.get("executed_at") or "") >= ATTESTATION_INCEPTION]
    if not att_trades:
        return 100.0
    matched = sum(1 for t in att_trades if t.get("id") in filled_trade_ids)
    return (matched / len(att_trades)) * 100.0


def _alpaca_all_time_match_pct(trades: list[dict[str, Any]], filled_trade_ids: set[str]) -> float:
    """Share of *all* trades linked to a FILLED Alpaca receipt (the return's population)."""
    if not trades:
        return 100.0
    matched = sum(1 for t in trades if t.get("id") in filled_trade_ids)
    return (matched / len(trades)) * 100.0


def _build_cohort_as_of(
    portfolios_raw: list[dict[str, Any]],
    filled_trade_ids: set[str],
    as_of_date: date,
) -> list[dict[str, Any]]:
    """Slice equity and trades strictly to <= as_of_date so daily audits have zero lookahead."""
    day_iso = as_of_date.isoformat()
    cohort: list[dict[str, Any]] = []
    for entry in portfolios_raw:
        day_trades = [t for t in entry.get("trades") or [] if str(t.get("executed_at") or "")[:10] <= day_iso]
        if not day_trades:
            continue
        day_eq = [(d, v) for d, v in (entry.get("equity_series") or []) if d <= as_of_date]
        if not day_eq:
            continue
        visible_filled = {
            t.get("id")
            for t in day_trades
            if t.get("id") in filled_trade_ids and (not t.get("_filled_at") or str(t.get("_filled_at"))[:10] <= day_iso)
        }
        checked_at = entry.get("auditor_checked_at")
        audit_history = entry.get("audit_history")
        if audit_history is not None:
            visible_audits = [
                item for item in audit_history if item.get("created_at") and str(item["created_at"])[:10] <= day_iso
            ]
            if visible_audits:
                latest_visible = max(visible_audits, key=lambda item: str(item["created_at"]))
                checked_as_of = latest_visible.get("created_at")
                any_open_as_of = any(
                    (
                        str(item.get("status") or "").upper() == "OPEN"
                        if "status" in item
                        else not bool(item.get("passed"))
                    )
                    or (item.get("resolved_at") and str(item["resolved_at"])[:10] > day_iso)
                    for item in visible_audits
                )
                auditor_passed = not any_open_as_of
            else:
                # system_audits only records anomaly rows (and prunes resolved rows after 30d),
                # so zero visible incidents as of day_iso means the portfolio passed audit.
                checked_as_of = None
                auditor_passed = True
        elif checked_at and str(checked_at)[:10] > day_iso:
            checked_as_of = None
            auditor_passed = True
        else:
            checked_as_of = checked_at
            auditor_passed = bool(entry.get("auditor_passed", True))
        last_trade_at = max((str(t.get("executed_at") or "") for t in day_trades), default=None) or None
        cohort.append(
            {
                "portfolio_id": entry["portfolio_id"],
                "equity_series": day_eq,
                "continuous": bool(entry.get("continuous")),
                "total_trades": len(day_trades),
                "last_trade_at": last_trade_at,
                "alpaca_match_pct": _alpaca_match_pct(day_trades, visible_filled),
                "alpaca_all_time_match_pct": _alpaca_all_time_match_pct(day_trades, visible_filled),
                "auditor_passed": auditor_passed,
                "auditor_checked_at": checked_as_of,
            }
        )
    return cohort


def build_daily_trust_history(
    *,
    portfolios_raw: list[dict[str, Any]],
    spy_closes: dict[date, float],
    filled_trade_ids: set[str],
    session_dates: list[date],
) -> list[dict[str, Any]]:
    """Build strictly point-in-time daily trust history across session_dates (zero lookahead)."""
    history_rows: list[dict[str, Any]] = []
    for session_day in sorted(session_dates):
        day_spy = {d: px for d, px in spy_closes.items() if d <= session_day}
        cohort = _build_cohort_as_of(portfolios_raw, filled_trade_ids, session_day)
        if not cohort:
            continue
        evaluated = evaluate_portfolio_cohort(
            portfolios=cohort,
            spy_closes=day_spy,
            as_of_date=session_day,
            include_bootstrap=False,
        )
        history_rows.extend(_to_history_rows(evaluated, session_day))
    return history_rows


def _attestation_fill_metadata(att_rows: list[dict[str, Any]]) -> tuple[set[str], dict[str, str]]:
    filled: set[str] = set()
    filled_at: dict[str, str] = {}
    for row in att_rows:
        tid = row.get("trade_id")
        if not tid or row.get("status") != "FILLED":
            continue
        tid_str = str(tid)
        filled.add(tid_str)
        ts = row.get("filled_at") or row.get("submitted_at") or row.get("refreshed_at")
        if ts and (tid_str not in filled_at or str(ts) > filled_at[tid_str]):
            filled_at[tid_str] = str(ts)
    return filled, filled_at


def _is_continuous_market_ticker(ticker: Any) -> bool:
    """True for 24/7 USD crypto pairs (e.g. BTC/USD) whose books mark outside SPY sessions."""
    return str(ticker or "").strip().upper().endswith("/USD")


def _group_trades_by_portfolio(
    trade_rows: list[dict[str, Any]], filled_at_by_trade: dict[str, str]
) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for raw in trade_rows:
        pid = raw.get("portfolio_id")
        if not pid:
            continue
        trade = dict(raw)
        filled_at = filled_at_by_trade.get(str(trade.get("id")))
        if filled_at:
            trade["_filled_at"] = filled_at
        grouped.setdefault(pid, []).append(trade)
    return grouped


def _audit_history_by_portfolio(audit_rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    history: dict[str, list[dict[str, Any]]] = {}
    for row in audit_rows:
        meta = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
        pid = meta.get("portfolio_id") or row.get("source_id")
        if not pid:
            continue
        status = str(row.get("status") or "").upper()
        history.setdefault(str(pid), []).append(
            {
                "created_at": row.get("created_at"),
                "resolved_at": row.get("resolved_at"),
                "status": status,
                "passed": status != "OPEN",
            }
        )
    return history


def _load_trust_inputs(sb: Any) -> tuple[dict[date, float], list[dict[str, Any]], set[str]]:
    spy_closes = _fetch_spy_closes(sb)
    port_rows = _fetch_all_rows(sb, "portfolios", "id, owner_id, cohort")
    perf_rows = _fetch_all_rows(sb, "portfolio_performance", "portfolio_id, date, total_equity", order_col="date")
    trade_rows = _fetch_all_rows(sb, "trades", "id, portfolio_id, executed_at, ticker")
    att_rows = _fetch_all_rows(
        sb,
        "order_attestations",
        "trade_id, status, kind, filled_at, submitted_at, refreshed_at",
        eq_filters=(("kind", "trade"),),
    )
    audit_rows = _fetch_all_rows(
        sb, "system_audits", "source_id, metadata, status, created_at, resolved_at", order_col="created_at"
    )

    eq_by_port: dict[str, list[tuple[date, float]]] = {}
    for r in perf_rows:
        pid = r.get("portfolio_id")
        if pid and r.get("date") and r.get("total_equity") is not None:
            eq_by_port.setdefault(pid, []).append((date.fromisoformat(str(r["date"])[:10]), float(r["total_equity"])))

    filled_trade_ids, filled_at_by_trade = _attestation_fill_metadata(att_rows)
    trades_by_port = _group_trades_by_portfolio(trade_rows, filled_at_by_trade)
    audit_history_by_port = _audit_history_by_portfolio(audit_rows)

    portfolios_raw: list[dict[str, Any]] = []
    for p in port_rows:
        pid = p.get("id")
        if not pid:
            continue
        owner_id = p.get("owner_id")
        if is_archived_portfolio(owner_id) or str(owner_id or "").strip().lower().startswith("swarm-"):
            continue
        if str(p.get("cohort") or "").strip().lower() == "swarm":
            continue
        p_trades = trades_by_port.get(pid, [])
        if not p_trades:
            continue
        continuous = any(_is_continuous_market_ticker(t.get("ticker")) for t in p_trades)
        audit_history = audit_history_by_port.get(pid, [])
        portfolios_raw.append(
            {
                "portfolio_id": pid,
                "equity_series": eq_by_port.get(pid, []),
                "trades": p_trades,
                "continuous": continuous,
                "auditor_passed": True,
                "auditor_checked_at": None,
                "audit_history": audit_history,
            }
        )
    return spy_closes, portfolios_raw, filled_trade_ids


def _upsert_history_chunks(sb: Any, rows: list[dict[str, Any]], chunk_size: int = 500) -> None:
    for idx in range(0, len(rows), chunk_size):
        sb.table(TRUST_HISTORY_TABLE).upsert(
            rows[idx : idx + chunk_size],
            on_conflict="session_date,portfolio_id",
        ).execute()


def _delete_archived_history(sb: Any) -> None:
    """Drop derived history snapshots for archived owners so a re-archive cannot leave stale ranks."""
    port_rows = _fetch_all_rows(sb, "portfolios", "id, owner_id, cohort")
    archived_ids = [str(p["id"]) for p in port_rows if p.get("id") and is_archived_portfolio(p.get("owner_id"))]
    if archived_ids:
        sb.table(TRUST_HISTORY_TABLE).delete().in_("portfolio_id", archived_ids).execute()


def run_strategy_trust_audit(client: Any | None = None, *, as_of_date: date | None = None) -> list[dict[str, Any]]:
    """Fetch live portfolio histories, compute trust verdicts, and upsert latest + daily history."""
    sb = client or get_db_client()
    target_date = as_of_date or datetime.now(UTC).date()
    spy_closes, portfolios_raw, filled_trade_ids = _load_trust_inputs(sb)

    day_spy = {d: px for d, px in spy_closes.items() if d <= target_date}
    latest_spy_session = max(day_spy.keys(), default=None)
    effective_date = latest_spy_session or target_date
    cohort = _build_cohort_as_of(portfolios_raw, filled_trade_ids, effective_date)

    evaluated = evaluate_portfolio_cohort(portfolios=cohort, spy_closes=day_spy, as_of_date=effective_date)
    if evaluated:
        sb.table(TRUST_TABLE).upsert(evaluated, on_conflict="portfolio_id").execute()
        if latest_spy_session is not None:
            _upsert_history_chunks(sb, _to_history_rows(evaluated, latest_spy_session))
    logger.info("Upserted %d strategy trust audit row(s) for %s", len(evaluated), effective_date.isoformat())
    return evaluated


def backfill_trust_history(client: Any | None = None, *, days: int = 180) -> list[dict[str, Any]]:
    """Backfill strictly point-in-time daily trust snapshots for the latest `days` SPY sessions."""
    if days <= 0:
        return []
    sb = client or get_db_client()
    _delete_archived_history(sb)
    spy_closes, portfolios_raw, filled_trade_ids = _load_trust_inputs(sb)
    all_spy_dates = sorted(spy_closes.keys())
    target_dates = all_spy_dates[-days:]
    if not target_dates:
        return []
    history_rows = build_daily_trust_history(
        portfolios_raw=portfolios_raw,
        spy_closes=spy_closes,
        filled_trade_ids=filled_trade_ids,
        session_dates=target_dates,
    )
    if history_rows:
        _upsert_history_chunks(sb, history_rows)
    logger.info("Backfilled %d trust history row(s) across %d session(s)", len(history_rows), len(target_dates))
    return history_rows
