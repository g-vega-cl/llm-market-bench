"""Isolated Holm/BH shadow-trust audit for the Auto-Go Research Swarm cohort.

Reuses the exact statistical primitives from `audit.strategy_trust` on a completely
separate `cohort = 'swarm'` population so 30 swarm trials never inflate the
multiple-testing penalty on the 32 public benchmark portfolios, and evaluates
graduation eligibility without an Alpaca mirroring requirement.
"""

from __future__ import annotations

import math
from datetime import UTC, date, datetime
from typing import Any

import numpy as np

from audit.strategy_trust import (
    MIN_LIVE_DAYS_FOR_VERDICT,
    MIN_LIVE_TRADES_FOR_VERDICT,
    PROMOTE_P_THRESHOLD,
    TRADING_DAYS_PER_YEAR,
    Z_POWER_80_ALPHA_05,
    _fetch_all_rows,
    _fetch_spy_closes,
    _newey_west_mean_se,
    adjust_p_values,
    always_valid_seq_p,
    compute_active_returns,
    compute_capm_hac,
    compute_max_drawdown_pct,
    detect_cusum_decay,
    moving_block_bootstrap_p,
    one_sided_normal_p,
)
from core.config import logger
from core.db import get_db_client
from core.time_utils import EASTERN_TZ
from swarm.roster import SWARM_COHORT, SwarmLifecycleState

SWARM_TRUST_TABLE = "swarm_trust_audits"
SWARM_VERDICT_TIER = {
    "GRADUATE CANDIDATE": 0,
    "COLLECTING DATA": 1,
    "NO EDGE": 2,
    "DECAYING": 3,
}


def classify_swarm_verdict(
    *,
    live_days: int,
    total_trades: int,
    is_decaying: bool,
    excess_return_pct: float,
    capm_alpha_annualized: float,
    p_seq: float,
    q_bh: float,
) -> tuple[str, str]:
    """Classify a shadow swarm portfolio without an Alpaca receipt bar."""
    if live_days < MIN_LIVE_DAYS_FOR_VERDICT or total_trades < MIN_LIVE_TRADES_FOR_VERDICT:
        return (
            "COLLECTING DATA",
            f"Need {MIN_LIVE_DAYS_FOR_VERDICT} live days and {MIN_LIVE_TRADES_FOR_VERDICT} trades "
            f"(have {live_days}d, {total_trades} trades).",
        )
    if is_decaying:
        return "DECAYING", "CUSUM decay detected after prior outperformance."
    if (
        excess_return_pct > 0
        and capm_alpha_annualized > 0
        and p_seq <= PROMOTE_P_THRESHOLD
        and q_bh <= PROMOTE_P_THRESHOLD
    ):
        return (
            "GRADUATE CANDIDATE",
            "Clears 60+ live days, positive CAPM alpha, always-valid p_seq, and isolated swarm Holm/BH FDR bar.",
        )
    return "NO EDGE", "Does not yet beat SPY past isolated swarm multiple-testing bars."


def evaluate_swarm_cohort(
    *,
    portfolios: list[dict[str, Any]],
    spy_closes: dict[date, float],
    as_of_date: date,
    include_bootstrap: bool = True,
) -> list[dict[str, Any]]:
    """Compute isolated Holm/BH significance and graduation verdicts strictly over swarm books."""
    if not portfolios:
        return []

    raw_rows: list[dict[str, Any]] = []
    for entry in portfolios:
        eq_series = entry.get("equity_series") or []
        aligned = compute_active_returns(eq_series, spy_closes)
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

        raw_rows.append(
            {
                "portfolio_id": entry["portfolio_id"],
                "owner_id": entry["owner_id"],
                "as_of_date": as_of_date.isoformat(),
                "live_days": live_days,
                "days_needed": days_needed,
                "total_trades": int(entry.get("total_trades") or 0),
                "last_trade_at": entry.get("last_trade_at"),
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
            }
        )

    q_bh, p_holm = adjust_p_values([r["p_hac"] for r in raw_rows])
    computed_at = datetime.now(UTC).isoformat()
    cohort_size = len(raw_rows)

    evaluated: list[dict[str, Any]] = []
    for idx, row in enumerate(raw_rows):
        verdict, reason = classify_swarm_verdict(
            live_days=row["live_days"],
            total_trades=row["total_trades"],
            is_decaying=row["is_decaying"],
            excess_return_pct=row["excess_return_pct"],
            capm_alpha_annualized=row["capm_alpha_annualized"],
            p_seq=row["p_seq"],
            q_bh=q_bh[idx],
        )
        evaluated.append(
            {
                **row,
                "computed_at": computed_at,
                "verdict": verdict,
                "verdict_reason": reason,
                "q_bh": round(q_bh[idx], 6),
                "p_holm": round(p_holm[idx], 6),
                "cohort_size": cohort_size,
            }
        )

    ordered = sorted(
        evaluated,
        key=lambda r: (
            SWARM_VERDICT_TIER.get(r["verdict"], 9),
            r["p_seq"],
            -r["excess_return_pct"],
            -r["live_days"],
            str(r["owner_id"]),
        ),
    )
    return [{**row, "trust_rank": idx + 1} for idx, row in enumerate(ordered)]


def _parse_iso_date_safe(raw: Any) -> date | None:
    text = str(raw or "")[:10]
    if len(text) != 10:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _build_swarm_entries(
    swarm_portfolios: list[dict[str, Any]],
    epoch_start_by_owner: dict[str, date],
    perf_rows: list[dict[str, Any]],
    trade_rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Slice each swarm book's equity curve and trade list strictly to its current epoch."""
    swarm_pids = {str(p["id"]) for p in swarm_portfolios if p.get("id")}
    eq_by_pid: dict[str, list[tuple[date, float]]] = {}
    for row in perf_rows:
        pid = str(row.get("portfolio_id") or "")
        if pid not in swarm_pids or row.get("total_equity") is None:
            continue
        d = _parse_iso_date_safe(row.get("date"))
        if d is not None:
            eq_by_pid.setdefault(pid, []).append((d, float(row["total_equity"])))

    trades_by_pid: dict[str, list[dict[str, Any]]] = {}
    for row in trade_rows:
        pid = str(row.get("portfolio_id") or "")
        if pid in swarm_pids:
            trades_by_pid.setdefault(pid, []).append(row)

    entries: list[dict[str, Any]] = []
    for p in swarm_portfolios:
        pid = str(p["id"])
        owner_id = str(p["owner_id"])
        epoch_start = epoch_start_by_owner.get(owner_id)

        eq_series = [(d, v) for d, v in eq_by_pid.get(pid, []) if epoch_start is None or d >= epoch_start]
        trades = [
            t
            for t in trades_by_pid.get(pid, [])
            if epoch_start is None or ((_parse_iso_date_safe(t.get("executed_at")) or date.min) >= epoch_start)
        ]
        last_trade = max((str(t.get("executed_at") or "") for t in trades), default=None) or None
        entries.append(
            {
                "portfolio_id": pid,
                "owner_id": owner_id,
                "equity_series": eq_series,
                "total_trades": len(trades),
                "last_trade_at": last_trade,
            }
        )
    return entries


def run_swarm_trust_audit(*, dry_run: bool = False, as_of: date | None = None) -> list[dict[str, Any]]:
    """Load all `cohort='swarm'` books scoped to current epoch, compute isolated verdicts, and upsert."""
    sb = get_db_client()
    as_of_date = as_of or datetime.now(EASTERN_TZ).date()

    swarm_portfolios = _fetch_all_rows(sb, "portfolios", "id, owner_id", eq_filters=(("cohort", SWARM_COHORT),))
    if not swarm_portfolios:
        logger.info("No swarm portfolios found for shadow trust audit.")
        return []

    slot_rows = _fetch_all_rows(sb, "swarm_slots", "owner_id, epoch_started_at")
    epoch_start_by_owner: dict[str, date] = {}
    for sr in slot_rows:
        owner = str(sr.get("owner_id") or "")
        parsed = _parse_iso_date_safe(sr.get("epoch_started_at"))
        if owner and parsed is not None:
            epoch_start_by_owner[owner] = parsed

    spy_closes = _fetch_spy_closes(sb)
    perf_rows = _fetch_all_rows(sb, "portfolio_performance", "portfolio_id, date, total_equity", order_col="date")
    trade_rows = _fetch_all_rows(sb, "trades", "id, portfolio_id, executed_at")

    entries = _build_swarm_entries(swarm_portfolios, epoch_start_by_owner, perf_rows, trade_rows)
    audited = evaluate_swarm_cohort(portfolios=entries, spy_closes=spy_closes, as_of_date=as_of_date)
    if dry_run or not audited:
        return audited

    sb.table(SWARM_TRUST_TABLE).upsert(audited, on_conflict="portfolio_id").execute()

    # Flag eligible exploratory slots as GRADUATE CANDIDATE (manual approval required to promote),
    # and demote back to ACTIVE if a subsequent audit flips the verdict to DECAYING or NO EDGE.
    for row in audited:
        if row["verdict"] == "GRADUATE CANDIDATE":
            sb.table("swarm_slots").update({"lifecycle_state": SwarmLifecycleState.GRADUATE_CANDIDATE.value}).eq(
                "owner_id", row["owner_id"]
            ).eq("role", "exploratory").execute()
        elif row["verdict"] in ("DECAYING", "NO EDGE"):
            sb.table("swarm_slots").update({"lifecycle_state": SwarmLifecycleState.ACTIVE.value}).eq(
                "owner_id", row["owner_id"]
            ).eq("role", "exploratory").eq("lifecycle_state", SwarmLifecycleState.GRADUATE_CANDIDATE.value).execute()

    logger.info("Swarm shadow trust audit updated %d books.", len(audited))
    return audited
