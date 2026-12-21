"""Systematic 30-Day and 90-Day Sector Horizon Trading Engine.

Executes and manages multi-week horizon sector portfolios:
1. sys-sector-ls-30d: 30-Day Consensus Sector Long/Short Strategy.
2. sys-sector-ls-90d: 90-Day Consensus Sector Long/Short Strategy.
"""

from datetime import date, timedelta
from typing import Any

from core.config import logger
from core.db import get_db_client
from execution.sector_ledger import ENTRY_SIGNALS, session_day_of
from execution.session_prices import resolve_entry_prices
from execution.system_portfolios import (
    SYS_SECTOR_LS_30D_OWNER_ID,
    SYS_SECTOR_LS_90D_OWNER_ID,
    get_or_create_system_portfolio,
    resolve_sector_predictions,
)

HORIZON_PORTFOLIO_CONFIGS = [
    {
        "timeframe": "30d",
        "owner_id": SYS_SECTOR_LS_30D_OWNER_ID,
        "holding_days": 30,
        "name": "30-Day Consensus Sector L/S",
    },
    {
        "timeframe": "90d",
        "owner_id": SYS_SECTOR_LS_90D_OWNER_ID,
        "holding_days": 90,
        "name": "90-Day Consensus Sector L/S",
    },
]


async def execute_horizon_sector_entries(
    today_str: str,
    price_map: dict[str, float],
    dry_run: bool = False,
) -> dict[str, Any]:
    """Execute new cycle entries for 30d and 90d portfolios if no open positions exist."""
    client = get_db_client()
    results = {}

    for cfg in HORIZON_PORTFOLIO_CONFIGS:
        owner_id = cfg["owner_id"]
        timeframe = cfg["timeframe"]

        try:
            portfolio = await get_or_create_system_portfolio(owner_id)

            # Check if this portfolio currently has active positions or open trades
            pos_res = (
                client.table("portfolio_positions").select("ticker").eq("portfolio_id", str(portfolio.id)).execute()
            )
            open_trades_res = (
                client.table("trades")
                .select("id, ticker, executed_at, signal")
                .eq("portfolio_id", str(portfolio.id))
                .in_("signal", list(ENTRY_SIGNALS))
                .is_("realized_pnl", "null")
                .execute()
            )

            has_open_positions = bool(pos_res.data or open_trades_res.data)
            active_price_map = dict(price_map) if price_map else {}
            if has_open_positions:
                holding_days = cfg["holding_days"]
                today_date = date.fromisoformat(today_str)
                entry_dates = [
                    date.fromisoformat(day_s)
                    for t in (open_trades_res.data or [])
                    if (day_s := session_day_of(t.get("executed_at"))) is not None
                ]
                matured = False
                if entry_dates:
                    earliest_entry = min(entry_dates)
                    maturity_date = earliest_entry + timedelta(days=holding_days)
                    if today_date >= maturity_date:
                        logger.info(
                            f"Portfolio {owner_id} entered on {earliest_entry} reached maturity ({maturity_date}). Liquidating matured cycle before re-entry."
                        )
                        needed_exit = [
                            t["ticker"]
                            for t in (open_trades_res.data or [])
                            if t.get("ticker") and t["ticker"] not in active_price_map
                        ]
                        if needed_exit:
                            from execution.market_data import MarketDataManager

                            quotes = await MarketDataManager().get_quotes(needed_exit, force_refresh=True)
                            for t, q in quotes.items():
                                if q.price > 0:
                                    active_price_map[t] = float(q.price)

                        from execution.sector_trading import execute_system_sector_exit

                        exit_res = await execute_system_sector_exit(
                            week_end_date=today_str,
                            price_map=active_price_map,
                            owner_id=owner_id,
                            dry_run=dry_run,
                        )
                        if exit_res.get("status") == "success":
                            portfolio = await get_or_create_system_portfolio(owner_id)
                            matured = True
                        else:
                            logger.warning(
                                "Horizon exit for %s did not succeed (%s); deferring re-entry.",
                                owner_id,
                                exit_res.get("status"),
                            )

                if not matured:
                    logger.info(f"Portfolio {owner_id} already has active open positions. Skipping new entry.")
                    results[owner_id] = {
                        "status": "skipped",
                        "reason": "Active positions exist",
                    }
                    continue

            # Query latest predictions for this specific timeframe
            preds_res = (
                client.table("sector_predictions")
                .select("*")
                .eq("timeframe", timeframe)
                .lte("prediction_date", today_str)
                .order("prediction_date", desc=True)
                .limit(10)
                .execute()
            )
            raw_preds = preds_res.data or []
            if not raw_preds:
                logger.info(f"No {timeframe} predictions found for {owner_id}.")
                results[owner_id] = {"status": "skipped", "reason": "No predictions"}
                continue

            # Scope strictly to latest prediction_date in this batch
            pred_dates = [p["prediction_date"] for p in raw_preds if p.get("prediction_date")]
            if not pred_dates:
                continue
            latest_pred_date = max(pred_dates)
            scoped_preds = [p for p in raw_preds if p.get("prediction_date") == latest_pred_date]

            long_s, short_s = resolve_sector_predictions(scoped_preds)
            missing_entry = sorted({t for t in long_s + short_s if t and t not in active_price_map})
            if missing_entry:
                resolved_extra, _unpriced = await resolve_entry_prices(missing_entry, today_str, client=client)
                active_price_map.update(resolved_extra)

            from execution.sector_trading import execute_system_sector_entry

            res = await execute_system_sector_entry(
                week_start_date=today_str,
                predictions=scoped_preds,
                price_map=active_price_map,
                owner_id=owner_id,
                dry_run=dry_run,
            )
            results[owner_id] = res

        except Exception as e:
            logger.exception(f"Failed to execute horizon entry for {owner_id}: {e}")
            results[owner_id] = {"status": "error", "error": str(e)}

    return results


async def execute_horizon_sector_exits(
    today_str: str,
    price_map: dict[str, float],
    dry_run: bool = False,
) -> dict[str, Any]:
    """Execute cycle exits for 30d and 90d portfolios if their target date has arrived."""
    client = get_db_client()
    today_date = date.fromisoformat(today_str)
    results = {}

    for cfg in HORIZON_PORTFOLIO_CONFIGS:
        owner_id = cfg["owner_id"]
        holding_days = cfg["holding_days"]

        try:
            portfolio = await get_or_create_system_portfolio(owner_id)

            # Query open entry trades
            trades_res = (
                client.table("trades")
                .select("id, executed_at, ticker, signal")
                .eq("portfolio_id", str(portfolio.id))
                .in_("signal", list(ENTRY_SIGNALS))
                .is_("realized_pnl", "null")
                .execute()
            )
            open_trades = trades_res.data or []
            if not open_trades:
                results[owner_id] = {"status": "skipped", "reason": "No open trades"}
                continue

            # Determine entry date from earliest open trade (in America/New_York session date)
            entry_dates = [
                date.fromisoformat(day_s)
                for t in open_trades
                if (day_s := session_day_of(t.get("executed_at"))) is not None
            ]
            if not entry_dates:
                continue

            earliest_entry = min(entry_dates)
            maturity_date = earliest_entry + timedelta(days=holding_days)

            # Exit only if today is on or after maturity date
            if today_date < maturity_date:
                days_left = (maturity_date - today_date).days
                logger.info(
                    f"Portfolio {owner_id} entered on {earliest_entry} matures on {maturity_date} ({days_left}d remaining). Skipping exit."
                )
                results[owner_id] = {
                    "status": "holding",
                    "maturity_date": maturity_date.isoformat(),
                    "days_remaining": days_left,
                }
                continue

            active_price_map = dict(price_map) if price_map else {}
            needed = [t["ticker"] for t in open_trades if t.get("ticker") and t["ticker"] not in active_price_map]
            if needed:
                from execution.market_data import MarketDataManager

                mdm = MarketDataManager()
                quotes = await mdm.get_quotes(needed, force_refresh=True)
                for t, q in quotes.items():
                    if q.price > 0:
                        active_price_map[t] = float(q.price)

            from execution.sector_trading import execute_system_sector_exit

            res = await execute_system_sector_exit(
                week_end_date=today_str,
                price_map=active_price_map,
                owner_id=owner_id,
                dry_run=dry_run,
            )
            results[owner_id] = res

        except Exception as e:
            logger.exception(f"Failed to execute horizon exit for {owner_id}: {e}")
            results[owner_id] = {"status": "error", "error": str(e)}

    return results
