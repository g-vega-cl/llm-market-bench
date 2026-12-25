"""Scheduled task for the three mechanical long-only ETF allocation books.

Runs from the MiniPC daemon's systematic hooks loop (09:45-10:30 ET on US trading days) or
via ``main.py allocation-books [--dry-run] [--force]``.
"""

from datetime import UTC, date, datetime
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from core.config import logger
from core.db import get_db_client
from core.time_utils import EASTERN_TZ
from execution.allocation_books import (
    ALLOCATION_BOOK_OWNER_IDS,
    CASH_TICKER,
    DEFAULT_SLIPPAGE_BPS,
    FACTOR_CORE_TARGETS,
    HISTORY_POINTS_REQUIRED,
    SECTOR_UNIVERSE,
    SYS_FACTOR_CORE_OWNER_ID,
    SYS_SECTOR_MOM_VOLSCALED_OWNER_ID,
    SYS_TREND_TSM_OWNER_ID,
    TSM_UNIVERSE,
    compute_rebalance_orders,
    current_weights,
    factor_core_needs_rebalance,
    is_first_session_of_month,
    monthly_decision_id,
    sector_momentum_weights,
    tsm_weights,
)
from execution.market_data import MarketDataManager
from execution.portfolio import Portfolio, Position
from execution.system_portfolios import INITIAL_PORTFOLIO_CASH, get_or_create_system_portfolio
from trading.market_calendar import is_us_trading_day

ALLOCATION_REBALANCE_START_MINUTES = 9 * 60 + 45  # 09:45 ET
ALLOCATION_REBALANCE_END_MINUTES = 10 * 60 + 30  # 10:30 ET
HISTORY_FETCH_DAYS = 420  # calendar days -> ~290 trading days (>= 253 required)
MONTHLY_BOOKS = frozenset({SYS_TREND_TSM_OWNER_ID, SYS_SECTOR_MOM_VOLSCALED_OWNER_ID})


def allocation_rebalance_window_open(now_dt: datetime) -> bool:
    """True on a US trading day between 09:45 and 10:30 ET inclusive."""
    now_et = now_dt.astimezone(EASTERN_TZ) if now_dt.tzinfo else now_dt.replace(tzinfo=EASTERN_TZ)
    if not is_us_trading_day(now_et.date()):
        return False
    minutes = now_et.hour * 60 + now_et.minute
    return ALLOCATION_REBALANCE_START_MINUTES <= minutes <= ALLOCATION_REBALANCE_END_MINUTES


def _extract_series_by_date(rows: list[dict[str, Any]], before_date: str | None = None) -> dict[str, float]:
    """Deduplicate history rows by YYYY-MM-DD, drop non-positive prices and intraday partial bars."""
    by_day: dict[str, float] = {}
    for row in rows:
        raw_date = str(row.get("fetched_at") or row.get("date") or "")[:10]
        if len(raw_date) != 10:
            continue
        if before_date and raw_date >= before_date:
            continue
        raw_price = row.get("close") if row.get("close") is not None else row.get("price")
        try:
            price = float(raw_price) if raw_price is not None else 0.0
        except (TypeError, ValueError):
            continue
        if price > 0:
            by_day[raw_date] = price
    return by_day


def _align_histories(by_ticker: dict[str, dict[str, float]]) -> tuple[dict[str, list[float]], list[str]]:
    """Intersect dates across every ticker so all return and vol windows line up."""
    if not by_ticker:
        return {}, []
    common_dates = sorted(set.intersection(*(set(series.keys()) for series in by_ticker.values())))
    return {t: [series[d] for d in common_dates] for t, series in by_ticker.items()}, common_dates


def _decision_id_for_book(owner_id: str, day: date) -> str:
    if owner_id in MONTHLY_BOOKS:
        return monthly_decision_id(owner_id, day)
    return str(uuid5(NAMESPACE_URL, f"allocation-books:{owner_id}:{day:%Y-%m-%d}"))


def _has_trade_for_decision(db: Any, portfolio_id: str, decision_id: str) -> bool:
    res = (
        db.table("trades")
        .select("id")
        .eq("portfolio_id", portfolio_id)
        .eq("decision_id", decision_id)
        .limit(1)
        .execute()
    )
    return bool(res.data)


def _has_any_trade(db: Any, portfolio_id: str) -> bool:
    res = db.table("trades").select("id").eq("portfolio_id", portfolio_id).limit(1).execute()
    return bool(res.data)


async def _fetch_fresh_prices(mdm: MarketDataManager, tickers: list[str]) -> tuple[dict[str, float], list[str]]:
    prices: dict[str, float] = {}
    missing: list[str] = []
    for ticker in tickers:
        quote = await mdm.get_fresh_quote(ticker)
        price = float(getattr(quote, "price", 0.0) or 0.0) if quote is not None else 0.0
        if price <= 0.0:
            missing.append(ticker)
        else:
            prices[ticker] = price
    return prices, missing


async def _fetch_histories(
    mdm: MarketDataManager,
    tickers: tuple[str, ...],
    before_date: str | None = None,
) -> tuple[dict[str, list[float]], list[str]]:
    by_ticker: dict[str, dict[str, float]] = {}
    for ticker in tickers:
        rows = await mdm.get_history(ticker, days=HISTORY_FETCH_DAYS)
        by_ticker[ticker] = _extract_series_by_date(rows or [], before_date=before_date)
    return _align_histories(by_ticker)


async def _load_book_portfolio(owner_id: str, db: Any, dry_run: bool) -> Portfolio:
    if dry_run:
        # Read-only lookup: Portfolio.initialize() inserts a row when missing.
        portfolio = Portfolio(owner_id)
        portfolio.positions = {}
        portfolio.cash_balance = INITIAL_PORTFOLIO_CASH
        if not db:
            return portfolio
        res = db.table("portfolios").select("id, cash_balance, sma").eq("owner_id", owner_id).limit(1).execute()
        if res.data:
            row = res.data[0]
            portfolio.id = row["id"]
            portfolio.cash_balance = float(row.get("cash_balance") or 0.0)
            portfolio.sma = float(row.get("sma") or 0.0)
            pos_res = (
                db.table("portfolio_positions")
                .select("ticker, quantity, average_cost_basis")
                .eq("portfolio_id", portfolio.id)
                .execute()
            )
            for p in pos_res.data or []:
                ticker = str(p["ticker"]).upper()
                portfolio.positions[ticker] = Position(
                    ticker=ticker,
                    quantity=int(p["quantity"]),
                    average_cost_basis=float(p["average_cost_basis"]),
                )
        return portfolio
    return await get_or_create_system_portfolio(owner_id)


def _positions_map(portfolio: Portfolio) -> dict[str, int]:
    return {ticker: int(pos.quantity) for ticker, pos in portfolio.positions.items() if int(pos.quantity) > 0}


async def _resolve_targets(
    owner_id: str,
    mdm: MarketDataManager,
    positions: dict[str, int],
    cash: float,
    today: date,
) -> tuple[dict[str, float] | None, dict[str, float], str | None]:
    """Return (targets, prefetched_prices, skip_reason)."""
    before_date = today.isoformat()
    if owner_id == SYS_TREND_TSM_OWNER_ID:
        histories, common_dates = await _fetch_histories(mdm, (*TSM_UNIVERSE, CASH_TICKER), before_date=before_date)
        if len(common_dates) < HISTORY_POINTS_REQUIRED:
            logger.warning(
                "Allocation book %s skipped: %d aligned dates (< %d required)",
                owner_id,
                len(common_dates),
                HISTORY_POINTS_REQUIRED,
            )
            return None, {}, "insufficient_history"
        weights = tsm_weights({t: histories[t] for t in TSM_UNIVERSE}, histories[CASH_TICKER])
        if weights is None:
            logger.warning("Allocation book %s skipped: insufficient history for TSM universe", owner_id)
            return None, {}, "insufficient_history"
        return weights, {}, None

    if owner_id == SYS_SECTOR_MOM_VOLSCALED_OWNER_ID:
        histories, common_dates = await _fetch_histories(mdm, SECTOR_UNIVERSE, before_date=before_date)
        if len(common_dates) < HISTORY_POINTS_REQUIRED:
            logger.warning(
                "Allocation book %s skipped: %d aligned dates (< %d required)",
                owner_id,
                len(common_dates),
                HISTORY_POINTS_REQUIRED,
            )
            return None, {}, "insufficient_history"
        weights = sector_momentum_weights(histories)
        if weights is None:
            logger.warning("Allocation book %s skipped: insufficient history for sector universe", owner_id)
            return None, {}, "insufficient_history"
        return weights, {}, None

    if owner_id == SYS_FACTOR_CORE_OWNER_ID:
        needed = sorted(set(positions) | set(FACTOR_CORE_TARGETS))
        prices, missing = await _fetch_fresh_prices(mdm, needed)
        if missing:
            logger.warning("Allocation book %s skipped: missing fresh quotes for %s", owner_id, missing)
            return None, prices, "missing_quote"
        if not factor_core_needs_rebalance(current_weights(positions, prices, cash), FACTOR_CORE_TARGETS):
            return None, prices, "within_bands"
        return dict(FACTOR_CORE_TARGETS), prices, None

    return None, {}, "unknown_owner"


async def _execute_plan(
    db: Any,
    portfolio: Portfolio,
    owner_id: str,
    plan: dict[str, Any],
    prices: dict[str, float],
    decision_id: str,
    today: date,
) -> dict[str, Any]:
    mark_prices = dict(prices)
    executed_sales = 0
    executed_buys = 0
    failed: list[str] = []

    for sale in plan["sales"]:
        ticker = sale["ticker"]
        trade_id = await portfolio.execute_trade(
            ticker=ticker,
            quantity=sale["shares"],
            price=sale["execution_price"],
            signal="SELL",
            decision_id=decision_id,
            current_prices=mark_prices,
            skip_alpaca_mirror=False,
            reason=f"Rule: {owner_id} rebalance ({ticker})",
            reasoning_source="mechanical",
        )
        if trade_id:
            executed_sales += 1
        else:
            failed.append(f"SELL:{ticker}")

    if not failed:
        for buy in plan["buys"]:
            ticker = buy["ticker"]
            trade_id = await portfolio.execute_trade(
                ticker=ticker,
                quantity=buy["shares"],
                price=buy["execution_price"],
                signal="BUY",
                decision_id=decision_id,
                current_prices=mark_prices,
                skip_alpaca_mirror=False,
                reason=f"Rule: {owner_id} rebalance ({ticker})",
                reasoning_source="mechanical",
            )
            if trade_id:
                executed_buys += 1
            else:
                failed.append(f"BUY:{ticker}")
    elif plan["buys"]:
        logger.error(
            "Allocation book %s aborted %d buy orders after failed sell(s): %s (decision_id=%s)",
            owner_id,
            len(plan["buys"]),
            failed,
            decision_id,
        )

    if failed:
        logger.error(
            "Allocation book %s rebalance incomplete (decision_id=%s): failed=%s (sales=%d, buys=%d)",
            owner_id,
            decision_id,
            failed,
            executed_sales,
            executed_buys,
        )
    elif executed_sales + executed_buys > 0:
        await portfolio.record_performance_snapshot(mark_prices)

    status = "error" if failed else "executed"
    return {
        "status": status,
        "decision_id": decision_id,
        "executed_sales": executed_sales,
        "executed_buys": executed_buys,
        "failed_orders": failed,
        "sales": plan["sales"],
        "buys": plan["buys"],
        "remaining_cash": portfolio.cash_balance,
    }


async def _run_single_book(
    owner_id: str,
    db: Any,
    mdm: MarketDataManager,
    today: date,
    dry_run: bool,
    force: bool,
) -> dict[str, Any]:
    portfolio = await _load_book_portfolio(owner_id, db=db, dry_run=dry_run)
    decision_id = _decision_id_for_book(owner_id, today)

    if portfolio.id and db:
        if not force and _has_trade_for_decision(db, str(portfolio.id), decision_id):
            reason = "already_rebalanced_this_month" if owner_id in MONTHLY_BOOKS else "already_rebalanced_today"
            return {"status": "skipped", "reason": reason, "decision_id": decision_id}
        if (
            owner_id in MONTHLY_BOOKS
            and not force
            and not is_first_session_of_month(today, is_us_trading_day)
            and _has_any_trade(db, str(portfolio.id))
        ):
            return {"status": "skipped", "reason": "not_first_session"}

    positions = _positions_map(portfolio)
    targets, prices, skip_reason = await _resolve_targets(owner_id, mdm, positions, portfolio.cash_balance, today)
    if targets is None:
        return {"status": "skipped", "reason": skip_reason}

    needed = sorted((set(positions) | {t for t, w in targets.items() if w > 0}) - set(prices))
    if needed:
        fetched, missing = await _fetch_fresh_prices(mdm, needed)
        if missing:
            logger.warning("Allocation book %s skipped: missing fresh quotes for %s", owner_id, missing)
            return {"status": "skipped", "reason": "missing_quote", "missing": missing}
        prices.update(fetched)

    plan = compute_rebalance_orders(
        positions=positions,
        prices=prices,
        cash=portfolio.cash_balance,
        targets=targets,
        slippage_bps=DEFAULT_SLIPPAGE_BPS,
    )
    if not plan["sales"] and not plan["buys"]:
        return {"status": "skipped", "reason": "no_orders", "targets": targets}

    if dry_run or not portfolio.id:
        return {
            "status": "dry_run",
            "decision_id": decision_id,
            "targets": targets,
            "sales": plan["sales"],
            "buys": plan["buys"],
            "remaining_cash": plan["remaining_cash"],
        }

    return await _execute_plan(db, portfolio, owner_id, plan, prices, decision_id, today)


async def run_allocation_books_task(
    owners: list[str] | tuple[str, ...] | None = None,
    dry_run: bool = False,
    now: datetime | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Evaluate and rebalance the mechanical ETF allocation books."""
    now_et = (now or datetime.now(UTC)).astimezone(EASTERN_TZ)
    if not dry_run and not force and not allocation_rebalance_window_open(now_et):
        logger.info(
            "Allocation books task skipped: outside 09:45-10:30 ET window (%s ET)",
            now_et.strftime("%Y-%m-%d %H:%M"),
        )
        return {"status": "skipped", "reason": "outside_rebalance_window", "dry_run": dry_run, "books": {}}

    db = get_db_client()
    mdm = MarketDataManager()
    today = now_et.date()
    target_owners = tuple(owners) if owners is not None else ALLOCATION_BOOK_OWNER_IDS

    results: dict[str, dict[str, Any]] = {}
    for owner_id in target_owners:
        try:
            results[owner_id] = await _run_single_book(owner_id, db, mdm, today, dry_run=dry_run, force=force)
        except Exception as exc:
            logger.exception("Allocation book %s failed", owner_id)
            results[owner_id] = {"status": "error", "reason": str(exc)}

    statuses = {r["status"] for r in results.values()}
    if "error" in statuses and len(statuses) == 1:
        overall = "error"
    elif "error" in statuses:
        overall = "partial"
    else:
        overall = "success"

    return {"status": overall, "dry_run": dry_run, "date": today.isoformat(), "books": results}
