"""Contrarian Options Sentiment Fader systematic portfolio execution logic.

Trades mean-reversion on extreme options market sentiment:
1. Signal: Fades retail crowd panic when Put/Call volume ratio >= 1.30 on liquid index ETFs (SPY, QQQ).
2. Exit: Takes profit on extreme call complacency (Put/Call <= 0.60), cuts loss on 1.5% adverse move,
   or liquidates at max 3-day holding horizon.
3. Sizing & Friction: Equal-weighted allocation across qualified candidates with 1 bps slippage.
"""

from typing import Any

from core.config import logger

SYS_SENTIMENT_FADER_OWNER_ID = "sys-sentiment-fader"
DEFAULT_SENTIMENT_UNIVERSE = ["SPY", "QQQ"]
DEFAULT_PANIC_THRESHOLD_PC = 1.30
DEFAULT_EUPHORIA_THRESHOLD_PC = 0.60
DEFAULT_FADER_STOP_LOSS_PCT = 1.5  # 1.5% adverse stop loss
DEFAULT_FADER_MAX_HOLDING_DAYS = 3  # 3-day max swing horizon
DEFAULT_FADER_SLIPPAGE_BPS = 1.0  # 1 bps = 0.01%


def evaluate_sentiment_signal(
    metrics: dict[str, Any],
    panic_threshold: float = DEFAULT_PANIC_THRESHOLD_PC,
    euphoria_threshold: float = DEFAULT_EUPHORIA_THRESHOLD_PC,
) -> tuple[str, str]:
    """Evaluate Put/Call volume ratio for contrarian sentiment extremes.

    Returns:
        tuple[str, str]: (signal, reason) where signal is 'BUY', 'SELL', or 'HOLD'.
    """
    if not metrics:
        return "HOLD", "Data insufficient (missing options sentiment metrics)"

    raw_pv = metrics.get("put_call_volume_ratio")
    if raw_pv is None:
        raw_pv = metrics.get("pv_ratio")

    if raw_pv is None:
        return "HOLD", "Data insufficient (missing options sentiment metrics)"

    try:
        pv_ratio = float(raw_pv)
    except (ValueError, TypeError):
        return "HOLD", "Data insufficient (invalid pv_ratio)"

    ticker = metrics.get("ticker", "UNKNOWN")

    # Extreme panic: crowd buying massive puts -> fade panic with oversold bounce buy
    if pv_ratio >= panic_threshold:
        return (
            "BUY",
            f"Extreme put panic exhaustion on {ticker} (P/C Vol: {pv_ratio:.2f} >= {panic_threshold:.2f})",
        )

    # Extreme euphoria: crowd buying massive calls -> complacency top, exit long
    if pv_ratio <= euphoria_threshold:
        return (
            "SELL",
            f"Extreme call complacency / euphoria on {ticker} (P/C Vol: {pv_ratio:.2f} <= {euphoria_threshold:.2f})",
        )

    return "HOLD", f"Neutral sentiment on {ticker} (P/C Vol: {pv_ratio:.2f})"


def evaluate_sentiment_holding_exit(
    holding_info: dict[str, Any],
    current_price: float,
    current_sentiment: dict[str, Any] | None = None,
    days_held: int = 0,
    stop_loss_pct: float = DEFAULT_FADER_STOP_LOSS_PCT,
    max_holding_days: int = DEFAULT_FADER_MAX_HOLDING_DAYS,
    euphoria_threshold: float = DEFAULT_EUPHORIA_THRESHOLD_PC,
    panic_threshold: float = DEFAULT_PANIC_THRESHOLD_PC,
) -> tuple[bool, str]:
    """Evaluate exit conditions for an existing long or short sentiment fader position.

    Exit Triggers:
    1. Adverse Stop Loss: Price moves >= stop_loss_pct against entry price.
    2. Max Holding Horizon: Position held >= max_holding_days.
    3. Sentiment Take Profit: Put/Call ratio reaches the opposite extreme.
    """
    ticker = holding_info.get("ticker", "UNKNOWN")
    side = str(holding_info.get("side") or "LONG").upper()
    entry_price = float(holding_info.get("entry_price", 0.0) or holding_info.get("cost_basis", 0.0))

    # 1. Adverse Stop Loss
    if entry_price > 0 and current_price > 0:
        if side == "SHORT":
            adverse_pct = ((current_price - entry_price) / entry_price) * 100.0
            if adverse_pct >= stop_loss_pct:
                return (
                    True,
                    f"Adverse short stop loss triggered for {ticker} (+{adverse_pct:.2f}% above entry ${entry_price:.2f})",
                )
        else:
            drawdown_pct = ((entry_price - current_price) / entry_price) * 100.0
            if drawdown_pct >= stop_loss_pct:
                return (
                    True,
                    f"Adverse stop loss triggered for {ticker} (-{drawdown_pct:.2f}% below entry ${entry_price:.2f})",
                )

    # 2. Max Holding Horizon
    if days_held >= max_holding_days:
        return True, f"Max holding horizon reached ({days_held} days >= {max_holding_days} days) for {ticker}"

    # 3. Sentiment Extreme Take Profit
    if current_sentiment:
        raw_pv = current_sentiment.get("put_call_volume_ratio")
        if raw_pv is None:
            raw_pv = current_sentiment.get("pv_ratio")
        if raw_pv is not None:
            try:
                pv_ratio = float(raw_pv)
                if side == "SHORT" and pv_ratio >= panic_threshold:
                    return (
                        True,
                        f"Extreme put panic detected on short {ticker} (P/C Vol: {pv_ratio:.2f} >= {panic_threshold:.2f})",
                    )
                if side != "SHORT" and pv_ratio <= euphoria_threshold:
                    return (
                        True,
                        f"Extreme call euphoria detected on {ticker} (P/C Vol: {pv_ratio:.2f} <= {euphoria_threshold:.2f})",
                    )
            except (ValueError, TypeError):
                pass

    return False, f"Holding criteria healthy for {ticker}"


def _extremity_score(cand: dict[str, Any]) -> float:
    """Rank BUY panic (high P/C) and SHORT euphoria (low P/C) by distance from neutral."""
    pv = float(cand.get("pv_ratio") or 1.0)
    if str(cand.get("signal") or "BUY").upper() == "SHORT":
        return 1.0 / max(pv, 0.01)
    return pv


def compute_sentiment_fader_rebalance_orders(
    current_holdings: list[dict[str, Any]],
    holding_evaluations: dict[str, dict[str, Any]],
    qualified_candidates: list[dict[str, Any]],
    available_cash: float,
    max_holdings: int = len(DEFAULT_SENTIMENT_UNIVERSE),
    slippage_bps: float = DEFAULT_FADER_SLIPPAGE_BPS,
    cooldown_tickers: set[str] | frozenset[str] | None = None,
) -> dict[str, Any]:
    """Computes exits (SELL/COVER) and equal-weighted entries (BUY/SHORT) for Sentiment Fader."""
    slip_factor = slippage_bps / 10000.0
    sales: list[dict[str, Any]] = []
    covers: list[dict[str, Any]] = []
    retained: list[dict[str, Any]] = []
    freed_cash = 0.0
    freed_short_capital = 0.0

    # 1. Process exits (long SELL and short COVER)
    for h in current_holdings:
        ticker = h["ticker"]
        side = str(h.get("side") or "LONG").upper()
        eval_res = holding_evaluations.get(ticker, {})
        if eval_res.get("should_exit", False):
            shares = int(h.get("shares", 0))
            raw_price = float(h.get("current_price", 0.0) or h.get("cost_basis", 0.0))
            entry_price = float(h.get("entry_price", 0.0) or h.get("cost_basis", 0.0))
            reason_str = str(eval_res.get("reason", "Exit rule satisfied"))
            if side == "SHORT":
                exec_price = round(raw_price * (1.0 + slip_factor), 4)
                realized_pnl = round((entry_price - exec_price) * shares, 2)
                freed_short_capital += round(entry_price * shares + realized_pnl, 2)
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
                exec_price = round(raw_price * (1.0 - slip_factor), 4)
                proceeds = round(shares * exec_price, 2)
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

    # 2. Open slots & candidate allocation
    # Block retained tickers AND any ticker exited this tick or already closed today (prevents churn).
    open_slots = max(0, max_holdings - len(retained))
    retained_tickers = {h["ticker"].upper() for h in retained}
    exited_tickers = {s["ticker"].upper() for s in sales} | {c["ticker"].upper() for c in covers}
    normalized_cooldown = {t.upper() for t in (cooldown_tickers or ())}
    blocked_tickers = retained_tickers | exited_tickers | normalized_cooldown

    eligible_candidates = [c for c in qualified_candidates if c.get("ticker", "").upper() not in blocked_tickers]
    eligible_candidates.sort(key=_extremity_score, reverse=True)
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
                exec_price = round(raw_price * (1.0 - slip_factor), 2)
                shares = int(alloc_per_entry // exec_price)
                if shares <= 0:
                    continue
                cost = round(shares * exec_price, 2)
                remaining_cash -= cost
                shorts.append(
                    {
                        "ticker": ticker,
                        "shares": shares,
                        "execution_price": exec_price,
                        "total_cost": cost,
                        "pv_ratio": cand.get("pv_ratio"),
                    }
                )
            else:
                exec_price = round(raw_price * (1.0 + slip_factor), 2)
                shares = int(alloc_per_entry // exec_price)
                if shares <= 0:
                    continue
                cost = round(shares * exec_price, 2)
                remaining_cash -= cost
                buys.append(
                    {
                        "ticker": ticker,
                        "shares": shares,
                        "execution_price": exec_price,
                        "total_cost": cost,
                        "pv_ratio": cand.get("pv_ratio"),
                    }
                )

    logger.info(
        f"Sentiment Fader rebalance computed: {len(sales)} sales (${freed_cash:.2f}), "
        f"{len(covers)} covers, {len(buys)} buys, {len(shorts)} shorts, remaining cash: ${remaining_cash:.2f}"
    )

    return {
        "sales": sales,
        "covers": covers,
        "buys": buys,
        "shorts": shorts,
        "retained": retained,
        "remaining_cash": round(remaining_cash, 2),
        "total_deployable_cash": round(total_deployable_cash, 2),
    }
