"""Isolated open-entry and close-settlement execution for Phase 2 swarm predictor books.

Executes cash-only longs (`Portfolio.execute_trade(..., skip_alpaca_mirror=True)`) and
virtual shorts (`execute_short_entry` / `execute_short_cover` with `skip_alpaca_mirror=True`
and `reasoning_source='swarm'`) strictly inside `cohort='swarm'` portfolios, and stamps
directional accuracy + Brier scores back onto `public.swarm_predictions`.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any

from core.config import logger
from core.db import get_db_client
from core.time_utils import EASTERN_TZ
from execution.market_data import MarketDataManager
from execution.portfolio import Portfolio
from execution.system_shorts import execute_short_cover, execute_short_entry, load_open_shorts
from swarm.roster import SWARM_COHORT, SwarmLane
from trading.market_calendar import get_market_calendar


def _is_trading_day(day: date) -> bool:
    return get_market_calendar().session_for(day) is not None


def _is_last_trading_day_of_week(day: date) -> bool:
    if not _is_trading_day(day):
        return False
    remaining = 4 - day.weekday()
    return all(not _is_trading_day(day + timedelta(days=offset)) for offset in range(1, max(0, remaining) + 1))


def compute_prediction_score(
    *,
    lane: str,
    direction: str,
    confidence: float,
    actual_return_pct: float,
) -> tuple[bool | None, float | None]:
    """Compute `(is_correct, brier_score)` for directional or long/short spread predictions."""
    conf_p = max(0.0, min(1.0, float(confidence) / 100.0))
    if direction == "HOLD":
        return None, None
    if lane in (SwarmLane.DAILY_SPY.value, SwarmLane.DAILY_TLT.value):
        y_up = 1.0 if actual_return_pct > 0 else 0.0
        p_up = conf_p if direction == "UP" else (1.0 - conf_p)
        is_correct = (actual_return_pct > 0) if direction == "UP" else (actual_return_pct < 0)
        return is_correct, round((p_up - y_up) ** 2, 4)
    is_correct = actual_return_pct > 0
    y = 1.0 if is_correct else 0.0
    return is_correct, round((conf_p - y) ** 2, 4)


def _extract_legs_for_prediction(pred: dict[str, Any]) -> tuple[list[str], list[str]]:
    """Return `(long_tickers, short_tickers)` implied by a `swarm_predictions` row."""
    lane = str(pred.get("lane") or "")
    direction = str(pred.get("direction") or "HOLD").upper()
    payload = pred.get("payload_json") if isinstance(pred.get("payload_json"), dict) else {}

    if lane in (SwarmLane.DAILY_SPY.value, SwarmLane.DAILY_TLT.value):
        sym = str(pred.get("ticker") or ("SPY" if lane == SwarmLane.DAILY_SPY.value else "TLT")).upper()
        if direction == "UP":
            return [sym], []
        if direction == "DOWN":
            return [], [sym]
        return [], []

    if lane == SwarmLane.DAILY_PICKS.value:
        longs = [str(t).upper() for t in (payload.get("up_tickers") or []) if str(t).strip()]
        shorts = [str(t).upper() for t in (payload.get("down_tickers") or []) if str(t).strip()]
        return longs, shorts

    if lane == SwarmLane.WEEKLY_SECTOR.value:
        best = str(payload.get("best_sector") or pred.get("ticker") or "").upper().strip()
        worst = str(payload.get("worst_sector") or "").upper().strip()
        return ([best] if best else []), ([worst] if worst and worst != best else [])

    return [], []


async def _fetch_price_map(market_data: MarketDataManager, tickers: set[str]) -> dict[str, float]:
    if not tickers:
        return {}
    quotes = await market_data.get_quotes(sorted(tickers), force_refresh=True)
    return {t: float(q.price) for t, q in quotes.items() if q and q.exists and float(q.price) > 0}


async def _enter_prediction_book(
    sb_client: Any,
    pred: dict[str, Any],
    price_map: dict[str, float],
    *,
    dry_run: bool,
) -> dict[str, Any]:
    owner_id = str(pred["owner_id"])
    longs, shorts = _extract_legs_for_prediction(pred)
    if not longs and not shorts:
        if not dry_run:
            sb_client.table("swarm_predictions").update({"status": "flat"}).eq("id", pred["id"]).execute()
        return {"owner_id": owner_id, "status": "flat", "trades": 0}

    if dry_run:
        return {"owner_id": owner_id, "status": "entered", "longs": longs, "shorts": shorts, "dry_run": True}

    portfolio = Portfolio(owner_id=owner_id, cohort=SWARM_COHORT)
    await portfolio.initialize()
    equity = max(0.0, float(portfolio.total_equity))
    long_sleeve = equity * (0.5 if shorts else 1.0)
    short_sleeve = equity * (0.5 if longs else 1.0)

    entry_prices: dict[str, float] = {}
    trades_done = 0

    for sym in longs:
        px = price_map.get(sym, 0.0)
        if px <= 0:
            continue
        budget = min(float(portfolio.cash_balance), long_sleeve / max(1, len(longs)))
        qty = int(budget // px)
        if qty <= 0:
            continue
        tid = await portfolio.execute_trade(
            ticker=sym,
            quantity=qty,
            price=px,
            signal="BUY",
            current_prices=price_map,
            reason=f"Swarm predictor entry ({pred['lane']} {pred['target_date']})",
            reasoning_source="swarm",
            skip_alpaca_mirror=True,
        )
        if tid:
            entry_prices[sym] = px
            trades_done += 1

    for sym in shorts:
        px = price_map.get(sym, 0.0)
        if px <= 0:
            continue
        qty = int((short_sleeve / max(1, len(shorts))) // px)
        if qty <= 0:
            continue
        tid = await execute_short_entry(
            sb_client,
            portfolio,
            ticker=sym,
            quantity=qty,
            price=px,
            reason=f"Swarm predictor short entry ({pred['lane']} {pred['target_date']})",
            reasoning_source="swarm",
            skip_alpaca_mirror=True,
        )
        if tid:
            entry_prices[sym] = px
            trades_done += 1

    payload = dict(pred.get("payload_json") or {}) if isinstance(pred.get("payload_json"), dict) else {}
    payload["entry_prices"] = entry_prices
    primary_sym = str(pred.get("ticker") or "").upper()
    primary_entry = entry_prices.get(primary_sym) or (next(iter(entry_prices.values())) if entry_prices else None)

    sb_client.table("swarm_predictions").update(
        {
            "status": "entered" if trades_done > 0 else "flat",
            "entry_price": primary_entry,
            "payload_json": payload,
        }
    ).eq("id", pred["id"]).execute()

    return {"owner_id": owner_id, "status": "entered" if trades_done > 0 else "flat", "trades": trades_done}


async def run_swarm_predictor_entry(
    *,
    target_date: date | None = None,
    dry_run: bool = False,
    force: bool = False,
) -> list[dict[str, Any]]:
    """Open cash/virtual-short paper legs for all `pending` swarm predictions on `target_date`."""
    sb = get_db_client()
    day = target_date or datetime.now(EASTERN_TZ).date()
    if not force and not _is_trading_day(day):
        logger.info("Skipping swarm-predict-entry on non-trading day %s", day.isoformat())
        return []
    t_date = day.isoformat()
    res = sb.table("swarm_predictions").select("*").eq("target_date", t_date).eq("status", "pending").execute()
    rows = list(getattr(res, "data", None) or [])
    if not rows:
        return []

    tickers: set[str] = set()
    for row in rows:
        longs, shorts = _extract_legs_for_prediction(row)
        tickers.update(longs)
        tickers.update(shorts)

    price_map = await _fetch_price_map(MarketDataManager(), tickers)
    results = []
    for row in rows:
        try:
            results.append(await _enter_prediction_book(sb, row, price_map, dry_run=dry_run))
        except Exception as exc:
            logger.exception("Swarm predictor entry failed for %s", row.get("owner_id"))
            results.append({"owner_id": row.get("owner_id"), "status": "error", "error": str(exc)})
    return results


def _compute_realized_return_pct(
    pred: dict[str, Any],
    entry_prices: dict[str, float],
    exit_prices: dict[str, float],
) -> float:
    lane = str(pred.get("lane") or "")
    longs, shorts = _extract_legs_for_prediction(pred)

    if lane in (SwarmLane.DAILY_SPY.value, SwarmLane.DAILY_TLT.value):
        sym = str(pred.get("ticker") or ("SPY" if lane == SwarmLane.DAILY_SPY.value else "TLT")).upper()
        ep = float(entry_prices.get(sym) or pred.get("entry_price") or 0.0)
        xp = float(exit_prices.get(sym) or 0.0)
        if ep > 0 and xp > 0:
            return round(((xp / ep) - 1.0) * 100.0, 4)
        return 0.0

    long_rets = [
        ((exit_prices[s] / entry_prices[s]) - 1.0) * 100.0
        for s in longs
        if entry_prices.get(s, 0.0) > 0 and exit_prices.get(s, 0.0) > 0
    ]
    short_rets = [
        ((entry_prices[s] - exit_prices[s]) / entry_prices[s]) * 100.0
        for s in shorts
        if entry_prices.get(s, 0.0) > 0 and exit_prices.get(s, 0.0) > 0
    ]
    avg_long = sum(long_rets) / len(long_rets) if long_rets else 0.0
    avg_short = sum(short_rets) / len(short_rets) if short_rets else 0.0
    if long_rets and short_rets:
        return round((avg_long + avg_short) / 2.0, 4)
    return round(avg_long + avg_short, 4)


async def _settle_prediction_book(
    sb_client: Any,
    pred: dict[str, Any],
    price_map: dict[str, float],
    *,
    today_iso: str,
    dry_run: bool,
) -> dict[str, Any]:
    owner_id = str(pred["owner_id"])
    payload = dict(pred.get("payload_json") or {}) if isinstance(pred.get("payload_json"), dict) else {}
    entry_prices = {str(k).upper(): float(v) for k, v in (payload.get("entry_prices") or {}).items() if float(v) > 0}
    longs, shorts = _extract_legs_for_prediction(pred)

    if dry_run:
        return {"owner_id": owner_id, "status": "settled", "dry_run": True}

    portfolio = Portfolio(owner_id=owner_id, cohort=SWARM_COHORT)
    await portfolio.initialize()

    exit_prices: dict[str, float] = {}
    trades_closed = 0
    failed_closes = 0

    for sym in list(portfolio.positions.keys()):
        pos = portfolio.positions[sym]
        if pos.quantity <= 0:
            continue
        px = float(price_map.get(sym) or 0.0)
        if px <= 0:
            failed_closes += 1
            continue
        tid = await portfolio.execute_trade(
            ticker=sym,
            quantity=pos.quantity,
            price=px,
            signal="SELL",
            current_prices=price_map,
            reason=f"Swarm predictor close exit ({pred['lane']} {pred['target_date']})",
            reasoning_source="swarm",
            skip_alpaca_mirror=True,
        )
        if tid:
            exit_prices[sym] = px
            trades_closed += 1
        else:
            failed_closes += 1

    open_shorts = load_open_shorts(sb_client, portfolio.id) if portfolio.id else []
    for short_lot in open_shorts:
        px = float(price_map.get(short_lot.ticker) or 0.0)
        if px <= 0:
            failed_closes += 1
            continue
        cid = await execute_short_cover(
            sb_client,
            portfolio,
            open_short=short_lot,
            price=px,
            reason=f"Swarm predictor short cover ({pred['lane']} {pred['target_date']})",
            reasoning_source="swarm",
            skip_alpaca_mirror=True,
        )
        if cid:
            exit_prices[short_lot.ticker] = px
            trades_closed += 1
        else:
            failed_closes += 1

    if failed_closes > 0:
        logger.error(
            "Swarm predictor exit had %d failed close leg(s) for %s; leaving prediction entered to avoid equity corruption",
            failed_closes,
            owner_id,
        )
        return {
            "owner_id": owner_id,
            "status": "partial_exit_error",
            "trades_closed": trades_closed,
            "failed_closes": failed_closes,
        }

    for sym in set(longs + shorts):
        if sym not in exit_prices and price_map.get(sym, 0.0) > 0:
            exit_prices[sym] = price_map[sym]

    actual_ret = _compute_realized_return_pct(pred, entry_prices, exit_prices)
    is_correct, brier = compute_prediction_score(
        lane=str(pred["lane"]),
        direction=str(pred["direction"]),
        confidence=float(pred.get("confidence") or 50.0),
        actual_return_pct=actual_ret,
    )
    payload["exit_prices"] = exit_prices
    primary_sym = str(pred.get("ticker") or "").upper()
    primary_exit = exit_prices.get(primary_sym) or (next(iter(exit_prices.values())) if exit_prices else None)

    sb_client.table("swarm_predictions").update(
        {
            "status": "settled",
            "exit_price": primary_exit,
            "actual_return_pct": actual_ret,
            "is_correct": is_correct,
            "brier_score": brier,
            "payload_json": payload,
            "settled_at": datetime.now(UTC).isoformat(),
        }
    ).eq("id", pred["id"]).execute()

    if portfolio.id:
        cash = float(portfolio.cash_balance)
        sb_client.table("portfolios").update(
            {
                "cash_balance": cash,
                "total_equity": cash,
                "buying_power": cash,
                "excess_liquidity": cash,
                "sma": cash,
                "last_updated_at": datetime.now(UTC).isoformat(),
            }
        ).eq("id", str(portfolio.id)).execute()
        sb_client.table("portfolio_performance").upsert(
            {
                "portfolio_id": str(portfolio.id),
                "date": today_iso,
                "total_equity": cash,
                "cash_balance": cash,
                "buying_power": cash,
                "sma": cash,
            },
            on_conflict="portfolio_id,date",
        ).execute()

    return {
        "owner_id": owner_id,
        "status": "settled",
        "trades_closed": trades_closed,
        "actual_return_pct": actual_ret,
        "is_correct": is_correct,
        "brier_score": brier,
    }


async def run_swarm_predictor_exit(
    *,
    as_of: date | None = None,
    include_weekly: bool | None = None,
    dry_run: bool = False,
    force: bool = False,
) -> list[dict[str, Any]]:
    """Close and settle entered swarm predictor positions (daily at close, weekly on last trading day)."""
    sb = get_db_client()
    today = as_of or datetime.now(EASTERN_TZ).date()
    if not force and not _is_trading_day(today):
        logger.info("Skipping swarm-predict-exit on non-trading day %s", today.isoformat())
        return []
    settle_weekly = _is_last_trading_day_of_week(today) if include_weekly is None else include_weekly

    res = sb.table("swarm_predictions").select("*").eq("status", "entered").execute()
    rows = list(getattr(res, "data", None) or [])
    due_rows = [
        r
        for r in rows
        if (str(r.get("lane")) != SwarmLane.WEEKLY_SECTOR.value)
        or settle_weekly
        or ((today - date.fromisoformat(str(r["target_date"])[:10])).days >= 4)
    ]
    if not due_rows:
        return []

    tickers: set[str] = set()
    for row in due_rows:
        longs, shorts = _extract_legs_for_prediction(row)
        tickers.update(longs)
        tickers.update(shorts)

    price_map = await _fetch_price_map(MarketDataManager(), tickers)
    results = []
    for row in due_rows:
        try:
            results.append(
                await _settle_prediction_book(sb, row, price_map, today_iso=today.isoformat(), dry_run=dry_run)
            )
        except Exception as exc:
            logger.exception("Swarm predictor exit failed for %s", row.get("owner_id"))
            results.append({"owner_id": row.get("owner_id"), "status": "error", "error": str(exc)})
    return results
