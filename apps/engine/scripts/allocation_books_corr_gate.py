"""Read-only 12-month correlation gate for the three allocation books vs live lanes.

Simulates daily returns for sys-trend-tsm, sys-sector-mom-volscaled, and sys-factor-core
without look-ahead (monthly rebalance on the first trading date of each month using closes
up to t-1), then reports Pearson rho against every active lane's portfolio_performance series.

Flags any book with rho > 0.80 against an existing lane (minimum 20 overlapping days).
"""

import asyncio
import math
import os
import sys
from datetime import UTC, datetime
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.config import is_archived_portfolio, logger
from core.db import get_db_client
from execution.allocation_books import (
    ALLOCATION_BOOK_OWNER_IDS,
    CASH_TICKER,
    FACTOR_CORE_TARGETS,
    SECTOR_UNIVERSE,
    SYS_FACTOR_CORE_OWNER_ID,
    SYS_SECTOR_MOM_VOLSCALED_OWNER_ID,
    SYS_TREND_TSM_OWNER_ID,
    TSM_UNIVERSE,
    factor_core_needs_rebalance,
    sector_momentum_weights,
    tsm_weights,
)
from execution.market_data import MarketDataManager

HISTORY_DAYS = 820  # ~252 warmup + ~252 backtest trading days (+ holiday buffer)
MIN_OVERLAP_DAYS = 20
MAX_ALLOWED_RHO = 0.80
BACKTEST_DAYS = 252


def _series_by_date(rows: list[dict[str, Any]]) -> dict[str, float]:
    out: dict[str, float] = {}
    for row in rows:
        day = str(row.get("fetched_at") or row.get("date") or "")[:10]
        if len(day) != 10:
            continue
        raw = row.get("close") if row.get("close") is not None else row.get("price")
        try:
            px = float(raw) if raw is not None else 0.0
        except (TypeError, ValueError):
            continue
        if px > 0:
            out[day] = px
    return out


def _pearson(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) < MIN_OVERLAP_DAYS or len(xs) != len(ys):
        return None
    mx = sum(xs) / len(xs)
    my = sum(ys) / len(ys)
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True))
    dx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    dy = math.sqrt(sum((y - my) ** 2 for y in ys))
    if dx == 0 or dy == 0:
        return None
    return num / (dx * dy)


def _daily_returns_from_equity(dates: list[str], equity: list[float]) -> dict[str, float]:
    rets: dict[str, float] = {}
    for i in range(1, len(dates)):
        if equity[i - 1] > 0:
            rets[dates[i]] = equity[i] / equity[i - 1] - 1.0
    return rets


def _simulate_book(
    owner_id: str,
    dates: list[str],
    closes: dict[str, list[float]],
    start_idx: int,
) -> dict[str, float]:
    """Simulate normalized daily equity (no look-ahead) and return {date: daily_ret}."""
    eq = 1.0
    weights: dict[str, float] = {}
    sim_dates = [dates[start_idx]]
    sim_eq = [eq]
    prev_month: str | None = None

    for i in range(start_idx + 1, len(dates)):
        # Advance portfolio using held weights from i-1 -> i.
        day_ret = 0.0
        for ticker, w in weights.items():
            prev_p = closes[ticker][i - 1]
            cur_p = closes[ticker][i]
            if prev_p > 0:
                day_ret += w * (cur_p / prev_p - 1.0)
        eq *= 1.0 + day_ret
        sim_dates.append(dates[i])
        sim_eq.append(eq)

        # Drift weights at close of i before deciding rebalance for next day.
        if day_ret > -1.0 and weights:
            weights = {
                t: w * (closes[t][i] / closes[t][i - 1]) / (1.0 + day_ret)
                for t, w in weights.items()
                if closes[t][i - 1] > 0
            }

        cur_month = dates[i][:7]
        if owner_id == SYS_FACTOR_CORE_OWNER_ID:
            if not weights or factor_core_needs_rebalance(weights, FACTOR_CORE_TARGETS):
                weights = dict(FACTOR_CORE_TARGETS)
        elif cur_month != prev_month:
            # Monthly rebalance using closes strictly up to index i (applies from i -> i+1).
            if owner_id == SYS_TREND_TSM_OWNER_ID:
                hist = {t: closes[t][: i + 1] for t in TSM_UNIVERSE}
                new_w = tsm_weights(hist, closes[CASH_TICKER][: i + 1])
            elif owner_id == SYS_SECTOR_MOM_VOLSCALED_OWNER_ID:
                hist = {t: closes[t][: i + 1] for t in SECTOR_UNIVERSE}
                new_w = sector_momentum_weights(hist)
            else:
                new_w = None
            if new_w is not None:
                weights = new_w
            prev_month = cur_month

    return _daily_returns_from_equity(sim_dates, sim_eq)


def _load_live_returns(db: Any) -> dict[str, dict[str, float]]:
    p_res = db.table("portfolios").select("id, owner_id").execute()
    owners_by_id = {
        str(row["id"]): str(row["owner_id"])
        for row in (p_res.data or [])
        if row.get("owner_id")
        and not is_archived_portfolio(row["owner_id"])
        and row["owner_id"] not in ALLOCATION_BOOK_OWNER_IDS
    }
    if not owners_by_id:
        return {}

    perf_by_pid: dict[str, list[tuple[str, float]]] = {}
    offset = 0
    page = 1000
    while True:
        res = (
            db.table("portfolio_performance")
            .select("portfolio_id, date, total_equity")
            .order("date")
            .order("portfolio_id")
            .range(offset, offset + page - 1)
            .execute()
        )
        rows = res.data or []
        for row in rows:
            pid = str(row.get("portfolio_id") or "")
            if pid not in owners_by_id:
                continue
            eq = float(row.get("total_equity") or 0.0)
            day = str(row.get("date") or "")[:10]
            if len(day) == 10 and eq > 0:
                perf_by_pid.setdefault(pid, []).append((day, eq))
        if len(rows) < page:
            break
        offset += page

    returns_by_owner: dict[str, dict[str, float]] = {}
    for pid, series in perf_by_pid.items():
        dedup: dict[str, float] = {}
        for day, eq in series:
            dedup[day] = eq
        days = sorted(dedup)
        eqs = [dedup[d] for d in days]
        returns_by_owner[owners_by_id[pid]] = _daily_returns_from_equity(days, eqs)
    return returns_by_owner


async def run_corr_gate() -> int:
    mdm = MarketDataManager()
    all_tickers = sorted(set(TSM_UNIVERSE) | set(SECTOR_UNIVERSE) | set(FACTOR_CORE_TARGETS) | {CASH_TICKER})
    by_ticker: dict[str, dict[str, float]] = {}
    for ticker in all_tickers:
        rows = await mdm.get_history(ticker, days=HISTORY_DAYS)
        by_ticker[ticker] = _series_by_date(rows or [])
        if len(by_ticker[ticker]) < 260:
            logger.error("Insufficient history for %s: %d rows", ticker, len(by_ticker[ticker]))
            return 2

    common_dates = sorted(set.intersection(*(set(m.keys()) for m in by_ticker.values())))
    if len(common_dates) < 270:
        logger.error("Too few common dates across universe: %d", len(common_dates))
        return 2
    aligned = {t: [by_ticker[t][d] for d in common_dates] for t in all_tickers}
    start_idx = max(253, len(common_dates) - BACKTEST_DAYS - 1)

    sim_returns = {
        owner_id: _simulate_book(owner_id, common_dates, aligned, start_idx) for owner_id in ALLOCATION_BOOK_OWNER_IDS
    }
    print(
        f"Backtest window: {common_dates[start_idx]} -> {common_dates[-1]} ({len(common_dates) - start_idx - 1} days)"
    )

    db = get_db_client()
    live_returns = _load_live_returns(db)
    print(f"Loaded {len(live_returns)} active live lanes from portfolio_performance")

    failed = False
    for book_id in ALLOCATION_BOOK_OWNER_IDS:
        b_ret = sim_returns[book_id]
        corrs: list[tuple[float, int, str]] = []
        for live_id, l_ret in live_returns.items():
            overlap = sorted(set(b_ret) & set(l_ret))
            rho = _pearson([b_ret[d] for d in overlap], [l_ret[d] for d in overlap])
            if rho is not None:
                corrs.append((rho, len(overlap), live_id))
        corrs.sort(key=lambda item: item[0], reverse=True)
        print(f"\n== {book_id} (compared against {len(corrs)} lanes with >= {MIN_OVERLAP_DAYS}d overlap) ==")
        for rho, n, live_id in corrs[:5]:
            flag = " [FAIL > 0.80]" if rho > MAX_ALLOWED_RHO else ""
            print(f"  rho={rho:+.3f}  n={n:3d}  {live_id}{flag}")
            if rho > MAX_ALLOWED_RHO:
                failed = True

    # Also report pairwise correlations among the 3 new books themselves.
    print("\n== Pairwise correlations among new books ==")
    for i, a in enumerate(ALLOCATION_BOOK_OWNER_IDS):
        for b in ALLOCATION_BOOK_OWNER_IDS[i + 1 :]:
            overlap = sorted(set(sim_returns[a]) & set(sim_returns[b]))
            rho = _pearson([sim_returns[a][d] for d in overlap], [sim_returns[b][d] for d in overlap])
            if rho is not None:
                print(f"  {a} vs {b}: rho={rho:+.3f} (n={len(overlap)})")

    print(f"\nCorrelation gate ({datetime.now(UTC):%Y-%m-%d}): {'FAIL' if failed else 'PASS'}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run_corr_gate()))
