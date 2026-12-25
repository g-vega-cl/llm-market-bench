"""Allocation books: mechanical long-only ETF portfolios on one target-weight rebalancer.

Three books from the empirical-strategies audit (specs/allocation-books/SPEC.md):
1. sys-trend-tsm: cross-asset time-series momentum (Moskowitz/Ooi/Pedersen 2012), holding an asset
   only while its 12-month return beats T-bills, sized by inverse volatility (Kim/Tse/Wald 2016).
2. sys-sector-mom-volscaled: 12-1 month sector momentum (Jegadeesh/Titman 1993), top 3, scaled to a
   volatility target (Barroso/Santa-Clara 2015). A/B control for sys-sector-naive-momentum.
3. sys-factor-core: VT/AVGE/IEF passive control rebalanced on 5/25 drift bands.

Everything here is pure: callers pass ascending, date-aligned closes and fresh prices.
"""

import math
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from execution.system_portfolios import MECHANICAL_SECTOR_UNIVERSE

SYS_TREND_TSM_OWNER_ID = "sys-trend-tsm"
SYS_SECTOR_MOM_VOLSCALED_OWNER_ID = "sys-sector-mom-volscaled"
SYS_FACTOR_CORE_OWNER_ID = "sys-factor-core"
ALLOCATION_BOOK_OWNER_IDS = (SYS_TREND_TSM_OWNER_ID, SYS_SECTOR_MOM_VOLSCALED_OWNER_ID, SYS_FACTOR_CORE_OWNER_ID)

CASH_TICKER = "SGOV"
TSM_UNIVERSE = ("SPY", "EFA", "EEM", "IEF", "TLT", "GLD", "PDBC")
SECTOR_UNIVERSE = tuple(MECHANICAL_SECTOR_UNIVERSE)
FACTOR_CORE_TARGETS = {"VT": 0.60, "AVGE": 0.20, "IEF": 0.20}

TRADING_DAYS = 252
TSM_LOOKBACK = 252
TSM_VOL_WINDOW = 63
TSM_TARGET_VOL = 0.10
SECTOR_LOOKBACK = 231  # t-252 .. t-21
SECTOR_SKIP = 21
SECTOR_TOP_N = 3
SECTOR_VOL_WINDOW = 126
SECTOR_TARGET_VOL = 0.12
VOL_FLOOR = 0.01
BAND_ABSOLUTE = 0.05
BAND_RELATIVE = 0.25
DEFAULT_SLIPPAGE_BPS = 5.0
MIN_TRADE_FRACTION = 0.005
HISTORY_POINTS_REQUIRED = TSM_LOOKBACK + 1


def trailing_return(closes: list[float], lookback: int, skip: int = 0) -> float | None:
    """Return from close[-1-skip-lookback] to close[-1-skip]; None when history is too short."""
    if len(closes) < lookback + skip + 1:
        return None
    start, end = closes[-1 - skip - lookback], closes[-1 - skip]
    if start <= 0:
        return None
    return end / start - 1.0


def _log_returns(closes: list[float]) -> list[float]:
    return [math.log(b / a) for a, b in zip(closes, closes[1:], strict=False)]


def _annualized_std(returns: list[float]) -> float | None:
    if len(returns) < 2:
        return None
    mean = sum(returns) / len(returns)
    var = sum((r - mean) ** 2 for r in returns) / (len(returns) - 1)
    return math.sqrt(var) * math.sqrt(TRADING_DAYS)


def annualized_vol(closes: list[float], window: int) -> float | None:
    """Sample std of the last `window` daily log returns, annualized; None when history is too short."""
    if len(closes) < window + 1:
        return None
    return _annualized_std(_log_returns(closes[-(window + 1) :]))


def _with_cash_remainder(risky: dict[str, float]) -> dict[str, float]:
    gross = sum(risky.values())
    if gross > 1.0:
        risky = {t: w / gross for t, w in risky.items()}
        gross = 1.0
    return {**risky, CASH_TICKER: max(0.0, 1.0 - gross)}


def tsm_weights(closes_by_ticker: dict[str, list[float]], cash_closes: list[float]) -> dict[str, float] | None:
    """Long-or-cash trend weights; None when any asset or the cash proxy lacks history."""
    cash_ret = trailing_return(cash_closes, TSM_LOOKBACK)
    if cash_ret is None:
        return None
    risky: dict[str, float] = {}
    per_asset_budget = TSM_TARGET_VOL / len(TSM_UNIVERSE)
    for ticker in TSM_UNIVERSE:
        closes = closes_by_ticker.get(ticker) or []
        ret = trailing_return(closes, TSM_LOOKBACK)
        vol = annualized_vol(closes, TSM_VOL_WINDOW)
        if ret is None or vol is None:
            return None
        if ret > cash_ret:
            risky[ticker] = per_asset_budget / max(vol, VOL_FLOOR)
    return _with_cash_remainder(risky)


def sector_momentum_weights(closes_by_ticker: dict[str, list[float]]) -> dict[str, float] | None:
    """Top-3 12-1 momentum sectors, equal weight, scaled to the basket volatility target.

    Returns None if fewer than SECTOR_TOP_N tickers are given or any ticker lacks history.
    """
    if len(closes_by_ticker) < SECTOR_TOP_N:
        return None
    ranked: list[tuple[float, str]] = []
    for ticker, closes in closes_by_ticker.items():
        ret = trailing_return(closes, SECTOR_LOOKBACK, skip=SECTOR_SKIP)
        if ret is None:
            return None
        ranked.append((ret, ticker))
    ranked.sort(key=lambda item: (-item[0], item[1]))
    winners = [ticker for _, ticker in ranked[:SECTOR_TOP_N]]

    per_ticker = [_log_returns(closes_by_ticker[t][-(SECTOR_VOL_WINDOW + 1) :]) for t in winners]
    if any(len(r) < SECTOR_VOL_WINDOW for r in per_ticker):
        return None
    basket = [sum(day) / len(day) for day in zip(*per_ticker, strict=True)]
    basket_vol = _annualized_std(basket)
    if basket_vol is None:
        return None
    scale = min(1.0, SECTOR_TARGET_VOL / max(basket_vol, VOL_FLOOR))
    return _with_cash_remainder({t: scale / SECTOR_TOP_N for t in winners})


def factor_core_needs_rebalance(weights: dict[str, float], targets: dict[str, float]) -> bool:
    """5/25 bands: rebalance when any sleeve drifts > 5pp absolute or > 25% relative to target."""
    for ticker, target in targets.items():
        drift = abs(weights.get(ticker, 0.0) - target)
        if drift > BAND_ABSOLUTE or (target > 0 and drift / target > BAND_RELATIVE):
            return True
    return False


def current_weights(positions: dict[str, int], prices: dict[str, float], cash: float) -> dict[str, float]:
    """Position weights over total equity (cash counts in the denominator, not as a key)."""
    values = {t: q * prices[t] for t, q in positions.items() if q > 0}
    equity = cash + sum(values.values())
    if equity <= 0:
        return {}
    return {t: v / equity for t, v in values.items()}


def compute_rebalance_orders(
    positions: dict[str, int],
    prices: dict[str, float],
    cash: float,
    targets: dict[str, float],
    slippage_bps: float = DEFAULT_SLIPPAGE_BPS,
    min_trade_fraction: float = MIN_TRADE_FRACTION,
) -> dict[str, Any]:
    """Diff holdings against target weights: sells first, then buys funded from cash, cash sleeve last."""
    tickers = sorted({t for t, q in positions.items() if q > 0} | {t for t, w in targets.items() if w > 0})
    missing = [t for t in tickers if float(prices.get(t) or 0.0) <= 0.0]
    if missing:
        raise ValueError(f"No positive price for {missing}")

    slip = slippage_bps / 10_000.0
    equity = cash + sum(q * prices[t] for t, q in positions.items() if q > 0)
    if equity <= 0:
        return {"sales": [], "buys": [], "equity": equity, "remaining_cash": cash}
    min_value = equity * min_trade_fraction
    sales: list[dict[str, Any]] = []
    wanted: list[tuple[str, int]] = []
    for ticker in tickers:
        price = prices[ticker]
        target_qty = int(targets.get(ticker, 0.0) * equity // price)
        delta = target_qty - int(positions.get(ticker, 0))
        if delta == 0 or (target_qty > 0 and abs(delta) * price < min_value):
            continue
        if delta < 0:
            exec_price = price * (1.0 - slip)
            sales.append({"ticker": ticker, "shares": -delta, "execution_price": exec_price, "target_qty": target_qty})
        else:
            wanted.append((ticker, delta))

    available = cash + sum(s["shares"] * s["execution_price"] for s in sales)
    wanted.sort(key=lambda item: (item[0] == CASH_TICKER, -item[1] * prices[item[0]]))
    buys: list[dict[str, Any]] = []
    for ticker, delta in wanted:
        exec_price = prices[ticker] * (1.0 + slip)
        shares = min(delta, int(available // exec_price))
        if shares <= 0:
            continue
        available -= shares * exec_price
        buys.append({"ticker": ticker, "shares": shares, "execution_price": exec_price})
    return {"sales": sales, "buys": buys, "equity": equity, "remaining_cash": available}


def monthly_decision_id(owner_id: str, day: date) -> str:
    """Deterministic per-owner, per-month UUID stamped on every rebalance trade (idempotency key)."""
    return str(uuid5(NAMESPACE_URL, f"allocation-books:{owner_id}:{day:%Y-%m}"))


def is_first_session_of_month(day: date, is_trading_day: Callable[[date], bool]) -> bool:
    """True when `day` trades and no earlier day of the same month did."""
    if not is_trading_day(day):
        return False
    probe = day.replace(day=1)
    while probe < day:
        if is_trading_day(probe):
            return False
        probe += timedelta(days=1)
    return True
