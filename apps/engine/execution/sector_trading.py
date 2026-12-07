"""Live Weekly & Horizon Sector Portfolio Execution Engine."""

from datetime import UTC, date, datetime
from typing import Any

from core.config import logger
from core.db import get_supabase_client
from core.time_utils import EASTERN_TZ
from execution.sector_exit import plan_exits, refusal_for_open_legs, repair_closed_entries
from execution.sector_horizon_trading import execute_horizon_sector_entries, execute_horizon_sector_exits
from execution.sector_ledger import (
    ENTRY_SIGNALS,
    NO_VENUE_EVIDENCE,
    booked_legs,
    decision_stamp,
    leg_id,
)
from execution.session_prices import resolve_entry_prices
from execution.system_portfolios import (
    ALL_SECTOR_LS_OWNER_IDS,
    DEFAULT_SLIPPAGE_BPS,
    MECHANICAL_SECTOR_OWNER_IDS,
    MECHANICAL_SECTOR_UNIVERSE,
    SYS_SECTOR_LS_OWNER_ID,
    SYS_SECTOR_START_DATE,
    get_or_create_system_portfolio,
    resolve_mechanical_sectors,
    resolve_sector_predictions,
)
from trading.market_calendar import is_us_trading_day


def _sized_legs(
    sectors: list[str],
    price_map: dict[str, float],
    per_alloc: float,
    slip_factor: float,
    side: str,
):
    """Yield ``(ticker, shares, entry_price)`` for the legs this cycle can size.

    One sizing implementation for both the inserts and the cash debit, which now
    charges only the rows a run actually writes.
    """
    price_mult = (1.0 + slip_factor) if side == "LONG" else (1.0 - slip_factor)
    for ticker in sectors:
        p = price_map.get(ticker)
        if not p or p <= 0:
            continue
        entry_p = p * price_mult
        shares = int(per_alloc // entry_p) if entry_p > 0 else 0
        if shares <= 0:
            continue
        yield ticker, shares, entry_p


def _enter_sector_legs(
    client,
    portfolio_id: str,
    sized: list[tuple[str, int, float]],
    side: str,
    session_day: str,
    stamp: str,
    booked: set[tuple[str, str]],
    dry_run: bool,
) -> list[dict[str, Any]]:
    """Enter LONG or SHORT sector leg positions and record trades.

    The row id is ``uuid5(portfolio, session day, ticker, signal)``, so a rerun
    completes the legs still missing and cannot double-book a leg that landed.
    Every row is written with ``NO_MIRROR``: the unattested sweep sends the
    one-share venue receipt as a market order, so no limit rests at a print the
    session has already left behind.
    """
    entered = []
    is_long = side == "LONG"
    signal = "BUY" if is_long else "SHORT"

    for ticker, shares, entry_p in sized:
        if (ticker.upper(), signal) in booked:
            logger.info(f"Sector leg {ticker} {signal} already booked for {session_day}; skipping.")
            continue

        trade_id = leg_id(portfolio_id, session_day, ticker, signal)
        trade_record: dict[str, Any] = {
            "id": trade_id,
            "portfolio_id": portfolio_id,
            "ticker": ticker,
            "signal": signal,
            "quantity": shares,
            "price": entry_p,
            "total_cost": shares * entry_p,
            "executed_at": stamp,
            "alpaca_status": NO_VENUE_EVIDENCE,
        }
        if not dry_run:
            client.table("trades").insert(trade_record).execute()
            if is_long:
                client.table("portfolio_positions").upsert(
                    {
                        "portfolio_id": portfolio_id,
                        "ticker": ticker,
                        "quantity": shares,
                        "average_cost_basis": entry_p,
                        "last_updated_at": datetime.now(UTC).isoformat(),
                    },
                    on_conflict="portfolio_id,ticker",
                ).execute()
        entered.append({"ticker": ticker, "side": side, "shares": shares, "entry_price": entry_p, "trade_id": trade_id})
    return entered


def _all_legs_booked(planned: list[tuple[str, str]], booked: set[tuple[str, str]]) -> bool:
    """True when every leg this cycle would write is already in the ledger."""
    return bool(planned) and all((ticker.upper(), signal) in booked for ticker, signal in planned)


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
    if week_start_date < SYS_SECTOR_START_DATE:
        return {"status": "skipped", "reason": f"Before start date {SYS_SECTOR_START_DATE}"}

    long_sectors, short_sectors = resolve_sector_predictions(predictions)
    if not long_sectors and not short_sectors:
        logger.warning(f"No clean sectors available for {owner_id} entry.")
        return {"status": "skipped", "reason": "No valid sectors"}

    portfolio = await get_or_create_system_portfolio(owner_id)
    current_cash = portfolio.cash_balance
    slip_factor = slippage_bps / 10000.0
    client = get_supabase_client()
    session_day = week_start_date[:10]
    stamp = decision_stamp(now)
    booked = booked_legs(client, portfolio.id, session_day, ENTRY_SIGNALS)
    refusal = refusal_for_open_legs(client, portfolio.id, session_day, ENTRY_SIGNALS, owner_id)
    if refusal:
        return refusal

    both_sides = bool(long_sectors and short_sectors)
    long_budget = (current_cash * 0.5) if both_sides else (current_cash if long_sectors else 0.0)
    short_budget = (current_cash * 0.5) if both_sides else (current_cash if short_sectors else 0.0)
    per_long_alloc = (long_budget / len(long_sectors)) if long_sectors else 0.0
    per_short_alloc = (short_budget / len(short_sectors)) if short_sectors else 0.0

    long_sized = list(_sized_legs(long_sectors, price_map, per_long_alloc, slip_factor, "LONG"))
    short_sized = list(_sized_legs(short_sectors, price_map, per_short_alloc, slip_factor, "SHORT"))
    # The guard covers exactly the legs the sizing can write: a planned ticker that
    # rounds to zero shares is never booked, so requiring it would make the guard
    # impossible to close and every rerun would debit the book again.
    planned = [(ticker, "BUY") for ticker, _, _ in long_sized] + [(ticker, "SHORT") for ticker, _, _ in short_sized]
    if not planned:
        logger.warning(f"No sized sector legs for {owner_id} on {session_day} (missing prices); skipping entry.")
        return {"status": "skipped", "reason": "No sized legs"}
    if _all_legs_booked(planned, booked):
        logger.info(f"Entry trades already exist for {owner_id} on {session_day}. Skipping re-entry.")
        return {"status": "skipped", "reason": "Already entered for this cycle"}

    entered_trades = _enter_sector_legs(
        client, str(portfolio.id), long_sized, "LONG", session_day, stamp, booked, dry_run
    )
    entered_trades.extend(
        _enter_sector_legs(client, str(portfolio.id), short_sized, "SHORT", session_day, stamp, booked, dry_run)
    )

    # Cash moves only for the rows this run writes: a completed cycle skips above,
    # so a rerun can never charge the same leg twice. The known cost is a crash
    # between the inserts and this write, which leaves those legs unpaid (bounded,
    # and logged as an accepted window rather than papered over with a guess).
    total_long_spent = sum(t["shares"] * t["entry_price"] for t in entered_trades if t["side"] == "LONG")
    remaining_cash = max(0.0, current_cash - total_long_spent)
    if not dry_run:
        client.table("portfolios").update(
            {
                "cash_balance": remaining_cash,
                "total_equity": current_cash,
                "buying_power": current_cash,
                "excess_liquidity": current_cash,
                "last_updated_at": datetime.now(UTC).isoformat(),
            }
        ).eq("id", str(portfolio.id)).execute()

    logger.info(
        f"System Sector L/S entry executed for {owner_id} on {week_start_date} (dry_run={dry_run}): {entered_trades}"
    )
    return {
        "status": "success",
        "dry_run": dry_run,
        "owner_id": owner_id,
        "long_sectors": long_sectors,
        "short_sectors": short_sectors,
        "trades": entered_trades,
    }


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
    if week_start_date < SYS_SECTOR_START_DATE:
        return {"status": "skipped", "reason": f"Before start date {SYS_SECTOR_START_DATE}"}

    clean_sectors = [s.upper() for s in sectors if s]
    if not clean_sectors:
        return {"status": "skipped", "reason": "No valid sectors"}

    portfolio = await get_or_create_system_portfolio(owner_id)
    current_cash = portfolio.cash_balance
    slip_factor = slippage_bps / 10000.0
    client = get_supabase_client()
    session_day = week_start_date[:10]
    stamp = decision_stamp(now)
    booked = booked_legs(client, portfolio.id, session_day, ENTRY_SIGNALS)
    refusal = refusal_for_open_legs(client, portfolio.id, session_day, ("BUY",), owner_id)
    if refusal:
        return refusal
    budget_per_sector = current_cash / len(clean_sectors)
    sized = list(_sized_legs(clean_sectors, price_map, budget_per_sector, slip_factor, "LONG"))
    planned = [(ticker, "BUY") for ticker, _, _ in sized]
    if not planned:
        logger.warning(f"No sized sector legs for {owner_id} on {session_day} (missing prices); skipping entry.")
        return {"status": "skipped", "reason": "No sized legs"}
    if _all_legs_booked(planned, booked):
        logger.info(f"Entry trades already exist for {owner_id} on {session_day}. Skipping re-entry.")
        return {"status": "skipped", "reason": "Already entered for this cycle"}

    entered_trades = _enter_sector_legs(client, str(portfolio.id), sized, "LONG", session_day, stamp, booked, dry_run)

    # Cash moves only for the rows this run writes; a completed cycle skips above.
    total_spent = sum(t["shares"] * t["entry_price"] for t in entered_trades)
    remaining_cash = max(0.0, current_cash - total_spent)
    if not dry_run:
        client.table("portfolios").update(
            {
                "cash_balance": remaining_cash,
                "total_equity": current_cash,
                "buying_power": current_cash,
                "excess_liquidity": current_cash,
                "last_updated_at": datetime.now(UTC).isoformat(),
            }
        ).eq("id", str(portfolio.id)).execute()

    logger.info(
        f"Mechanical sector entry complete for {owner_id} on {week_start_date} (dry_run={dry_run}): {entered_trades}"
    )
    return {
        "status": "success",
        "dry_run": dry_run,
        "owner_id": owner_id,
        "sectors": clean_sectors,
        "trades": entered_trades,
    }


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
    portfolio = await get_or_create_system_portfolio(owner_id)
    current_cash = portfolio.cash_balance
    slip_factor = slippage_bps / 10000.0
    client = get_supabase_client()

    stamp = decision_stamp(now)

    # Find open trades without an exit in this cycle
    trades_res = (
        client.table("trades")
        .select("id, ticker, signal, quantity, price, executed_at, realized_pnl, realized_pnl_pct")
        .eq("portfolio_id", str(portfolio.id))
        .order("executed_at", desc=True)
        .execute()
    )
    all_trades = trades_res.data or []
    plan = plan_exits(all_trades, portfolio.id, week_end_date, ENTRY_SIGNALS, only_entry_ids=only_entry_ids)
    if not dry_run:
        repair_closed_entries(client, plan.exit_id_by_entry, plan.entries_by_id, plan.exits_by_id)
    open_entries = plan.open_entries

    if not open_entries:
        logger.info(f"No open entries to exit for {owner_id} on {week_end_date}.")
        return {"status": "skipped", "reason": "No open positions to exit"}

    total_realized_pnl = 0.0
    total_long_proceeds = 0.0
    total_short_pnl = 0.0
    exited_trades = []

    for entry in open_entries:
        ticker = entry["ticker"]
        side = entry["signal"]
        entry_p = float(entry["price"])
        shares = int(entry["quantity"])
        p = price_map.get(ticker)
        if not p or p <= 0:
            continue

        if side == "BUY":
            exit_p = p * (1.0 - slip_factor)
            exit_sig = "SELL"
            pnl = (exit_p - entry_p) * shares
            pnl_pct = ((exit_p / entry_p) - 1.0) * 100.0
            proceeds = shares * exit_p
            total_long_proceeds += proceeds
        else:  # SHORT
            exit_p = p * (1.0 + slip_factor)
            exit_sig = "COVER"
            pnl = (entry_p - exit_p) * shares
            pnl_pct = ((entry_p - exit_p) / entry_p) * 100.0
            total_short_pnl += pnl

        total_realized_pnl += pnl

        exit_id = plan.exit_id_by_entry.get(str(entry.get("id"))) or leg_id(
            portfolio.id, week_end_date, ticker, exit_sig
        )
        exit_record: dict[str, Any] = {
            "id": exit_id,
            "portfolio_id": str(portfolio.id),
            "ticker": ticker,
            "signal": exit_sig,
            "quantity": shares,
            "price": exit_p,
            "total_cost": shares * exit_p,
            "realized_pnl": pnl,
            "realized_pnl_pct": pnl_pct,
            "executed_at": stamp,
            "alpaca_status": NO_VENUE_EVIDENCE,
        }
        if not dry_run:
            client.table("trades").insert(exit_record).execute()

            # Mark the original entry trade as closed with realized_pnl
            if entry.get("id"):
                try:
                    client.table("trades").update({"realized_pnl": pnl, "realized_pnl_pct": pnl_pct}).eq(
                        "id", entry["id"]
                    ).execute()
                except Exception as exc:
                    logger.warning(f"Could not mark entry trade {entry.get('id')} closed: {exc}")

            if side == "BUY":
                # The sweep owns the venue receipt; the position row is cleared here
                # so the long book matches the ledger immediately.
                client.table("portfolio_positions").delete().match(
                    {"portfolio_id": str(portfolio.id), "ticker": ticker}
                ).execute()

        exited_trades.append({"ticker": ticker, "side": exit_sig, "pnl": pnl, "pnl_pct": pnl_pct})

    new_cash = max(0.0, current_cash + total_long_proceeds + total_short_pnl)
    if not dry_run:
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
                "date": week_end_date,
                "total_equity": new_cash,
                "cash_balance": new_cash,
                "buying_power": new_cash,
                "sma": 0.0,
                "realized": new_cash,
            },
            on_conflict="portfolio_id,date",
        ).execute()

    logger.info(
        f"System Sector L/S Exit complete for {owner_id} ({week_end_date}) (dry_run={dry_run}): PnL: ${total_realized_pnl:,.2f}, New Equity: ${new_cash:,.2f}"
    )
    return {
        "status": "success",
        "dry_run": dry_run,
        "owner_id": owner_id,
        "total_realized_pnl": total_realized_pnl,
        "new_equity": new_cash,
        "trades": exited_trades,
    }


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
    portfolio = await get_or_create_system_portfolio(owner_id)
    current_cash = portfolio.cash_balance
    slip_factor = slippage_bps / 10000.0
    client = get_supabase_client()

    stamp = decision_stamp(now)

    trades_res = (
        client.table("trades")
        .select("id, ticker, signal, quantity, price, executed_at, realized_pnl, realized_pnl_pct")
        .eq("portfolio_id", str(portfolio.id))
        .order("executed_at", desc=True)
        .execute()
    )
    all_trades = trades_res.data or []
    plan = plan_exits(all_trades, portfolio.id, week_end_date, ("BUY",), only_entry_ids=only_entry_ids)
    if not dry_run:
        repair_closed_entries(client, plan.exit_id_by_entry, plan.entries_by_id, plan.exits_by_id)
    open_entries = plan.open_entries

    if not open_entries:
        logger.info(f"No open entries to exit for {owner_id} on {week_end_date}.")
        return {"status": "skipped", "reason": "No open positions to exit"}

    total_realized_pnl = 0.0
    total_proceeds = 0.0
    exited_trades = []

    for entry in open_entries:
        ticker = entry["ticker"]
        entry_p = float(entry["price"])
        shares = int(entry["quantity"])
        p = price_map.get(ticker)
        if not p or p <= 0:
            continue

        exit_p = p * (1.0 - slip_factor)
        proceeds = shares * exit_p
        pnl = (exit_p - entry_p) * shares
        pnl_pct = ((exit_p / entry_p) - 1.0) * 100.0
        total_realized_pnl += pnl
        total_proceeds += proceeds

        if not dry_run:
            exit_record = {
                "id": plan.exit_id_by_entry.get(str(entry.get("id")))
                or leg_id(portfolio.id, week_end_date, ticker, "SELL"),
                "portfolio_id": str(portfolio.id),
                "ticker": ticker,
                "signal": "SELL",
                "quantity": shares,
                "price": exit_p,
                "total_cost": proceeds,
                "realized_pnl": pnl,
                "realized_pnl_pct": pnl_pct,
                "executed_at": stamp,
                "alpaca_status": NO_VENUE_EVIDENCE,
            }
            client.table("trades").insert(exit_record).execute()
            if entry.get("id"):
                try:
                    client.table("trades").update({"realized_pnl": pnl, "realized_pnl_pct": pnl_pct}).eq(
                        "id", entry["id"]
                    ).execute()
                except Exception as exc:
                    logger.warning(f"Could not mark mechanical entry trade {entry.get('id')} closed: {exc}")

            # The sweep owns the venue receipt; the position row is cleared here
            # so the long book matches the ledger immediately.
            client.table("portfolio_positions").delete().match(
                {"portfolio_id": str(portfolio.id), "ticker": ticker}
            ).execute()

        exited_trades.append({"ticker": ticker, "pnl": pnl, "pnl_pct": pnl_pct})

    new_cash = max(0.0, current_cash + total_proceeds)
    if not dry_run:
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
                "date": week_end_date,
                "total_equity": new_cash,
                "cash_balance": new_cash,
                "buying_power": new_cash,
                "sma": 0.0,
                "realized": new_cash,
            },
            on_conflict="portfolio_id,date",
        ).execute()

    logger.info(
        f"Mechanical sector exit complete for {owner_id} ({week_end_date}) (dry_run={dry_run}): PnL: ${total_realized_pnl:,.2f}, New Equity: ${new_cash:,.2f}"
    )
    return {
        "status": "success",
        "dry_run": dry_run,
        "owner_id": owner_id,
        "total_realized_pnl": total_realized_pnl,
        "new_equity": new_cash,
        "trades": exited_trades,
    }


async def get_sector_portfolios_status() -> dict[str, Any]:
    """Retrieve current positions, cash, and performance for all sector portfolios."""
    owner_ids = ALL_SECTOR_LS_OWNER_IDS + MECHANICAL_SECTOR_OWNER_IDS
    client = get_supabase_client()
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
    client = get_supabase_client()

    if action == "status":
        summary = await get_sector_portfolios_status()
        return {"status": "success", "action": "status", "portfolios": summary}

    from execution.market_data import MarketDataManager

    mdm = MarketDataManager()

    if action in ("entry", "open"):
        # 0. Settle anything an earlier cycle left open before sizing this one: entering on
        #    top of an open lot overwrites its position row while debiting cash again, and
        #    an exit that skips an unpriced leg still reports success. Only the live Monday
        #    entry settles, and only the owners that fail — one stranded lane must not
        #    freeze the other four.
        from execution.sector_settlement import settle_before_new_cycle, should_settle_before_entry

        blocked: set[str] = set()
        if should_settle_before_entry(today, datetime.now(EASTERN_TZ).date()):
            blocked = await settle_before_new_cycle(client, mdm, today_str, dry_run=dry_run)

        # 1. Fetch latest active 7d predictions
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

        # Scoping fix: filter strictly to the latest prediction_date to prevent mixing multi-week predictions
        pred_dates = [p["prediction_date"] for p in predictions if p.get("prediction_date")]
        if pred_dates:
            latest_pred_date = max(pred_dates)
            predictions = [p for p in predictions if p.get("prediction_date") == latest_pred_date]
            logger.info(
                f"Scoped sector predictions to latest cycle: {latest_pred_date} ({len(predictions)} model predictions)"
            )

        # 2. Fetch latest correlation run for mechanical portfolios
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

        # 3. Collect unique tickers and fetch open prices
        long_s, short_s = resolve_sector_predictions(predictions)
        all_tickers = set(long_s + short_s)
        for sec_list in resolved_mechanical.values():
            all_tickers.update(sec_list)

        price_map, _unpriced = await resolve_entry_prices(sorted(all_tickers), today_str, client=client)

        # 4. Execute consensus entry
        if SYS_SECTOR_LS_OWNER_ID in blocked:
            res_consensus = {"status": "skipped", "reason": "Stranded sector legs"}
        else:
            res_consensus = await execute_system_sector_entry(
                week_start_date=today_str,
                predictions=predictions,
                price_map=price_map,
                dry_run=dry_run,
            )

        # 5. Execute mechanical entries
        mech_results = {}
        for owner_id in MECHANICAL_SECTOR_OWNER_IDS:
            if owner_id in blocked:
                mech_results[owner_id] = {"status": "skipped", "reason": "Stranded sector legs"}
                continue
            sectors = resolved_mechanical.get(owner_id, [])
            if sectors:
                res_mech = await execute_mechanical_sector_entry(
                    owner_id=owner_id,
                    sectors=sectors,
                    week_start_date=today_str,
                    price_map=price_map,
                    dry_run=dry_run,
                )
                mech_results[owner_id] = res_mech

        # 6. Execute horizon entries (30d and 90d)
        res_horizons = await execute_horizon_sector_entries(
            today_str=today_str,
            price_map=price_map,
            dry_run=dry_run,
        )

        return {
            "status": "partial" if blocked else "success",
            "action": "entry",
            "dry_run": dry_run,
            "consensus": res_consensus,
            "mechanical": mech_results,
            "horizons": res_horizons,
        }

    elif action in ("exit", "close"):
        # Dynamically collect all tickers that need closing quotes across consensus and mechanical portfolios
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
        res_consensus = await execute_system_sector_exit(
            week_end_date=today_str,
            price_map=price_map,
            dry_run=dry_run,
        )
        mech_results = {}
        for owner_id in MECHANICAL_SECTOR_OWNER_IDS:
            res_mech = await execute_mechanical_sector_exit(
                owner_id=owner_id,
                week_end_date=today_str,
                price_map=price_map,
                dry_run=dry_run,
            )
            mech_results[owner_id] = res_mech

        res_horizons = await execute_horizon_sector_exits(
            today_str=today_str,
            price_map=price_map,
            dry_run=dry_run,
        )

        return {
            "status": "success",
            "action": "exit",
            "dry_run": dry_run,
            "consensus": res_consensus,
            "mechanical": mech_results,
            "horizons": res_horizons,
        }

    else:
        return {"status": "error", "message": f"Unsupported action: {action}"}
