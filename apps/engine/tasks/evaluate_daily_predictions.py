import asyncio
import os
import sys
from datetime import UTC, datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.config import logger
from core.conviction_scoring import conviction_points
from core.db import get_db_client


def get_ny_now() -> datetime:
    """Helper to return current New York datetime."""
    try:
        from zoneinfo import ZoneInfo

        return datetime.now(ZoneInfo("America/New_York"))
    except ImportError:
        return datetime.now()


def calculate_brier_score(predicted_direction: str, confidence: float, actual_direction: str) -> float:
    """Calculate Brier Score for binary outcome.

    Confidence is expressed as percentage (50-100%).
    Forecast probability p = confidence / 100.0.
    Actual outcome y = 1.0 if prediction was correct, else 0.0.
    Brier Score = (p - y)^2. Lower score is better (0.0 is perfect calibration).
    """
    is_correct = predicted_direction.upper() == actual_direction.upper()
    p = float(confidence) / 100.0
    y = 1.0 if is_correct else 0.0
    return float((p - y) ** 2)


def compute_intraday_hit_metrics(
    predicted_direction: str,
    expected_return_pct: float | None,
    open_price: float,
    high_price: float,
    low_price: float,
) -> tuple[bool, bool]:
    """Compute (intraday_hit, intraday_direction_hit).

    - intraday_direction_hit: True if market price moved in predicted direction at any point during session.
    - intraday_hit: True if market price reached/surpassed predicted expected_return_pct target intraday.
    """
    predicted_dir = predicted_direction.upper()

    if predicted_dir == "UP":
        intraday_direction_hit = high_price > open_price
        target_pct = abs(expected_return_pct) if (expected_return_pct is not None and expected_return_pct != 0) else 0.0
        max_return_pct = ((high_price - open_price) / open_price) * 100.0
        intraday_hit = max_return_pct >= target_pct
    else:  # DOWN
        intraday_direction_hit = low_price < open_price
        target_pct = (
            -abs(expected_return_pct) if (expected_return_pct is not None and expected_return_pct != 0) else 0.0
        )
        min_return_pct = ((low_price - open_price) / open_price) * 100.0
        intraday_hit = min_return_pct <= target_pct

    return intraday_hit, intraday_direction_hit


async def fetch_regular_trading_hours_ohlc(
    ticker: str, target_date_str: str
) -> tuple[float | None, float | None, float | None, float | None]:
    """Fetch Open, High, Low, and Close strictly during Regular Trading Hours (09:30:00 to 16:00:00 ET).

    Filters timestamped hourly/intraday bars to strictly isolate regular market session price action
    from pre-market (4:00 AM - 9:30 AM ET) and post-market (4:00 PM - 8:00 PM ET) noise.
    """
    try:
        from execution.market_data import MarketDataManager

        mdm = MarketDataManager()
        provider = mdm.provider
        if provider and hasattr(provider, "get_hourly_history"):
            bars = await provider.get_hourly_history(ticker, target_date_str, target_date_str)
            if bars:
                rth_bars = []
                for b in bars:
                    bar_date = b.get("date", "") if isinstance(b, dict) else getattr(b, "date", "")
                    time_part = bar_date.split(" ")[1] if " " in bar_date else ""
                    # Regular Trading Hours strictly: 09:30:00 <= time <= 16:00:00
                    if "09:30:00" <= time_part <= "16:00:00":
                        rth_bars.append(b)

                if rth_bars:
                    # Sort ascending by date timestamp
                    def get_dt(b):
                        return b.get("date", "") if isinstance(b, dict) else getattr(b, "date", "")

                    sorted_bars = sorted(rth_bars, key=get_dt)

                    def get_f(b, key):
                        return float(b[key]) if isinstance(b, dict) else float(getattr(b, key))

                    open_price = get_f(sorted_bars[0], "open")
                    high_price = max(get_f(b, "high") for b in sorted_bars)
                    low_price = min(get_f(b, "low") for b in sorted_bars)
                    close_price = get_f(sorted_bars[-1], "close")

                    logger.debug(
                        f"RTH OHLC for {ticker} on {target_date_str} (from {len(sorted_bars)} bars): "
                        f"Open={open_price:.2f}, High={high_price:.2f}, Low={low_price:.2f}, Close={close_price:.2f}"
                    )
                    return open_price, high_price, low_price, close_price

    except Exception as e:
        logger.warning(f"Error fetching RTH hourly bars for {ticker} on {target_date_str}: {e}")

    return None, None, None, None


async def fetch_intraday_prices(
    ticker: str, target_date_str: str, force_refresh: bool = False
) -> tuple[float | None, float | None, float | None, float | None]:
    """Fetch Open, High, Low, and Close prices for ticker on target_date.

    Prioritizes strict Regular Trading Hours (09:30 - 16:00 ET) hourly bars to isolate regular
    market session from post-market volatility and premature EOD cache snapshots.
    Falls back to MarketDataManager.get_history EOD candle.
    """
    # 1. Primary: Strict Regular Trading Hours hourly bars (isolates 09:30-16:00 ET)
    rth_open, rth_high, rth_low, rth_close = await fetch_regular_trading_hours_ohlc(ticker, target_date_str)
    if rth_open is not None and rth_high is not None and rth_low is not None and rth_close is not None:
        return rth_open, rth_high, rth_low, rth_close

    # 2. Secondary fallback: MarketDataManager EOD history
    try:
        from execution.market_data import MarketDataManager

        mdm = MarketDataManager()
        history = await mdm.get_history(ticker, days=10, force_refresh=force_refresh)

        found_entry = None
        if history:
            for entry in history:
                fetched_at = entry.get("fetched_at", "")
                if fetched_at[:10] == target_date_str:
                    found_entry = entry
                    break

        if not found_entry and not force_refresh:
            history = await mdm.get_history(ticker, days=10, force_refresh=True)
            if history:
                for entry in history:
                    fetched_at = entry.get("fetched_at", "")
                    if fetched_at[:10] == target_date_str:
                        found_entry = entry
                        break

        if found_entry:
            close_price = float(found_entry["price"])
            open_price = float(found_entry.get("open", close_price))
            high_price = float(found_entry.get("high", max(open_price, close_price)))
            low_price = float(found_entry.get("low", min(open_price, close_price)))
            return open_price, high_price, low_price, close_price

    except Exception as e:
        logger.warning(f"Error fetching intraday prices via MarketDataManager for {ticker} on {target_date_str}: {e}")

    return None, None, None, None


async def _backfill_daily_prediction_trades(
    pred: dict,
    ticker: str,
    expected_return_pct: float | None,
    open_p: float,
    high_p: float,
    low_p: float,
    close_p: float,
    intraday_hit: bool | None,
) -> None:
    try:
        intraday_data = {
            "open_price": open_p,
            "high_price": high_p,
            "low_price": low_p,
            "close_price": close_p,
            "intraday_hit": intraday_hit,
        }
        if ticker.upper() == "TLT":
            # TLT is executed by the daemon's session lane at 09:31/15:50; rewriting its
            # ledger here (the old batch deleted the day's trades and rebuilt them from
            # OHLC) would double-book or destroy the lane's rows. Score only.
            logger.info("Skipping TLT trade backfill: the daily session lane owns the ledger.")
        else:
            from core.config import (
                SYS_DAILY_SPY_CLOSE_OWNER_PREFIX,
                SYS_DAILY_SPY_OWNER_PREFIX,
                is_allowed_daily_spy_model,
                portfolio_owner_for_model,
                resolve_daily_spy_owners,
            )
            from execution.daily_trading import (
                execute_system_daily_close_trade,
                execute_system_daily_trade,
            )

            raw_model = str(pred.get("model_name", "")).strip()
            if not is_allowed_daily_spy_model(raw_model):
                logger.info(f"Skipping system daily SPY backfill for non-SPY arena model '{raw_model}'.")
                return

            allowed_owners = set(resolve_daily_spy_owners(raw_model, expected_return_pct))
            owner_suffix = portfolio_owner_for_model(raw_model)
            trade_coros = []
            if f"{SYS_DAILY_SPY_OWNER_PREFIX}{owner_suffix}" in allowed_owners:
                trade_coros.append(execute_system_daily_trade(prediction=pred, intraday_data=intraday_data))
            if f"{SYS_DAILY_SPY_CLOSE_OWNER_PREFIX}{owner_suffix}" in allowed_owners:
                trade_coros.append(execute_system_daily_close_trade(prediction=pred, intraday_data=intraday_data))
            if trade_coros:
                await asyncio.gather(*trade_coros)
    except Exception as e:
        logger.exception(f"Failed to execute system daily trade for prediction {pred['id']}: {e}")


async def _evaluate_single_daily_prediction(
    pred: dict,
    client,
    price_cache: dict[tuple[str, str], tuple[float | None, float | None, float | None, float | None]],
    force_recalc: bool,
    backfill_trades: bool,
) -> bool:
    pred_id = pred["id"]
    ticker = pred["ticker"]
    target_date_str = pred["target_date"]
    predicted_dir = pred["predicted_direction"]
    confidence = pred.get("confidence", 50.0)
    expected_return_pct = pred.get("expected_return_pct")

    now_et = get_ny_now()
    today_et_str = now_et.date().isoformat()
    if (
        target_date_str == today_et_str
        and (now_et.hour < 16 or (now_et.hour == 16 and now_et.minute < 5))
        and not force_recalc
    ):
        logger.info(
            f"Skipping evaluation for prediction {pred_id} ({ticker} on {target_date_str}): "
            f"Market session is still active (Time: {now_et.strftime('%H:%M')} ET < 16:05 ET)."
        )
        return False

    cache_key = (ticker, target_date_str)
    if cache_key in price_cache:
        open_p, high_p, low_p, close_p = price_cache[cache_key]
    else:
        open_p, high_p, low_p, close_p = await fetch_intraday_prices(
            ticker, target_date_str, force_refresh=force_recalc
        )
        price_cache[cache_key] = (open_p, high_p, low_p, close_p)

    if open_p is None or close_p is None or high_p is None or low_p is None:
        from execution.market_data import MarketDataManager

        mdm = MarketDataManager()
        if not await mdm.is_trading_day(target_date_str):
            logger.warning(
                f"Target date {target_date_str} for prediction {pred_id} was not a trading day (weekend or holiday). "
                f"Deleting invalid non-trading day prediction."
            )
            client.table("daily_predictions").delete().eq("id", pred_id).execute()
            return False

        logger.warning(
            f"Could not retrieve Open/High/Low/Close price for {ticker} on {target_date_str}. Skipping evaluation."
        )
        return False

    actual_dir = "UP" if close_p >= open_p else "DOWN"
    if predicted_dir.upper() in ("HOLD", "NO_TRADE"):
        is_correct = None
        brier_score = None
        conviction_score = 0.0
        intraday_hit = None
        intraday_dir_hit = None
    else:
        is_correct = predicted_dir.upper() == actual_dir
        brier_score = calculate_brier_score(predicted_dir, confidence, actual_dir)
        conviction_score = round(conviction_points(confidence, is_correct), 4)
        intraday_hit, intraday_dir_hit = compute_intraday_hit_metrics(
            predicted_direction=predicted_dir,
            expected_return_pct=expected_return_pct,
            open_price=open_p,
            high_price=high_p,
            low_price=low_p,
        )

    client.table("daily_predictions").update(
        {
            "open_price": open_p,
            "high_price": high_p,
            "low_price": low_p,
            "close_price": close_p,
            "actual_direction": actual_dir,
            "is_correct": is_correct,
            "intraday_hit": intraday_hit,
            "intraday_direction_hit": intraday_dir_hit,
            "brier_score": brier_score,
            "conviction_score": conviction_score,
            "status": "evaluated",
            "updated_at": datetime.now(UTC).isoformat(),
        }
    ).eq("id", pred_id).execute()

    if backfill_trades and predicted_dir.upper() not in ("HOLD", "NO_TRADE"):
        await _backfill_daily_prediction_trades(
            pred, ticker, expected_return_pct, open_p, high_p, low_p, close_p, intraday_hit
        )

    logger.info(
        f"Evaluated daily prediction {pred_id} ({ticker} on {target_date_str}): "
        f"Predicted {predicted_dir}, Actual {actual_dir} (Open: {open_p:.2f}, High: {high_p:.2f}, Low: {low_p:.2f}, Close: {close_p:.2f}). "
        f"Correct: {is_correct}, IntradayHit: {intraday_hit}, Brier: {brier_score:.4f}"
    )
    return True


async def evaluate_daily_predictions(
    target_date: str | None = None, force_recalc: bool = False, backfill_trades: bool = False
) -> int:
    """Evaluate daily predictions against actual market Open, High, Low, and Close prices.

    Args:
        target_date: Optional specific ISO date string (YYYY-MM-DD) to evaluate.
        force_recalc: If True, re-evaluates already evaluated predictions for target_date.
        backfill_trades: If True, retroactively executes and logs system daily trades.
                         Defaults to False since daily trades execute live during market hours.
    """
    client = get_db_client()

    query = client.table("daily_predictions").select("*")
    if target_date:
        query = query.eq("target_date", target_date)
    if not force_recalc:
        query = query.eq("status", "pending")

    response = query.execute()
    pending = response.data
    if not pending:
        logger.info(f"No daily predictions found to evaluate (target_date={target_date}, force={force_recalc}).")
        return 0

    evaluated_count = 0
    price_cache: dict[tuple[str, str], tuple[float | None, float | None, float | None, float | None]] = {}

    for pred in pending:
        if await _evaluate_single_daily_prediction(pred, client, price_cache, force_recalc, backfill_trades):
            evaluated_count += 1

    if evaluated_count > 0:
        try:
            from analysis.daily_postmortem import run_daily_postmortem

            eval_target_date = target_date or (pending[0]["target_date"] if pending else None)
            logger.info(f"Triggering daily post-mortem audit with GPT-6 Luna for {eval_target_date}...")
            await run_daily_postmortem(target_date=eval_target_date, force=force_recalc)
        except Exception as e:
            logger.exception(f"Failed to execute daily post-mortem for target date {target_date}: {e}")

    return evaluated_count


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Evaluate daily S&P predictions against market prices.")
    parser.add_argument("--target-date", type=str, default=None, help="Target date (YYYY-MM-DD) to evaluate.")
    parser.add_argument(
        "--force", action="store_true", help="Force re-evaluation of predictions even if already evaluated."
    )
    parser.add_argument(
        "--backfill-trades", action="store_true", help="Retroactively execute daily system trades (default: False)."
    )
    args = parser.parse_args()

    asyncio.run(
        evaluate_daily_predictions(
            target_date=args.target_date, force_recalc=args.force, backfill_trades=args.backfill_trades
        )
    )
