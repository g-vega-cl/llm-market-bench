"""Pre-market session open price for the lanes that size off a session edge.

No lane uses it any more. Both daily lanes enter on the live quote at 09:31 and exit on
the live quote at close-10 / close-3, so there is no "provisional price" to reconcile
afterwards. Kept because the evaluation path and older backfills still ask for a
session's open; anything that prices an order off it would reintroduce the defect where
the entry was stamped at a pre-market print (TLT 80.36 against a 79.75 open).
"""

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from core.config import logger

ET_TZ = ZoneInfo("America/New_York")


def _get_client(client: Any | None = None) -> Any:
    if client is not None:
        return client
    import execution.daily_trading as dt

    return dt.get_db_client()


async def get_daily_session_open_price(
    ticker: str = "SPY",
    target_date: str | None = None,
    client: Any | None = None,
) -> float | None:
    """Resolve official beginning-of-day (9:30 AM ET) regular session open price.

    Checks:
    1. Evaluated or recorded open price in daily_predictions table.
    2. RTH hourly bars or intraday OHLC from fetch_intraday_prices.
    3. Live quote open_price from MarketDataManager.
    """
    target_date_str = target_date or datetime.now(ET_TZ).date().isoformat()
    sb = _get_client(client)

    # 1. Check daily_predictions table
    try:
        pred_res = (
            sb.table("daily_predictions")
            .select("open_price")
            .eq("target_date", target_date_str)
            .eq("ticker", ticker.upper())
            .execute()
        )
        if pred_res.data:
            val = pred_res.data[0].get("open_price")
            if val is not None and isinstance(val, (int, float, str)):
                try:
                    fval = float(val)
                    if fval > 0:
                        return fval
                except (ValueError, TypeError):
                    pass
    except Exception as e:
        logger.debug(f"Could not read open price from daily_predictions for {ticker} on {target_date_str}: {e}")

    # 2. Check fetch_intraday_prices
    try:
        from tasks.evaluate_daily_predictions import fetch_intraday_prices

        open_p, _, _, _ = await fetch_intraday_prices(ticker, target_date_str)
        if open_p is not None and isinstance(open_p, (int, float, str)):
            try:
                fval = float(open_p)
                if fval > 0:
                    return fval
            except (ValueError, TypeError):
                pass
    except Exception as e:
        logger.debug(f"fetch_intraday_prices open lookup failed for {ticker} on {target_date_str}: {e}")

    # 3. Check live quote open_price only when resolving today's ET session.
    if target_date_str != datetime.now(ET_TZ).date().isoformat():
        return None
    try:
        from execution.market_data import MarketDataManager

        mdm = MarketDataManager()
        quote = await mdm.get_quote(ticker, force_refresh=True)
        quote_open = getattr(quote, "open_price", None) if quote else None
        if quote_open is not None and isinstance(quote_open, (int, float, str)):
            try:
                fval = float(quote_open)
                if fval > 0:
                    return fval
            except (ValueError, TypeError):
                pass
    except Exception as e:
        logger.debug(f"Quote open_price lookup failed for {ticker}: {e}")

    return None
