"""System and mechanical weekly sector entry and exit execution helpers."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

from core.config import logger
from execution.sector_exit import apply_cash, load_exit_plan, refusal_for_open_legs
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
from execution.system_portfolios import (
    DEFAULT_SLIPPAGE_BPS,
    INITIAL_PORTFOLIO_CASH,
    SYS_SECTOR_LS_OWNER_ID,
    SYS_SECTOR_START_DATE,
    resolve_sector_predictions,
)


def _persist_entry_portfolio_state(
    client: Any,
    portfolio_id: str,
    current_cash: float,
    total_long_spent: float,
) -> float:
    remaining_cash = max(0.0, current_cash - total_long_spent)
    client.table("portfolios").update(
        {
            "cash_balance": remaining_cash,
            "total_equity": current_cash,
            "buying_power": current_cash,
            "excess_liquidity": current_cash,
            "last_updated_at": datetime.now(UTC).isoformat(),
        }
    ).eq("id", portfolio_id).execute()
    return remaining_cash


def _persist_exit_portfolio_state(
    client: Any,
    portfolio_id: str,
    week_end_date: str,
    new_cash: float,
) -> None:
    client.table("portfolios").update(
        {
            "cash_balance": new_cash,
            "total_equity": new_cash,
            "realized": new_cash,
            "buying_power": new_cash,
            "excess_liquidity": new_cash,
            "last_updated_at": datetime.now(UTC).isoformat(),
        }
    ).eq("id", portfolio_id).execute()

    client.table("portfolio_performance").upsert(
        {
            "portfolio_id": portfolio_id,
            "date": week_end_date,
            "total_equity": new_cash,
            "cash_balance": new_cash,
            "buying_power": new_cash,
            "sma": 0.0,
            "realized": new_cash,
        },
        on_conflict="portfolio_id,date",
    ).execute()


def _sector_prediction_reasons(predictions: list[dict]) -> dict[str, str]:
    """Map predicted sector tickers to model forecast reasoning snippets."""
    grouped: dict[str, list[str]] = {}
    for pred in predictions:
        note = str(pred.get("reasoning") or "").strip()
        if not note:
            continue
        model = str(pred.get("model_name") or "").strip()
        labeled = f"{model}: {note}" if model else note
        for key in ("predicted_sector", "predicted_worst_sector"):
            sec = str(pred.get(key) or "").strip().upper()
            if sec and sec != "UNKNOWN":
                grouped.setdefault(sec, []).append(labeled)
    return {sec: " | ".join(notes)[:1500] for sec, notes in grouped.items()}


def _mechanical_sector_rule_reason(owner_id: str, sectors: list[str]) -> str:
    joined = ", ".join(sectors)
    if owner_id == "sys-sector-uncorr-20d":
        return f"Rule: top 2 uncorrelated 30d sectors ({joined})"
    if owner_id == "sys-sector-uncorr-7d":
        return f"Rule: top 2 uncorrelated 7d sectors ({joined})"
    if owner_id == "sys-sector-naive-momentum":
        return f"Rule: top 2 sectors by 30d momentum ({joined})"
    if owner_id == "sys-sector-mean-reversion":
        return f"Rule: bottom 2 sectors by 7d return ({joined})"
    return f"Rule: mechanical sector rebalance ({joined})"


async def execute_system_sector_entry_impl(
    week_start_date: str,
    predictions: list[dict],
    price_map: dict[str, float],
    slippage_bps: float = DEFAULT_SLIPPAGE_BPS,
    owner_id: str = SYS_SECTOR_LS_OWNER_ID,
    dry_run: bool = False,
    now: datetime | None = None,
    *,
    get_db_fn: Callable[[], Any],
    get_portfolio_fn: Callable[[str], Awaitable[Any]],
) -> dict[str, Any]:
    """Execute Monday market open entry for the consensus sector long/short portfolio."""
    if week_start_date < SYS_SECTOR_START_DATE:
        return {"status": "skipped", "reason": f"Before start date {SYS_SECTOR_START_DATE}"}

    long_sectors, short_sectors = resolve_sector_predictions(predictions)
    if not long_sectors and not short_sectors:
        logger.warning(f"No clean sectors available for {owner_id} entry.")
        return {"status": "skipped", "reason": "No valid sectors"}

    portfolio = await get_portfolio_fn(owner_id)
    current_cash = portfolio.cash_balance
    slip_factor = slippage_bps / 10000.0
    client = get_db_fn()
    session_day = week_start_date[:10]
    stamp = decision_stamp(now)
    booked = booked_legs(client, portfolio.id, session_day, ENTRY_SIGNALS)
    refusal = refusal_for_open_legs(client, portfolio.id, session_day, ENTRY_SIGNALS, owner_id)
    if refusal:
        return refusal

    long_budget = (current_cash * 0.5) if long_sectors else 0.0
    short_budget = (current_cash * 0.5) if short_sectors else 0.0
    per_long_alloc = (long_budget / len(long_sectors)) if long_sectors else 0.0
    per_short_alloc = (short_budget / len(short_sectors)) if short_sectors else 0.0

    long_sized = list(sized_legs(long_sectors, price_map, per_long_alloc, slip_factor, "LONG"))
    short_sized = list(sized_legs(short_sectors, price_map, per_short_alloc, slip_factor, "SHORT"))
    planned = [(ticker, "BUY") for ticker, _, _ in long_sized] + [(ticker, "SHORT") for ticker, _, _ in short_sized]
    if not planned:
        logger.warning(f"No sized sector legs for {owner_id} on {session_day} (missing prices); skipping entry.")
        return {"status": "skipped", "reason": "No sized legs"}
    if all_legs_booked(planned, booked):
        logger.info(f"Entry trades already exist for {owner_id} on {session_day}. Skipping re-entry.")
        return {"status": "skipped", "reason": "Already entered for this cycle"}

    reasons_by_ticker = _sector_prediction_reasons(predictions)
    entered_trades = enter_sector_legs(
        client,
        str(portfolio.id),
        long_sized,
        "LONG",
        session_day,
        stamp,
        booked,
        dry_run,
        reasons_by_ticker=reasons_by_ticker,
        default_reason=f"Weekly sector consensus long ({owner_id})",
        reasoning_source="sector_prediction",
    )
    entered_trades.extend(
        enter_sector_legs(
            client,
            str(portfolio.id),
            short_sized,
            "SHORT",
            session_day,
            stamp,
            booked,
            dry_run,
            reasons_by_ticker=reasons_by_ticker,
            default_reason=f"Weekly sector consensus short ({owner_id})",
            reasoning_source="sector_prediction",
        )
    )

    total_long_spent = sum(t["shares"] * t["entry_price"] for t in entered_trades if t["side"] == "LONG")
    if not dry_run:
        _persist_entry_portfolio_state(client, str(portfolio.id), current_cash, total_long_spent)
        await attest_sector_trades(client, owner_id, entered_trades, now)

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


async def execute_mechanical_sector_entry_impl(
    owner_id: str,
    sectors: list[str],
    week_start_date: str,
    price_map: dict[str, float],
    slippage_bps: float = DEFAULT_SLIPPAGE_BPS,
    dry_run: bool = False,
    now: datetime | None = None,
    *,
    get_db_fn: Callable[[], Any],
    get_portfolio_fn: Callable[[str], Awaitable[Any]],
) -> dict[str, Any]:
    """Execute Monday market open entry for a mechanical long-only sector portfolio."""
    if week_start_date < SYS_SECTOR_START_DATE:
        return {"status": "skipped", "reason": f"Before start date {SYS_SECTOR_START_DATE}"}

    clean_sectors = [s.upper() for s in sectors if s]
    if not clean_sectors:
        return {"status": "skipped", "reason": "No valid sectors"}

    portfolio = await get_portfolio_fn(owner_id)
    current_cash = portfolio.cash_balance
    slip_factor = slippage_bps / 10000.0
    client = get_db_fn()
    session_day = week_start_date[:10]
    stamp = decision_stamp(now)
    booked = booked_legs(client, portfolio.id, session_day, ENTRY_SIGNALS)
    refusal = refusal_for_open_legs(client, portfolio.id, session_day, ("BUY",), owner_id)
    if refusal:
        return refusal
    budget_per_sector = current_cash / len(clean_sectors)
    sized = list(sized_legs(clean_sectors, price_map, budget_per_sector, slip_factor, "LONG"))
    planned = [(ticker, "BUY") for ticker, _, _ in sized]
    if not planned:
        logger.warning(f"No sized sector legs for {owner_id} on {session_day} (missing prices); skipping entry.")
        return {"status": "skipped", "reason": "No sized legs"}
    if all_legs_booked(planned, booked):
        logger.info(f"Entry trades already exist for {owner_id} on {session_day}. Skipping re-entry.")
        return {"status": "skipped", "reason": "Already entered for this cycle"}

    rule_reason = _mechanical_sector_rule_reason(owner_id, clean_sectors)
    entered_trades = enter_sector_legs(
        client,
        str(portfolio.id),
        sized,
        "LONG",
        session_day,
        stamp,
        booked,
        dry_run,
        default_reason=rule_reason,
        reasoning_source="mechanical",
    )
    total_spent = sum(t["shares"] * t["entry_price"] for t in entered_trades)
    if not dry_run:
        _persist_entry_portfolio_state(client, str(portfolio.id), current_cash, total_spent)
        await attest_sector_trades(client, owner_id, entered_trades, now)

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


def _record_single_sector_exit(
    client: Any,
    portfolio_id: str,
    week_end_date: str,
    stamp: str,
    entry: dict[str, Any],
    exit_p: float,
    exit_sig: str,
    pnl: float,
    pnl_pct: float,
    exit_id_by_entry: dict[str, str],
    dry_run: bool,
) -> dict[str, Any]:
    ticker = entry["ticker"]
    shares = int(entry["quantity"])
    exit_id = exit_id_by_entry.get(str(entry.get("id"))) or leg_id(portfolio_id, week_end_date, ticker, exit_sig)
    exit_record: dict[str, Any] = {
        "id": exit_id,
        "portfolio_id": portfolio_id,
        "ticker": ticker,
        "signal": exit_sig,
        "quantity": shares,
        "price": exit_p,
        "total_cost": shares * exit_p,
        "realized_pnl": pnl,
        "realized_pnl_pct": pnl_pct,
        "executed_at": stamp,
        "alpaca_status": NO_VENUE_EVIDENCE,
        "reasoning": entry.get("reasoning") or f"Weekly sector exit ({ticker})",
        "reasoning_source": entry.get("reasoning_source") or "sector_prediction",
    }
    if not dry_run:
        client.table("trades").insert(exit_record).execute()
        if entry.get("id"):
            try:
                client.table("trades").update({"realized_pnl": pnl, "realized_pnl_pct": pnl_pct}).eq(
                    "id", entry["id"]
                ).execute()
            except Exception as exc:
                logger.warning(f"Could not mark entry trade {entry.get('id')} closed: {exc}")
        if exit_sig == "SELL":
            client.table("portfolio_positions").delete().match(
                {"portfolio_id": portfolio_id, "ticker": ticker}
            ).execute()
    return exit_record


async def _execute_sector_exit_common(
    owner_id: str,
    week_end_date: str,
    price_map: dict[str, float],
    slippage_bps: float,
    dry_run: bool,
    now: datetime | None,
    only_entry_ids: set[str] | None,
    *,
    entry_signals: tuple[str, ...],
    include_side: bool,
    log_label: str,
    get_db_fn: Callable[[], Any],
    get_portfolio_fn: Callable[[str], Awaitable[Any]],
) -> dict[str, Any]:
    portfolio = await get_portfolio_fn(owner_id)
    slip_factor = slippage_bps / 10000.0
    client = get_db_fn()
    stamp = decision_stamp(now)

    all_trades, plan, read_status = load_exit_plan(
        client, portfolio, week_end_date, entry_signals, only_entry_ids, write=not dry_run
    )
    if not plan.open_entries:
        logger.info(f"No open entries to exit for {owner_id} on {week_end_date}.")
        apply_cash(client, portfolio, all_trades, [], INITIAL_PORTFOLIO_CASH, write=not dry_run, status=read_status)
        return {"status": "skipped", "reason": "No open positions to exit"}

    total_realized_pnl = 0.0
    exited_trades: list[dict[str, Any]] = []
    planned_exits: list[dict[str, Any]] = []
    for entry in plan.open_entries:
        ticker = entry["ticker"]
        p = price_map.get(ticker)
        if not p or p <= 0:
            continue
        entry_p = float(entry["price"])
        shares = int(entry["quantity"])
        if entry["signal"] == "BUY":
            exit_p, exit_sig = p * (1.0 - slip_factor), "SELL"
            pnl = (exit_p - entry_p) * shares
            pnl_pct = ((exit_p / entry_p) - 1.0) * 100.0
        else:
            exit_p, exit_sig = p * (1.0 + slip_factor), "COVER"
            pnl = (entry_p - exit_p) * shares
            pnl_pct = ((entry_p - exit_p) / entry_p) * 100.0
        total_realized_pnl += pnl
        planned_exits.append(
            _record_single_sector_exit(
                client,
                str(portfolio.id),
                week_end_date,
                stamp,
                entry,
                exit_p,
                exit_sig,
                pnl,
                pnl_pct,
                plan.exit_id_by_entry,
                dry_run,
            )
        )
        trade_summary: dict[str, Any] = {"ticker": ticker, "pnl": pnl, "pnl_pct": pnl_pct}
        if include_side:
            trade_summary["side"] = exit_sig
        exited_trades.append(trade_summary)

    new_cash = apply_cash(
        client, portfolio, all_trades, planned_exits, INITIAL_PORTFOLIO_CASH, write=not dry_run, status=read_status
    )
    if not dry_run:
        _persist_exit_portfolio_state(client, str(portfolio.id), week_end_date, new_cash)
        await attest_sector_trades(client, owner_id, planned_exits, now)

    logger.info(
        f"{log_label} for {owner_id} ({week_end_date}) (dry_run={dry_run}): PnL: ${total_realized_pnl:,.2f}, New Equity: ${new_cash:,.2f}"
    )
    return {
        "status": "success",
        "dry_run": dry_run,
        "owner_id": owner_id,
        "total_realized_pnl": total_realized_pnl,
        "new_equity": new_cash,
        "trades": exited_trades,
    }


async def execute_system_sector_exit_impl(
    week_end_date: str,
    price_map: dict[str, float],
    slippage_bps: float = DEFAULT_SLIPPAGE_BPS,
    owner_id: str = SYS_SECTOR_LS_OWNER_ID,
    dry_run: bool = False,
    now: datetime | None = None,
    only_entry_ids: set[str] | None = None,
    *,
    get_db_fn: Callable[[], Any],
    get_portfolio_fn: Callable[[str], Awaitable[Any]],
) -> dict[str, Any]:
    """Execute market close exit for the consensus sector long/short portfolio."""
    return await _execute_sector_exit_common(
        owner_id=owner_id,
        week_end_date=week_end_date,
        price_map=price_map,
        slippage_bps=slippage_bps,
        dry_run=dry_run,
        now=now,
        only_entry_ids=only_entry_ids,
        entry_signals=ENTRY_SIGNALS,
        include_side=True,
        log_label="System Sector L/S Exit complete",
        get_db_fn=get_db_fn,
        get_portfolio_fn=get_portfolio_fn,
    )


async def execute_mechanical_sector_exit_impl(
    owner_id: str,
    week_end_date: str,
    price_map: dict[str, float],
    slippage_bps: float = DEFAULT_SLIPPAGE_BPS,
    dry_run: bool = False,
    now: datetime | None = None,
    only_entry_ids: set[str] | None = None,
    *,
    get_db_fn: Callable[[], Any],
    get_portfolio_fn: Callable[[str], Awaitable[Any]],
) -> dict[str, Any]:
    """Execute Friday market close exit for a mechanical sector portfolio."""
    return await _execute_sector_exit_common(
        owner_id=owner_id,
        week_end_date=week_end_date,
        price_map=price_map,
        slippage_bps=slippage_bps,
        dry_run=dry_run,
        now=now,
        only_entry_ids=only_entry_ids,
        entry_signals=("BUY",),
        include_side=False,
        log_label="Mechanical sector exit complete",
        get_db_fn=get_db_fn,
        get_portfolio_fn=get_portfolio_fn,
    )
