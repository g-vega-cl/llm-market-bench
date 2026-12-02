"""Daily S&P Intraday Trading Module.

Executes systematic daily trades on SPY based on daily open-to-close predictions:
1. Original Strategy: Exits at intraday profit target if hit, otherwise exits at time exit (3:30 PM / Close).
   Owner ID prefix: `sys-daily-spy-`
2. Close-Exit Strategy (3:50 PM / MOC): Holds throughout the session and sells at session close,
   disregarding intraday target hits. Modeled with 0.02% (2 bps) slippage due to high SPY liquidity.
   Owner ID prefix: `sys-daily-spy-close-`
"""

from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

from core.config import (
    ALLOWED_DAILY_SPY_MODELS,
    SYS_DAILY_SPY_CLOSE_OWNER_PREFIX,
    SYS_DAILY_SPY_OWNER_PREFIX,
    assert_allowed_daily_spy_owner,
    is_allowed_daily_spy_model,
    is_allowed_daily_spy_owner,
    logger,
)
from core.db import get_supabase_client
from execution.portfolio import Portfolio

DEFAULT_DAILY_SLIPPAGE_BPS = 5.0  # 5 bps = 0.05%
DEFAULT_DAILY_CLOSE_SLIPPAGE_BPS = 2.0  # 2 bps = 0.02% for highly liquid SPY
INITIAL_PORTFOLIO_CASH = 10000.00


async def _load_or_create_system_portfolio(owner_id: str, client_getter: Callable) -> Portfolio:
    """Shared implementation for loading or creating a validated system portfolio."""
    assert_allowed_daily_spy_owner(owner_id)
    portfolio = Portfolio(owner_id)
    await portfolio.initialize()
    if not portfolio.id:
        client = client_getter()
        res = (
            client.table("portfolios")
            .insert(
                {
                    "owner_id": owner_id,
                    "cash_balance": INITIAL_PORTFOLIO_CASH,
                    "sma": 0.0,
                    "total_equity": INITIAL_PORTFOLIO_CASH,
                    "realized": INITIAL_PORTFOLIO_CASH,
                    "buying_power": INITIAL_PORTFOLIO_CASH,
                    "excess_liquidity": INITIAL_PORTFOLIO_CASH,
                }
            )
            .execute()
        )
        if res.data:
            portfolio.id = UUID(res.data[0]["id"])
            portfolio.cash_balance = INITIAL_PORTFOLIO_CASH
    return portfolio


async def get_or_create_system_portfolio(owner_id: str) -> Portfolio:
    """Load an existing system portfolio or initialize a new one in Supabase."""
    return await _load_or_create_system_portfolio(owner_id, get_supabase_client)


def _session_utc(target_date_str: str, edge: str) -> str:
    """UTC ISO timestamp for the session open/close on `target_date_str`.

    The old code hardcoded `T13:30:00Z` as "9:30 AM ET" and `T20:00:00Z` as
    "4:00 PM ET". Both are only true under EDT; in EST the open is 14:30Z and the
    close 21:00Z, so every winter entry was stamped an hour before the bell. Derive
    the edges from the market calendar instead of assuming a DST offset.
    """
    from datetime import date as _date

    from trading.market_calendar import get_market_calendar

    fallback = "13:30" if edge == "open" else "20:00"
    try:
        session = get_market_calendar().session_for(_date.fromisoformat(target_date_str))
    except Exception:
        logger.exception("Market calendar unavailable; falling back to the legacy UTC edge")
        session = None
    if session is None:
        return f"{target_date_str}T{fallback}:00Z"

    open_et, close_et = session
    edge_dt = open_et if edge == "open" else close_et
    return edge_dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def compute_daily_trade_execution(
    prediction: dict,
    intraday: dict,
    capital: float = INITIAL_PORTFOLIO_CASH,
    slippage_bps: float = DEFAULT_DAILY_SLIPPAGE_BPS,
    exit_on_target: bool = True,
) -> dict[str, Any]:
    """Compute the entry price, target price, exit price, and realized PnL for a daily SPY trade.

    Args:
        prediction: Prediction record containing predicted_direction and expected_return_pct.
        intraday: Intraday market data with open_price, high_price, low_price, close_price,
                  and optional intraday_exit_price / intraday_hit.
        capital: Available capital to allocate.
        slippage_bps: Friction in basis points (e.g. 5.0 = 0.05%, 2.0 = 0.02%).
        exit_on_target: If True, exits at profit target if touched intraday.
                        If False, holds until 3:50ish / Day Close, ignoring target hits.
    """
    direction = str(prediction.get("predicted_direction", "UP")).strip().upper()
    expected_ret_raw = prediction.get("expected_return_pct")
    expected_return_pct = abs(float(expected_ret_raw)) if expected_ret_raw is not None else 0.0

    open_p = float(intraday["open_price"])
    high_p = float(intraday["high_price"])
    low_p = float(intraday["low_price"])
    close_p = float(intraday["close_price"])
    time_exit_p = float(intraday.get("intraday_exit_price") or close_p)

    slip_factor = slippage_bps / 10000.0

    if direction == "UP":
        entry_price = open_p * (1.0 + slip_factor)
        target_price = open_p * (1.0 + (expected_return_pct / 100.0))
        max_return_pct = ((high_p - open_p) / open_p) * 100.0 if open_p > 0 else 0.0

        intraday_hit = bool(intraday.get("intraday_hit", False)) or (
            expected_return_pct > 0 and (high_p >= target_price or max_return_pct >= expected_return_pct)
        )

        if exit_on_target:
            target_hit = intraday_hit
            exit_price = target_price if target_hit else time_exit_p * (1.0 - slip_factor)
        else:
            target_hit = False
            exit_price = time_exit_p * (1.0 - slip_factor)

        shares = int(capital // entry_price) if entry_price > 0 else 0
        realized_pnl = (exit_price - entry_price) * shares
        realized_pnl_pct = (((exit_price / entry_price) - 1.0) * 100.0) if entry_price > 0 else 0.0

    else:  # DOWN
        entry_price = open_p * (1.0 - slip_factor)
        target_price = open_p * (1.0 - (expected_return_pct / 100.0))
        min_return_pct = ((low_p - open_p) / open_p) * 100.0 if open_p > 0 else 0.0

        intraday_hit = bool(intraday.get("intraday_hit", False)) or (
            expected_return_pct > 0 and (low_p <= target_price or min_return_pct <= -expected_return_pct)
        )

        if exit_on_target:
            target_hit = intraday_hit
            exit_price = target_price if target_hit else time_exit_p * (1.0 + slip_factor)
        else:
            target_hit = False
            exit_price = time_exit_p * (1.0 + slip_factor)

        shares = int(capital // entry_price) if entry_price > 0 else 0
        realized_pnl = (entry_price - exit_price) * shares
        realized_pnl_pct = (((entry_price - exit_price) / entry_price) * 100.0) if entry_price > 0 else 0.0

    return {
        "direction": direction,
        "entry_price": entry_price,
        "target_price": target_price,
        "exit_price": exit_price,
        "target_hit": target_hit,
        "shares": shares,
        "capital_allocated": shares * entry_price,
        "realized_pnl": realized_pnl,
        "realized_pnl_pct": realized_pnl_pct,
    }


async def execute_daily_spy_trade(
    prediction: dict,
    intraday_data: dict,
    owner_prefix: str,
    exit_on_target: bool,
    slippage_bps: float,
    alpaca_status: str | None = "NO_MIRROR",
    get_supabase_client_fn: Callable | None = None,
    get_or_create_system_portfolio_fn: Callable | None = None,
) -> dict[str, Any]:
    """Execute a systematic daily SPY trade with specified owner prefix and exit mechanics."""
    client_getter = get_supabase_client_fn or get_supabase_client
    portfolio_getter = get_or_create_system_portfolio_fn or get_or_create_system_portfolio

    model_name = str(prediction.get("model_name") or "unknown").strip()
    owner_id = f"{owner_prefix}{model_name}"
    target_date_str = prediction.get("target_date") or date.today().isoformat()
    ticker = prediction.get("ticker", "SPY").upper()

    if ticker != "SPY":
        return {"status": "skipped", "reason": f"Ticker {ticker} is not SPY", "owner_id": owner_id}
    if not is_allowed_daily_spy_owner(owner_id):
        raise ValueError(
            f"Refusing to execute daily SPY trade for unapproved portfolio '{owner_id}'. "
            f"Allowed models: {sorted(ALLOWED_DAILY_SPY_MODELS)}"
        )

    portfolio = await portfolio_getter(owner_id)
    current_cash = portfolio.cash_balance

    client = client_getter()

    # Idempotency guard: clean up any existing trades for this portfolio and session
    existing_trades_res = (
        client.table("trades")
        .select("id, signal, realized_pnl")
        .eq("portfolio_id", str(portfolio.id))
        .gte("executed_at", f"{target_date_str}T00:00:00Z")
        .lte("executed_at", f"{target_date_str}T23:59:59Z")
        .execute()
    )
    existing_trades = existing_trades_res.data or []
    if existing_trades:
        # Only sum realized_pnl from exit trades (SELL / COVER) to avoid double-counting on SHORT re-runs
        prev_pnl = sum(
            float(t["realized_pnl"])
            for t in existing_trades
            if t.get("signal") in ("SELL", "COVER") and t.get("realized_pnl") is not None
        )
        current_cash = max(0.0, current_cash - prev_pnl)
        trade_ids = [t["id"] for t in existing_trades if "id" in t]
        if trade_ids:
            client.table("trades").delete().in_("id", trade_ids).execute()
        client.table("portfolios").update(
            {
                "cash_balance": current_cash,
                "total_equity": current_cash,
                "realized": current_cash,
                "buying_power": current_cash,
                "excess_liquidity": current_cash,
                "last_updated_at": datetime.now(UTC).isoformat(),
            }
        ).eq("id", str(portfolio.id)).execute()
        logger.info(
            f"Idempotency cleanup: Removed {len(existing_trades)} existing trades for {owner_id} on {target_date_str}, reverted PnL: ${prev_pnl:,.2f}"
        )

    direction = str(prediction.get("predicted_direction", "UP")).strip().upper()
    if direction == "HOLD":
        logger.info(f"Skipping daily SPY trade for {owner_id} on {target_date_str}: Prediction is HOLD.")
        client.table("portfolio_performance").upsert(
            {
                "portfolio_id": str(portfolio.id),
                "date": target_date_str,
                "total_equity": current_cash,
                "cash_balance": current_cash,
                "buying_power": current_cash,
                "sma": 0.0,
                "realized": current_cash,
            },
            on_conflict="portfolio_id,date",
        ).execute()
        return {
            "status": "skipped",
            "reason": "HOLD prediction (capital preserved in 100% cash)",
            "owner_id": owner_id,
            "new_equity": current_cash,
        }

    execution = compute_daily_trade_execution(
        prediction=prediction,
        intraday=intraday_data,
        capital=current_cash,
        slippage_bps=slippage_bps,
        exit_on_target=exit_on_target,
    )

    shares = execution["shares"]
    if shares <= 0:
        if existing_trades:
            client.table("portfolio_performance").upsert(
                {
                    "portfolio_id": str(portfolio.id),
                    "date": target_date_str,
                    "total_equity": current_cash,
                    "cash_balance": current_cash,
                    "buying_power": current_cash,
                    "sma": 0.0,
                    "realized": current_cash,
                },
                on_conflict="portfolio_id,date",
            ).execute()
        return {"status": "skipped", "reason": "Insufficient capital"}
    direction = execution["direction"]
    entry_signal = "BUY" if direction == "UP" else "SHORT"
    exit_signal = "SELL" if direction == "UP" else "COVER"

    # Log the entry at the session's real open (13:30Z under EDT, 14:30Z under EST).
    entry_trade_payload: dict[str, Any] = {
        "portfolio_id": str(portfolio.id),
        "ticker": ticker,
        "signal": entry_signal,
        "quantity": shares,
        "price": execution["entry_price"],
        "total_cost": shares * execution["entry_price"],
        "executed_at": _session_utc(target_date_str, "open"),
    }
    if direction == "DOWN":
        entry_trade_payload["realized_pnl"] = execution["realized_pnl"]
        entry_trade_payload["realized_pnl_pct"] = execution["realized_pnl_pct"]
    if alpaca_status:
        entry_trade_payload["alpaca_status"] = alpaca_status
    client.table("trades").insert(entry_trade_payload).execute()

    # Log the exit at the session's real close with realized PnL
    exit_trade_payload: dict[str, Any] = {
        "portfolio_id": str(portfolio.id),
        "ticker": ticker,
        "signal": exit_signal,
        "quantity": shares,
        "price": execution["exit_price"],
        "total_cost": shares * execution["exit_price"],
        "realized_pnl": execution["realized_pnl"],
        "realized_pnl_pct": execution["realized_pnl_pct"],
        "executed_at": _session_utc(target_date_str, "close"),
    }
    if alpaca_status:
        exit_trade_payload["alpaca_status"] = alpaca_status
    client.table("trades").insert(exit_trade_payload).execute()

    new_cash = max(0.0, current_cash + execution["realized_pnl"])
    client.table("portfolios").update(
        {
            "cash_balance": new_cash,
            "total_equity": new_cash,
            "realized": new_cash,
            "buying_power": new_cash,
            "excess_liquidity": new_cash,
            "last_updated_at": datetime.now(UTC).isoformat(),
        }
    ).eq("id", str(portfolio.id)).execute()

    client.table("portfolio_performance").upsert(
        {
            "portfolio_id": str(portfolio.id),
            "date": target_date_str,
            "total_equity": new_cash,
            "cash_balance": new_cash,
            "buying_power": new_cash,
            "sma": 0.0,
            "realized": new_cash,
        },
        on_conflict="portfolio_id,date",
    ).execute()

    logger.info(
        f"Daily SPY trade complete for {owner_id} on {target_date_str}: "
        f"Dir: {direction}, TargetHit: {execution['target_hit']}, PnL: ${execution['realized_pnl']:,.2f}, New Equity: ${new_cash:,.2f}"
    )

    return {
        "status": "success",
        "owner_id": owner_id,
        "execution": execution,
        "new_equity": new_cash,
    }


async def execute_system_daily_trade(
    prediction: dict,
    intraday_data: dict,
    slippage_bps: float = DEFAULT_DAILY_SLIPPAGE_BPS,
    alpaca_status: str | None = "NO_MIRROR",
    get_supabase_client_fn: Callable | None = None,
    get_or_create_system_portfolio_fn: Callable | None = None,
) -> dict[str, Any]:
    """Execute original target-exit daily trade on SPY (sys-daily-spy-{model})."""
    model_name = str(prediction.get("model_name", "unknown"))
    expected_ret_raw = prediction.get("expected_return_pct")
    expected_return_pct = abs(float(expected_ret_raw)) if expected_ret_raw is not None else 0.0

    if "jev" in model_name.lower() or expected_return_pct <= 0.0:
        logger.info(
            f"Skipping target-exit daily trade for {model_name}: "
            f"Direction-only classifier models with 0% target do not participate in target-exit portfolios."
        )
        return {
            "status": "skipped",
            "reason": "Target-exit strategy requires a positive profit target percentage",
        }

    return await execute_daily_spy_trade(
        prediction=prediction,
        intraday_data=intraday_data,
        owner_prefix=SYS_DAILY_SPY_OWNER_PREFIX,
        exit_on_target=True,
        slippage_bps=slippage_bps,
        alpaca_status=alpaca_status,
        get_supabase_client_fn=get_supabase_client_fn,
        get_or_create_system_portfolio_fn=get_or_create_system_portfolio_fn,
    )


async def execute_system_daily_close_trade(
    prediction: dict,
    intraday_data: dict,
    slippage_bps: float = DEFAULT_DAILY_CLOSE_SLIPPAGE_BPS,
    alpaca_status: str | None = "NO_MIRROR",
    get_supabase_client_fn: Callable | None = None,
    get_or_create_system_portfolio_fn: Callable | None = None,
) -> dict[str, Any]:
    """Execute 3:50ish close-exit daily trade on SPY (sys-daily-spy-close-{model})."""
    return await execute_daily_spy_trade(
        prediction=prediction,
        intraday_data=intraday_data,
        owner_prefix=SYS_DAILY_SPY_CLOSE_OWNER_PREFIX,
        exit_on_target=False,
        slippage_bps=slippage_bps,
        alpaca_status=alpaca_status,
        get_supabase_client_fn=get_supabase_client_fn,
        get_or_create_system_portfolio_fn=get_or_create_system_portfolio_fn,
    )


# Re-export live trading lifecycle functions from daily_live_trading vertical slice
from execution.daily_live_trading import (  # noqa: E402
    execute_daily_close_exits,
    execute_daily_moo_entries,
    get_daily_session_open_price,
    place_daily_target_limit_orders,
    reconcile_daily_open_trades,
)

__all__ = [
    "ALLOWED_DAILY_SPY_MODELS",
    "DEFAULT_DAILY_CLOSE_SLIPPAGE_BPS",
    "DEFAULT_DAILY_SLIPPAGE_BPS",
    "INITIAL_PORTFOLIO_CASH",
    "SYS_DAILY_SPY_CLOSE_OWNER_PREFIX",
    "SYS_DAILY_SPY_OWNER_PREFIX",
    "assert_allowed_daily_spy_owner",
    "compute_daily_trade_execution",
    "execute_daily_close_exits",
    "execute_daily_moo_entries",
    "execute_daily_spy_trade",
    "execute_system_daily_close_trade",
    "execute_system_daily_trade",
    "get_daily_session_open_price",
    "get_or_create_system_portfolio",
    "is_allowed_daily_spy_model",
    "is_allowed_daily_spy_owner",
    "place_daily_target_limit_orders",
    "reconcile_daily_open_trades",
]
