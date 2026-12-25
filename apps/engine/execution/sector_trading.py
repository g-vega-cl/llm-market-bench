"""Live Weekly & Horizon Sector Portfolio Execution Engine."""

from datetime import date, datetime
from typing import Any

from core.config import logger
from core.db import get_db_client
from core.time_utils import EASTERN_TZ
from execution.sector_execution import (
    execute_mechanical_sector_entry_impl,
    execute_mechanical_sector_exit_impl,
    execute_system_sector_entry_impl,
    execute_system_sector_exit_impl,
)
from execution.sector_horizon_trading import execute_horizon_sector_entries, execute_horizon_sector_exits
from execution.sector_ledger import (
    ENTRY_SIGNALS,
    NO_VENUE_EVIDENCE,
    all_legs_booked,
    attest_sector_trades,
    booked_legs,
    decision_stamp,
    enter_sector_legs,
    leg_id,
    sized_legs,
)
from execution.session_prices import resolve_entry_prices
from execution.system_portfolios import (
    ALL_SECTOR_LS_OWNER_IDS,
    DEFAULT_SLIPPAGE_BPS,
    INITIAL_PORTFOLIO_CASH,
    MECHANICAL_SECTOR_OWNER_IDS,
    MECHANICAL_SECTOR_UNIVERSE,
    SYS_SECTOR_LS_OWNER_ID,
    SYS_SECTOR_START_DATE,
    get_or_create_system_portfolio,
    resolve_mechanical_sectors,
    resolve_sector_predictions,
)
from trading.market_calendar import is_us_trading_day

__all__ = [
    "ALL_SECTOR_LS_OWNER_IDS",
    "DEFAULT_SLIPPAGE_BPS",
    "ENTRY_SIGNALS",
    "INITIAL_PORTFOLIO_CASH",
    "MECHANICAL_SECTOR_OWNER_IDS",
    "MECHANICAL_SECTOR_UNIVERSE",
    "NO_VENUE_EVIDENCE",
    "SYS_SECTOR_LS_OWNER_ID",
    "SYS_SECTOR_START_DATE",
    "all_legs_booked",
    "attest_sector_trades",
    "booked_legs",
    "decision_stamp",
    "enter_sector_legs",
    "execute_mechanical_sector_entry",
    "execute_mechanical_sector_exit",
    "execute_system_sector_entry",
    "execute_system_sector_exit",
    "get_sector_portfolios_status",
    "leg_id",
    "run_sector_trade",
    "sized_legs",
]


async def execute_system_sector_entry(
    week_start_date: str,
    predictions: list[dict],
    price_map: dict[str, float],
    slippage_bps: float = DEFAULT_SLIPPAGE_BPS,
    owner_id: str = SYS_SECTOR_LS_OWNER_ID,
    dry_run: bool = False,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Execute Monday market open entry for the consensus sector long/short portfolio."""
    return await execute_system_sector_entry_impl(
        week_start_date=week_start_date,
        predictions=predictions,
        price_map=price_map,
        slippage_bps=slippage_bps,
        owner_id=owner_id,
        dry_run=dry_run,
        now=now,
        get_db_fn=get_db_client,
        get_portfolio_fn=get_or_create_system_portfolio,
    )


async def execute_mechanical_sector_entry(
    owner_id: str,
    sectors: list[str],
    week_start_date: str,
    price_map: dict[str, float],
    slippage_bps: float = DEFAULT_SLIPPAGE_BPS,
    dry_run: bool = False,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Execute Monday market open entry for a mechanical long-only sector portfolio."""
    return await execute_mechanical_sector_entry_impl(
        owner_id=owner_id,
        sectors=sectors,
        week_start_date=week_start_date,
        price_map=price_map,
        slippage_bps=slippage_bps,
        dry_run=dry_run,
        now=now,
        get_db_fn=get_db_client,
        get_portfolio_fn=get_or_create_system_portfolio,
    )


async def execute_system_sector_exit(
    week_end_date: str,
    price_map: dict[str, float],
    slippage_bps: float = DEFAULT_SLIPPAGE_BPS,
    owner_id: str = SYS_SECTOR_LS_OWNER_ID,
    dry_run: bool = False,
    now: datetime | None = None,
    only_entry_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Execute market close exit for the consensus sector long/short portfolio."""
    return await execute_system_sector_exit_impl(
        week_end_date=week_end_date,
        price_map=price_map,
        slippage_bps=slippage_bps,
        owner_id=owner_id,
        dry_run=dry_run,
        now=now,
        only_entry_ids=only_entry_ids,
        get_db_fn=get_db_client,
        get_portfolio_fn=get_or_create_system_portfolio,
    )


async def execute_mechanical_sector_exit(
    owner_id: str,
    week_end_date: str,
    price_map: dict[str, float],
    slippage_bps: float = DEFAULT_SLIPPAGE_BPS,
    dry_run: bool = False,
    now: datetime | None = None,
    only_entry_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Execute Friday market close exit for a mechanical sector portfolio."""
    return await execute_mechanical_sector_exit_impl(
        owner_id=owner_id,
        week_end_date=week_end_date,
        price_map=price_map,
        slippage_bps=slippage_bps,
        dry_run=dry_run,
        now=now,
        only_entry_ids=only_entry_ids,
        get_db_fn=get_db_client,
        get_portfolio_fn=get_or_create_system_portfolio,
    )


async def get_sector_portfolios_status() -> dict[str, Any]:
    """Retrieve current positions, cash, and performance for all sector portfolios."""
    owner_ids = ALL_SECTOR_LS_OWNER_IDS + MECHANICAL_SECTOR_OWNER_IDS
    client = get_db_client()
    status_summary = {}

    for owner_id in owner_ids:
        portfolio = await get_or_create_system_portfolio(owner_id)
        pos_res = (
            client.table("portfolio_positions")
            .select("ticker, quantity, average_cost_basis, last_updated_at")
            .eq("portfolio_id", str(portfolio.id))
            .execute()
        )
        positions = pos_res.data or []
        trades_res = (
            client.table("trades")
            .select("id, ticker, signal, quantity, price, executed_at, realized_pnl, realized_pnl_pct")
            .eq("portfolio_id", str(portfolio.id))
            .is_("realized_pnl", "null")
            .execute()
        )
        open_trades = trades_res.data or []
        status_summary[owner_id] = {
            "portfolio_id": str(portfolio.id),
            "cash_balance": portfolio.cash_balance,
            "total_equity": portfolio.total_equity,
            "positions": positions,
            "open_trades": open_trades,
        }
        pos_str = ", ".join(f"{p['ticker']}:{p['quantity']}sh" for p in positions) or "None"
        short_str = (
            ", ".join(f"SHORT {t['ticker']}:{t['quantity']}sh" for t in open_trades if t.get("signal") == "SHORT")
            or "None"
        )
        logger.info(
            f"Portfolio [{owner_id}]: Equity=${portfolio.total_equity:,.2f}, Cash=${portfolio.cash_balance:,.2f}, Long=[{pos_str}], Short=[{short_str}]"
        )

    return status_summary


_BENIGN_SECTOR_SKIP_PREFIXES = (
    "active positions exist",
    "already entered",
    "already exited",
    "already closed",
    "before start date",
    "holding",
    "no open positions",
    "no open trades",
    "no positions",
    "no predictions",
    "no stranded legs",
    "no valid sectors",
    "not a us trading day",
)


def _is_failed_sector_result(res: dict[str, Any]) -> bool:
    sub_status = str(res.get("status") or "").lower()
    if sub_status in ("error", "failed", "partial"):
        return True
    if sub_status == "skipped":
        reason = str(res.get("reason") or "").strip().lower()
        return bool(reason) and not any(reason.startswith(prefix) for prefix in _BENIGN_SECTOR_SKIP_PREFIXES)
    return False


def _sector_run_status(blocked: set[str], named_results: list[tuple[str, Any]]) -> dict[str, Any]:
    """Aggregate sector sub-operation failures into top-level status and failed labels."""
    failed = [f"blocked:{owner}" for owner in sorted(blocked)]
    for label, res in named_results:
        if not isinstance(res, dict):
            continue
        if _is_failed_sector_result(res):
            failed.append(label)
    failed = sorted(set(failed))
    return {"status": "partial" if failed else "success", "failed": failed}


async def run_sector_trade(  # noqa: C901 - fail-closed trading-day guard adds one branch
    action: str = "entry",
    target_date_str: str | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Orchestrate live sector portfolio entry, exit, or status across all 5 weekly portfolios."""
    today = datetime.now(EASTERN_TZ).date() if target_date_str is None else date.fromisoformat(target_date_str)
    today_str = today.isoformat()

    if action != "status" and not is_us_trading_day(today):
        return {"status": "skipped", "reason": f"Not a US trading day: {today_str}"}
    client = get_db_client()

    if action == "status":
        summary = await get_sector_portfolios_status()
        return {"status": "success", "action": "status", "portfolios": summary}

    from execution.market_data import MarketDataManager

    mdm = MarketDataManager()

    if action in ("entry", "open"):
        from execution.sector_settlement import settle_before_new_cycle, should_settle_before_entry

        blocked: set[str] = set()
        if should_settle_before_entry(today, datetime.now(EASTERN_TZ).date()):
            blocked = await settle_before_new_cycle(client, mdm, today_str, dry_run=dry_run)

        preds_res = (
            client.table("sector_predictions")
            .select("*")
            .eq("timeframe", "7d")
            .lte("prediction_date", today_str)
            .order("prediction_date", desc=True)
            .limit(10)
            .execute()
        )
        predictions = preds_res.data or []
        if not predictions:
            logger.warning("No sector predictions found to execute live entry.")
            return {"status": "skipped", "reason": "No predictions found"}

        pred_dates = [p["prediction_date"] for p in predictions if p.get("prediction_date")]
        if pred_dates:
            latest_pred_date = max(pred_dates)
            predictions = [p for p in predictions if p.get("prediction_date") == latest_pred_date]
            logger.info(
                f"Scoped sector predictions to latest cycle: {latest_pred_date} ({len(predictions)} model predictions)"
            )

        corr_run_res = (
            client.table("correlation_runs")
            .select("id, tickers")
            .lte("run_date", today_str)
            .order("run_date", desc=True)
            .limit(1)
            .execute()
        )
        corr_data = []
        universe = MECHANICAL_SECTOR_UNIVERSE
        if corr_run_res.data and isinstance(corr_run_res.data[0], dict) and "id" in corr_run_res.data[0]:
            run_id = corr_run_res.data[0]["id"]
            ref_tickers = corr_run_res.data[0].get("tickers") or universe
            universe = [t for t in MECHANICAL_SECTOR_UNIVERSE if t in ref_tickers] or universe
            c_res = client.table("correlation_data").select("*").eq("run_id", run_id).execute()
            corr_data = c_res.data or []

        resolved_mechanical = resolve_mechanical_sectors(corr_data, universe) if corr_data else {}
        long_s, short_s = resolve_sector_predictions(predictions)
        all_tickers = set(long_s + short_s)
        for sec_list in resolved_mechanical.values():
            all_tickers.update(sec_list)

        price_map, _unpriced = await resolve_entry_prices(sorted(all_tickers), today_str, client=client)

        if SYS_SECTOR_LS_OWNER_ID in blocked:
            res_consensus = {"status": "skipped", "reason": "Stranded sector legs"}
        else:
            res_consensus = await execute_system_sector_entry(
                week_start_date=today_str,
                predictions=predictions,
                price_map=price_map,
                dry_run=dry_run,
            )

        mech_results = {}
        for owner_id in MECHANICAL_SECTOR_OWNER_IDS:
            if owner_id in blocked:
                mech_results[owner_id] = {"status": "skipped", "reason": "Stranded sector legs"}
                continue
            sectors = resolved_mechanical.get(owner_id, [])
            if sectors:
                mech_results[owner_id] = await execute_mechanical_sector_entry(
                    owner_id=owner_id,
                    sectors=sectors,
                    week_start_date=today_str,
                    price_map=price_map,
                    dry_run=dry_run,
                )

        res_horizons = await execute_horizon_sector_entries(today_str=today_str, price_map=price_map, dry_run=dry_run)
        named_results: list[tuple[str, Any]] = [("consensus", res_consensus)]
        named_results.extend((f"mechanical:{owner}", res) for owner, res in mech_results.items())
        if isinstance(res_horizons, dict):
            named_results.extend((f"horizon:{owner}", res) for owner, res in res_horizons.items())
        summary = _sector_run_status(blocked, named_results)
        return {
            "status": summary["status"],
            "failed": summary["failed"],
            "action": "entry",
            "dry_run": dry_run,
            "consensus": res_consensus,
            "mechanical": mech_results,
            "horizons": res_horizons,
        }

    elif action in ("exit", "close"):
        tickers_to_close = set(MECHANICAL_SECTOR_UNIVERSE)
        for owner_id in ALL_SECTOR_LS_OWNER_IDS + MECHANICAL_SECTOR_OWNER_IDS:
            try:
                p = await get_or_create_system_portfolio(owner_id)
                tickers_to_close.update(p.positions.keys())
                open_t_res = (
                    client.table("trades")
                    .select("ticker")
                    .eq("portfolio_id", str(p.id))
                    .is_("realized_pnl", "null")
                    .execute()
                )
                if open_t_res.data:
                    tickers_to_close.update(t["ticker"] for t in open_t_res.data if t.get("ticker"))
            except Exception as e:
                logger.warning(f"Could not load open tickers for {owner_id}: {e}")

        quotes = await mdm.get_quotes(list(tickers_to_close), force_refresh=True)
        price_map = {t: float(q.price) for t, q in quotes.items() if q.price > 0}
        try:
            res_consensus = await execute_system_sector_exit(
                week_end_date=today_str, price_map=price_map, dry_run=dry_run
            )
        except Exception as exc:
            logger.exception(f"Consensus sector exit failed on {today_str}: {exc}")
            res_consensus = {"status": "error", "reason": str(exc)}
        mech_results = {}
        for owner_id in MECHANICAL_SECTOR_OWNER_IDS:
            try:
                mech_results[owner_id] = await execute_mechanical_sector_exit(
                    owner_id=owner_id, week_end_date=today_str, price_map=price_map, dry_run=dry_run
                )
            except Exception as exc:
                logger.exception(f"Mechanical sector exit failed for {owner_id} on {today_str}: {exc}")
                mech_results[owner_id] = {"status": "error", "reason": str(exc)}

        res_horizons = await execute_horizon_sector_exits(today_str=today_str, price_map=price_map, dry_run=dry_run)
        named_results = [("consensus", res_consensus)]
        named_results.extend((f"mechanical:{owner}", res) for owner, res in mech_results.items())
        if isinstance(res_horizons, dict):
            named_results.extend((f"horizon:{owner}", res) for owner, res in res_horizons.items())
        summary = _sector_run_status(set(), named_results)
        return {
            "status": summary["status"],
            "failed": summary["failed"],
            "action": "exit",
            "dry_run": dry_run,
            "consensus": res_consensus,
            "mechanical": mech_results,
            "horizons": res_horizons,
        }

    return {"status": "error", "message": f"Unsupported action: {action}"}
