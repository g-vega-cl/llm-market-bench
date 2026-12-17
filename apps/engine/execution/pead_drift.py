"""Post-Earnings Announcement Drift (PEAD) systematic portfolio execution logic.

Handles:
1. Evaluating holding exits (30 trading days expiration, 5% trailing ATR stop).
2. Sizing and capital allocation for top-decile SUE candidates admitted by Jev.
3. Generating execution rebalance orders with transaction slippage.
"""

from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from core.config import logger
from trading.market_calendar import get_market_calendar, is_us_trading_day

SYS_PEAD_DRIFT_OWNER_ID = "sys-pead-drift"
DEFAULT_MAX_HOLDINGS = 12
DEFAULT_MAX_HOLDING_DAYS = 30
DEFAULT_SLIPPAGE_BPS = 5.0  # 5 bps = 0.05%
DEFAULT_TRAILING_STOP_PCT = 5.0

ET = ZoneInfo("America/New_York")
PEAD_REBALANCE_START_MINUTES = 9 * 60 + 35  # 09:35 ET
PEAD_REBALANCE_END_MINUTES = 10 * 60 + 35  # 10:35 ET (inclusive minute)


def pead_rebalance_window_open(now_et: datetime) -> bool:
    """True inside the 09:35-10:35 ET morning rebalance window of a trading day.

    Both callers (the daemon hook and the earnings-alpha pipeline) share this
    gate so a GitHub schedule that fires hours late cannot rebalance after the
    close. The session comes from the exchange calendar, which also covers
    holidays and early closes; no session means a skip.
    """
    now_et = now_et.replace(tzinfo=ET) if now_et.tzinfo is None else now_et.astimezone(ET)

    session = get_market_calendar().session_for(now_et.date())
    if session is None:
        return False
    open_at, close_at = session
    if not open_at <= now_et <= close_at:
        return False
    minute_of_day = now_et.hour * 60 + now_et.minute
    return PEAD_REBALANCE_START_MINUTES <= minute_of_day <= PEAD_REBALANCE_END_MINUTES


def trading_days_between(opened: date, today: date) -> int:
    """US sessions elapsed after ``opened`` through ``today`` (the entry day counts as 0).

    The 30-day horizon is documented in trading days, so weekends and exchange
    holidays do not consume it. ``is_us_trading_day`` is the offline session gate.
    """
    if today <= opened:
        return 0
    sessions = 0
    day = opened
    while day < today:
        day += timedelta(days=1)
        if is_us_trading_day(day):
            sessions += 1
    return sessions


def evaluate_holding_exit(
    holding_info: dict[str, Any],
    current_price: float,
    max_holding_days: int = DEFAULT_MAX_HOLDING_DAYS,
    trailing_stop_pct: float = DEFAULT_TRAILING_STOP_PCT,
) -> tuple[bool, str]:
    """Evaluate whether an existing long or short PEAD holding should be exited.

    Exit Triggers:
    1. Maximum holding horizon exceeded (empirical drift window expiration).
    2. Trailing stop triggered (drawdown from peak for LONG, or bounce from trough for SHORT).
    """
    side = str(holding_info.get("side") or "LONG").upper()
    holding_days = int(holding_info.get("holding_days", 0))
    if holding_days > max_holding_days:
        return True, f"Holding horizon expired ({holding_days}d > {max_holding_days}d)"

    if side == "SHORT":
        trough_price = float(holding_info.get("trough_price", 0.0) or holding_info.get("entry_price", 0.0))
        if current_price > 0 and (trough_price <= 0 or current_price < trough_price):
            trough_price = current_price
        if trough_price > 0 and current_price > 0:
            adverse_pct = ((current_price - trough_price) / trough_price) * 100.0
            if adverse_pct >= trailing_stop_pct:
                return True, f"Trailing short stop triggered (+{adverse_pct:.1f}% from trough ${trough_price:.2f})"
    else:
        peak_price = float(holding_info.get("peak_price", 0.0) or holding_info.get("entry_price", 0.0))
        if current_price > peak_price:
            peak_price = current_price

        if peak_price > 0 and current_price > 0:
            drawdown_pct = ((peak_price - current_price) / peak_price) * 100.0
            if drawdown_pct >= trailing_stop_pct:
                return True, f"Trailing stop triggered (-{drawdown_pct:.1f}% from peak ${peak_price:.2f})"

    return False, "Holding criteria healthy"


def compute_pead_rebalance_orders(
    current_holdings: list[dict[str, Any]],
    holding_evaluations: dict[str, dict[str, Any]],
    qualified_candidates: list[dict[str, Any]],
    available_cash: float,
    max_holdings: int = DEFAULT_MAX_HOLDINGS,
    slippage_bps: float = DEFAULT_SLIPPAGE_BPS,
) -> dict[str, Any]:
    """Computes exits (SELL/COVER) and entries (BUY/SHORT) for the PEAD portfolio."""
    slip_factor = slippage_bps / 10000.0
    sales: list[dict[str, Any]] = []
    covers: list[dict[str, Any]] = []
    retained: list[dict[str, Any]] = []
    freed_cash = 0.0
    freed_short_capital = 0.0

    # 1. Process exits for holdings marked for liquidation
    for h in current_holdings:
        ticker = h["ticker"]
        side = str(h.get("side") or "LONG").upper()
        eval_res = holding_evaluations.get(ticker, {})
        if eval_res.get("should_exit", False):
            shares = int(h.get("shares", 0))
            raw_price = float(h.get("current_price", 0.0) or h.get("cost_basis", 0.0))
            entry_price = float(h.get("entry_price", 0.0) or h.get("cost_basis", 0.0))
            reason_str = eval_res.get("reason", "Exit rule satisfied")
            if side == "SHORT":
                exec_price = raw_price * (1.0 + slip_factor)
                realized_pnl = (entry_price - exec_price) * shares
                freed_short_capital += entry_price * shares + realized_pnl
                covers.append(
                    {
                        "ticker": ticker,
                        "shares": shares,
                        "execution_price": exec_price,
                        "realized_pnl": realized_pnl,
                        "reason": reason_str,
                        "trade_id": h.get("trade_id"),
                    }
                )
            else:
                exec_price = raw_price * (1.0 - slip_factor)
                proceeds = shares * exec_price
                freed_cash += proceeds
                sales.append(
                    {
                        "ticker": ticker,
                        "shares": shares,
                        "execution_price": exec_price,
                        "proceeds": proceeds,
                        "reason": reason_str,
                    }
                )
        else:
            retained.append(h)

    # 2. Determine open slots and candidate selection
    open_slots = max(0, max_holdings - len(retained))
    retained_tickers = {h["ticker"].upper() for h in retained}

    eligible_candidates = [c for c in qualified_candidates if c.get("ticker", "").upper() not in retained_tickers]
    # Rank by |SUE| descending so strongest positive and negative surprises share slots fairly.
    eligible_candidates.sort(key=lambda c: abs(float(c.get("sue_score", 0.0))), reverse=True)
    selected_entries = eligible_candidates[:open_slots]

    buys: list[dict[str, Any]] = []
    shorts: list[dict[str, Any]] = []
    total_deployable_cash = max(0.0, available_cash + freed_cash + freed_short_capital)
    remaining_cash = total_deployable_cash

    if selected_entries and total_deployable_cash > 0:
        alloc_per_entry = total_deployable_cash / len(selected_entries)
        for cand in selected_entries:
            ticker = cand["ticker"].upper()
            signal = str(cand.get("signal") or "BUY").upper()
            raw_price = float(cand.get("price", 0.0))
            if raw_price <= 0:
                continue

            if signal == "SHORT":
                exec_price = raw_price * (1.0 - slip_factor)
                shares = int(alloc_per_entry // exec_price)
                if shares <= 0:
                    continue
                cost = shares * exec_price
                remaining_cash -= cost
                shorts.append(
                    {
                        "ticker": ticker,
                        "shares": shares,
                        "execution_price": exec_price,
                        "total_cost": cost,
                        "sue_score": cand.get("sue_score"),
                        "jev_confidence": cand.get("jev_confidence"),
                    }
                )
            else:
                exec_price = raw_price * (1.0 + slip_factor)
                shares = int(alloc_per_entry // exec_price)
                if shares <= 0:
                    continue

                cost = shares * exec_price
                remaining_cash -= cost
                buys.append(
                    {
                        "ticker": ticker,
                        "shares": shares,
                        "execution_price": exec_price,
                        "total_cost": cost,
                        "sue_score": cand.get("sue_score"),
                        "jev_confidence": cand.get("jev_confidence"),
                    }
                )

    logger.info(
        f"Computed PEAD rebalance: {len(sales)} sales (freed ${freed_cash:,.2f}), "
        f"{len(covers)} covers, {len(retained)} retained, {len(buys)} buys, {len(shorts)} shorts "
        f"(cash remaining: ${remaining_cash:,.2f})"
    )

    return {
        "sales": sales,
        "covers": covers,
        "retained": retained,
        "buys": buys,
        "shorts": shorts,
        "freed_cash": freed_cash,
        "remaining_cash": remaining_cash,
    }
