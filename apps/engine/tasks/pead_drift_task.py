"""Post-Earnings Announcement Drift (PEAD) Scheduled Task.

Executes the PEAD systematic strategy:
1. Queries top-decile SUE candidates with clean Sloan accruals from `earnings_alpha_snapshots`.
2. Gathers fundamental surprise metrics and recent headlines into a candidate state card.
3. Submits typed admission questions to TypeSafe Jev via the OpenRouter Decisions API.
4. Executes rebalance orders against `sys-pead-drift` portfolio with position sizing and trailing stops.
"""

import argparse
import asyncio
import os
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

# Ensure apps/engine is in sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import httpx

from core.config import FMP_API_KEY, JEV_MODEL, OPENROUTER_API_KEY, logger
from core.db import get_db_client
from core.llm.openrouter_calls import DECISIONS_URL, post_decisions
from core.llm.pead_prompts import (
    PEAD_DEFAULT_CRITERIA,
    PEAD_JEV_INSTRUCTIONS,
    PEAD_JEV_QUESTION_KEY,
    PEAD_JEV_QUESTION_TYPE,
    PEAD_SHORT_CRITERIA,
)
from core.time_utils import EASTERN_TZ
from execution.pead_drift import (
    DEFAULT_MAX_HOLDING_DAYS,
    DEFAULT_MAX_HOLDINGS,
    DEFAULT_SLIPPAGE_BPS,
    DEFAULT_TRAILING_STOP_PCT,
    SYS_PEAD_DRIFT_OWNER_ID,
    compute_pead_rebalance_orders,
    evaluate_holding_exit,
    pead_rebalance_window_open,
    trading_days_between,
)
from execution.portfolio import Portfolio
from execution.system_shorts import (
    OpenShort,
    apply_open_shorts_to_metrics,
    can_afford_long_with_shorts,
    deployable_cash_for_portfolio,
    execute_short_cover,
    execute_short_entry,
    find_open_short_for_cover,
    load_open_shorts,
)


def fetch_current_price(client: httpx.Client, ticker: str, fmp_key: str) -> float:
    """Fetch real-time price for a ticker via FMP /stable/quote."""
    if not fmp_key:
        return 0.0
    url = f"https://financialmodelingprep.com/stable/quote?symbol={ticker.upper()}&apikey={fmp_key}"
    try:
        resp = client.get(url, timeout=10.0)
        if resp.status_code == 200 and resp.json():
            data = resp.json()
            if isinstance(data, list) and data:
                return float(data[0].get("price") or 0.0)
    except Exception as e:
        logger.debug(f"Failed to fetch FMP price for {ticker}: {e}")
    return 0.0


async def evaluate_candidate_with_jev(
    candidate: dict[str, Any],
    criteria: dict[str, str] | None = None,
    min_confidence: float = 70.0,
    model_name: str = JEV_MODEL,
) -> dict[str, Any]:
    """Evaluates an earnings candidate using TypeSafe Jev on the OpenRouter Decisions API."""
    key = OPENROUTER_API_KEY
    if not key:
        logger.warning("OPENROUTER_API_KEY is not set. Defaulting Jev evaluation to disqualified.")
        return {
            "is_qualified": False,
            "choice": "DISQUALIFIED",
            "confidence": 0.0,
            "probabilities": {},
        }

    ticker = str(candidate.get("ticker", "")).upper()
    crit = criteria or PEAD_DEFAULT_CRITERIA

    # Build dense financial surprise context for Jev state
    state = {
        "ticker": ticker,
        "sector": candidate.get("sector", "Unknown"),
        "report_date": str(candidate.get("report_date", "")),
        "actual_eps": candidate.get("actual_eps"),
        "estimated_eps": candidate.get("estimated_eps"),
        "eps_surprise": candidate.get("eps_surprise"),
        "revenue_surprise_pct": candidate.get("revenue_surprise_pct"),
        "sue_score": candidate.get("sue_score"),
        "sloan_accrual_ratio": candidate.get("sloan_accrual_ratio"),
        "is_sloan_accrual_clean": candidate.get("is_sloan_accrual_clean", True),
        "analyst_consensus": candidate.get("analyst_consensus", "Unknown"),
        "target_upside_pct": candidate.get("target_consensus_upside_pct"),
    }

    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model_name,
        "state": state,
        "questions": {
            PEAD_JEV_QUESTION_KEY: {
                "type": PEAD_JEV_QUESTION_TYPE,
                "instructions": PEAD_JEV_INSTRUCTIONS,
                "criteria": {
                    "QUALIFIED": crit.get("QUALIFIED", PEAD_DEFAULT_CRITERIA["QUALIFIED"]),
                    "DISQUALIFIED": crit.get("DISQUALIFIED", PEAD_DEFAULT_CRITERIA["DISQUALIFIED"]),
                },
            }
        },
    }

    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await post_decisions(
            client,
            url=DECISIONS_URL,
            headers=headers,
            payload=payload,
            model=model_name,
            purpose="engine:jev_decisions:pead",
            preview=ticker,
        )
        if resp.status_code != 200:
            logger.warning(f"OpenRouter Decisions error {resp.status_code} for {ticker}: {resp.text}")
            return {
                "is_qualified": False,
                "choice": "DISQUALIFIED",
                "confidence": 0.0,
                "probabilities": {},
            }
        data = resp.json()

    answers = data.get("answers", {})
    ans = answers.get(PEAD_JEV_QUESTION_KEY, {})
    choice = str(ans.get("choice", "DISQUALIFIED")).upper()
    probabilities = ans.get("probabilities", {})

    prob = float(probabilities.get(choice, ans.get("confidence", 0.5)))
    confidence = round(prob * 100.0, 1) if prob <= 1.0 else round(prob, 1)

    is_qualified = (choice == "QUALIFIED") and (confidence >= min_confidence)

    logger.info(f"Jev PEAD Decision for {ticker}: {choice} (Conf: {confidence:.1f}%, Qualified: {is_qualified})")

    return {
        "is_qualified": is_qualified,
        "choice": choice,
        "confidence": confidence,
        "probabilities": probabilities,
    }


def fetch_pead_candidates_for_evaluation(
    db: Any,
    min_sue: float = 2.0,
    max_days_since_report: int = 5,
    limit: int = 25,
) -> list[dict[str, Any]]:
    """Queries top-decile SUE candidates with clean accruals from Supabase."""
    try:
        res = (
            db.table("earnings_alpha_snapshots")
            .select("*")
            .gte("sue_score", min_sue)
            .lte("days_since_earnings_report", max_days_since_report)
            .order("snapshot_date", desc=True)
            .order("sue_score", desc=True)
            .limit(limit)
            .execute()
        )
        raw_candidates = res.data or []
        seen = set()
        deduped = []
        for cand in raw_candidates:
            ticker = (cand.get("ticker") or "").upper()
            if ticker and ticker not in seen:
                seen.add(ticker)
                deduped.append(cand)
        return deduped
    except Exception as e:
        logger.exception(f"Failed to fetch PEAD snapshot candidates: {e}")
        return []


def fetch_pead_short_candidates_for_evaluation(
    db: Any,
    max_sue: float = -2.0,
    max_days_since_report: int = 5,
    limit: int = 25,
) -> list[dict[str, Any]]:
    """Queries bottom-decile negative SUE candidates with clean accruals from Supabase."""
    try:
        res = (
            db.table("earnings_alpha_snapshots")
            .select("*")
            .lte("sue_score", max_sue)
            .lte("days_since_earnings_report", max_days_since_report)
            .order("snapshot_date", desc=True)
            .order("sue_score", desc=False)
            .limit(limit)
            .execute()
        )
        raw = getattr(res, "data", None)
        raw_candidates = raw if isinstance(raw, list) else []
        seen: set[str] = set()
        deduped: list[dict[str, Any]] = []
        for cand in raw_candidates:
            if not isinstance(cand, dict):
                continue
            ticker = (cand.get("ticker") or "").upper()
            if ticker and ticker not in seen:
                seen.add(ticker)
                deduped.append(cand)
        return deduped
    except Exception as e:
        logger.exception(f"Failed to fetch negative-SUE PEAD candidates: {e}")
        return []


def _parse_trade_date(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


def _long_entry_dates(db: Any, portfolio: Portfolio) -> dict[str, date]:
    """Date each held long last moved from flat to positive in the ledger."""
    res = (
        db.table("trades")
        .select("ticker, signal, quantity, executed_at")
        .eq("portfolio_id", str(portfolio.id))
        .order("executed_at")
        .execute()
    )
    rows = res.data if isinstance(getattr(res, "data", None), list) else []
    held = {str(t).upper() for t in portfolio.positions}
    remaining = {ticker: 0 for ticker in held}
    opened: dict[str, date] = {}
    for row in rows:
        ticker = str(row.get("ticker") or "").upper()
        if ticker not in held:
            continue
        signal = str(row.get("signal") or "").upper()
        quantity = int(row.get("quantity") or 0)
        if signal == "BUY":
            if remaining[ticker] <= 0:
                stamp = _parse_trade_date(row.get("executed_at"))
                if stamp is not None:
                    opened[ticker] = stamp
            remaining[ticker] += quantity
        elif signal == "SELL":
            remaining[ticker] = max(0, remaining[ticker] - quantity)
            if remaining[ticker] == 0:
                opened.pop(ticker, None)
    return opened


def _price_extremes(db: Any, opened: dict[str, date]) -> tuple[dict[str, float], dict[str, float]]:
    """Per-ticker peak high / trough low from daily bars strictly after the open date."""
    if not opened:
        return {}, {}
    res = (
        db.table("price_history")
        .select("ticker, high, low, fetched_at")
        .in_("ticker", sorted(opened))
        .gte("fetched_at", min(opened.values()).isoformat())
        .execute()
    )
    rows = res.data if isinstance(getattr(res, "data", None), list) else []
    peaks: dict[str, float] = {}
    troughs: dict[str, float] = {}
    for row in rows:
        ticker = str(row.get("ticker") or "").upper()
        opened_on = opened.get(ticker)
        if opened_on is None or str(row.get("fetched_at") or "")[:10] <= opened_on.isoformat():
            continue
        high = float(row.get("high") or 0.0)
        low = float(row.get("low") or 0.0)
        if high > 0:
            peaks[ticker] = max(peaks.get(ticker, 0.0), high)
        if low > 0:
            troughs[ticker] = min(troughs.get(ticker, low), low)
    return peaks, troughs


def _load_pead_holding_context(
    db: Any,
    portfolio: Portfolio,
    open_shorts: list[OpenShort],
    today: date | None = None,
) -> dict[str, dict[str, Any]]:
    """Per-ticker holding age (trading days) and post-entry price extremes for the exit rules."""
    if not getattr(portfolio, "id", None):
        return {}
    today = today or datetime.now(ZoneInfo("America/New_York")).date()
    opened = _long_entry_dates(db, portfolio)
    peaks, troughs = _price_extremes(db, opened)
    context: dict[str, dict[str, Any]] = {}
    for ticker, pos in portfolio.positions.items():
        key = str(ticker).upper()
        entry_price = float(pos.average_cost_basis)
        opened_on = opened.get(key)
        context[key] = {
            "holding_days": trading_days_between(opened_on, today) if opened_on else 0,
            "peak_price": max(entry_price, peaks.get(key, 0.0)),
            "trough_price": min(entry_price, troughs.get(key, entry_price)),
        }
    short_opened = {s.ticker.upper(): _parse_trade_date(getattr(s, "executed_at", None)) for s in open_shorts}
    short_peaks, short_troughs = _price_extremes(db, {k: v for k, v in short_opened.items() if v})
    for short in open_shorts:
        key = short.ticker.upper()
        entry_price = float(short.entry_price)
        opened_on = short_opened.get(key)
        context.setdefault(
            key,
            {
                "holding_days": trading_days_between(opened_on, today) if opened_on else 0,
                "peak_price": max(entry_price, short_peaks.get(key, 0.0)),
                "trough_price": min(entry_price, short_troughs.get(key, entry_price)),
            },
        )
    return context


async def _refresh_pead_history(db: Any, portfolio: Portfolio, open_shorts: list[OpenShort]) -> None:
    """Ensure held tickers have daily bars up to today for the peak/trough stop.

    The scheduled history sync covers benchmarks and macro tickers only, so an equity held
    by PEAD has no ``price_history`` bars unless some other job happened to fetch it. The
    market-data cache serves bars that are at most four days old without a provider call
    and fetches the rest, so this costs one local read per holding per run.
    """
    if not getattr(portfolio, "id", None):
        return
    today = datetime.now(ZoneInfo("America/New_York")).date()
    opened = _long_entry_dates(db, portfolio)
    windows: dict[str, int] = {}
    for ticker in portfolio.positions:
        key = str(ticker).upper()
        opened_on = opened.get(key)
        windows[key] = max((today - opened_on).days + 5 if opened_on else 0, 14)
    for short in open_shorts:
        key = short.ticker.upper()
        opened_on = _parse_trade_date(getattr(short, "executed_at", None))
        span = max((today - opened_on).days + 5 if opened_on else 0, 14)
        windows[key] = max(windows.get(key, 0), span)
    if not windows:
        return

    from execution.market_data import MarketDataManager

    mdm = MarketDataManager()
    for ticker, days in windows.items():
        try:
            await mdm.get_history(ticker, days=days)
        except Exception as e:
            logger.warning(f"PEAD history refresh failed for {ticker}: {e}")


def _evaluate_pead_holdings(
    client: Any,
    portfolio: Portfolio,
    open_shorts: list[OpenShort],
    *,
    max_holding_days: int,
    trailing_stop_pct: float,
    holding_context: dict[str, dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]], dict[str, float]]:
    """Evaluate active long and short PEAD holdings for exit triggers."""
    current_holdings: list[dict[str, Any]] = []
    holding_evaluations: dict[str, dict[str, Any]] = {}
    current_prices: dict[str, float] = {}
    context = holding_context or {}

    entries: list[dict[str, Any]] = []
    for ticker, pos in list(portfolio.positions.items()):
        extra = context.get(str(ticker).upper())
        entry = {
            "ticker": ticker,
            "side": "LONG",
            "shares": pos.quantity,
            "entry_price": pos.average_cost_basis,
            "holding_days": int(extra.get("holding_days", 1)) if extra is not None else 1,
        }
        if extra:
            entry["peak_price"] = extra.get("peak_price", pos.average_cost_basis)
            entry["trough_price"] = extra.get("trough_price", pos.average_cost_basis)
        entries.append(entry)
    for short in open_shorts:
        extra = context.get(short.ticker.upper())
        entry = {
            "ticker": short.ticker,
            "side": "SHORT",
            "trade_id": short.trade_id,
            "shares": short.quantity,
            "entry_price": short.entry_price,
            "holding_days": int(extra["holding_days"]) if extra is not None else short.holding_days(),
        }
        if extra:
            entry["peak_price"] = extra.get("peak_price", short.entry_price)
            entry["trough_price"] = extra.get("trough_price", short.entry_price)
        entries.append(entry)

    for entry in entries:
        ticker = entry["ticker"]
        price = fetch_current_price(client, ticker, FMP_API_KEY)
        current_p = price if price > 0 else float(entry["entry_price"])
        current_prices[ticker] = current_p
        holding_info = {
            **entry,
            "current_price": current_p,
            "cost_basis": float(entry["entry_price"]),
        }
        current_holdings.append(holding_info)
        should_exit, reason = evaluate_holding_exit(
            holding_info,
            current_price=current_p,
            max_holding_days=max_holding_days,
            trailing_stop_pct=trailing_stop_pct,
        )
        holding_evaluations[ticker] = {"should_exit": should_exit, "reason": reason}

    return current_holdings, holding_evaluations, current_prices


async def _execute_pead_plan(
    db: Any,
    portfolio: Portfolio,
    plan: dict[str, Any],
    open_shorts: list[OpenShort],
    current_prices: dict[str, float],
) -> None:
    """Execute PEAD SELL/COVER/BUY/SHORT orders and persist metrics and daily snapshot."""
    remaining_shorts = list(open_shorts)
    exits_ok = True

    for sale in plan["sales"]:
        ticker = sale["ticker"]
        shares = sale["shares"]
        exec_p = sale["execution_price"]
        trade_id = await portfolio.execute_trade(
            ticker=ticker,
            quantity=shares,
            price=exec_p,
            signal="SELL",
            current_prices=current_prices,
            skip_alpaca_mirror=False,
            reason=sale.get("reason") or f"PEAD exit for {ticker}",
            reasoning_source="mechanical",
        )
        if not trade_id:
            logger.error(f"PEAD SELL {shares} {ticker} failed; aborting dependent entries")
            exits_ok = False
            break
        logger.info(f"PEAD Executed SELL {shares} {ticker} @ {exec_p:.2f} ({sale['reason']})")

    if exits_ok:
        for cover in plan.get("covers") or []:
            ticker = cover["ticker"]
            open_short = find_open_short_for_cover(cover, remaining_shorts)
            if not open_short:
                continue
            exec_p = cover["execution_price"]
            current_prices[ticker] = exec_p
            cover_id = await execute_short_cover(
                db,
                portfolio,
                open_short=open_short,
                price=exec_p,
                reason=cover["reason"],
                reasoning_source="mechanical",
                skip_alpaca_mirror=False,
            )
            if not cover_id:
                logger.error(f"PEAD COVER {open_short.quantity} {ticker} failed; aborting dependent entries")
                exits_ok = False
                break
            remaining_shorts = [s for s in remaining_shorts if s.trade_id != open_short.trade_id]
            logger.info(f"PEAD Executed COVER {open_short.quantity} {ticker} @ {exec_p:.2f} ({cover['reason']})")

    if exits_ok:
        for buy in plan["buys"]:
            ticker = buy["ticker"]
            shares = buy["shares"]
            exec_p = buy["execution_price"]
            if not can_afford_long_with_shorts(
                portfolio.cash_balance,
                remaining_shorts,
                shares=shares,
                price=exec_p,
            ):
                logger.warning(f"PEAD skipped BUY {shares} {ticker} @ {exec_p:.2f}: exceeds deployable cash")
                continue
            current_prices[ticker] = exec_p
            trade_id = await portfolio.execute_trade(
                ticker=ticker,
                quantity=shares,
                price=exec_p,
                signal="BUY",
                current_prices=current_prices,
                skip_alpaca_mirror=False,
                reason=f"PEAD Positive SUE Entry (SUE: {buy['sue_score']})",
                reasoning_source="mechanical",
            )
            if trade_id:
                logger.info(f"PEAD Executed BUY {shares} {ticker} @ {exec_p:.2f} (SUE: {buy['sue_score']})")

        for short_leg in plan.get("shorts") or []:
            ticker = short_leg["ticker"]
            shares = short_leg["shares"]
            exec_p = short_leg["execution_price"]
            current_prices[ticker] = exec_p
            trade_id = await execute_short_entry(
                db,
                portfolio,
                ticker=ticker,
                quantity=shares,
                price=exec_p,
                reason=f"PEAD Negative SUE Short (SUE: {short_leg['sue_score']})",
                reasoning_source="mechanical",
                skip_alpaca_mirror=False,
                open_shorts=remaining_shorts,
            )
            if trade_id:
                remaining_shorts.append(
                    OpenShort(trade_id=trade_id, ticker=ticker, quantity=shares, entry_price=exec_p)
                )
                logger.info(f"PEAD Executed SHORT {shares} {ticker} @ {exec_p:.2f} (SUE: {short_leg['sue_score']})")

    portfolio.calculate_reg_t_metrics(current_prices)
    apply_open_shorts_to_metrics(portfolio, remaining_shorts, current_prices)
    await portfolio.save_metrics()

    today_str = datetime.now(EASTERN_TZ).date().isoformat()
    total_equity = portfolio.total_equity
    db.table("portfolio_performance").upsert(
        {
            "portfolio_id": str(portfolio.id),
            "date": today_str,
            "total_equity": total_equity,
            "cash_balance": portfolio.cash_balance,
            "buying_power": portfolio.metrics.buying_power if portfolio.metrics else portfolio.cash_balance,
            "sma": portfolio.sma,
            "realized": portfolio.metrics.realized if portfolio.metrics else total_equity,
        },
        on_conflict="portfolio_id,date",
    ).execute()


PEAD_RUN_STATE_PATH = Path("/tmp/pead_drift_last_run.date")


def _has_completed_pead_session(session_day: str) -> bool:
    try:
        return PEAD_RUN_STATE_PATH.is_file() and PEAD_RUN_STATE_PATH.read_text(encoding="utf-8").strip() == session_day
    except OSError:
        logger.exception("Failed reading PEAD run state file %s", PEAD_RUN_STATE_PATH)
        return False


def _record_completed_pead_session(session_day: str) -> None:
    try:
        PEAD_RUN_STATE_PATH.write_text(session_day, encoding="utf-8")
    except OSError:
        logger.exception("Failed writing PEAD run state file %s", PEAD_RUN_STATE_PATH)


async def run_pead_drift_task(
    dry_run: bool = False,
    max_holdings: int = DEFAULT_MAX_HOLDINGS,
    max_holding_days: int = DEFAULT_MAX_HOLDING_DAYS,
    min_sue: float = 2.0,
    min_confidence: float = 70.0,
    trailing_stop_pct: float = DEFAULT_TRAILING_STOP_PCT,
    now: datetime | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Runs the systematic PEAD Drift strategy.

    Live runs execute only inside the 09:35-10:35 ET morning window on a trading
    day; `dry_run` stays available for inspection and never trades.
    """
    now_et = (now or datetime.now(UTC)).astimezone(EASTERN_TZ)
    session_day = now_et.date().isoformat()
    if not dry_run and not pead_rebalance_window_open(now_et):
        logger.info(
            "PEAD Drift Task skipped: outside the 09:35-10:35 ET rebalance window (%s ET)",
            now_et.strftime("%Y-%m-%d %H:%M"),
        )
        return {"status": "skipped", "reason": "outside_pead_rebalance_window", "dry_run": dry_run}
    if not dry_run and not force and _has_completed_pead_session(session_day):
        logger.info("PEAD Drift Task skipped: already ran for %s ET", session_day)
        return {"status": "skipped", "reason": "already_ran_today", "session_day": session_day, "dry_run": dry_run}

    logger.info(
        f"Starting PEAD Drift Task (Dry Run: {dry_run}, Max Holdings: {max_holdings}, "
        f"Holding Days: {max_holding_days}, Min SUE: {min_sue}, Min Jev Conf: {min_confidence}%)"
    )

    portfolio = Portfolio(SYS_PEAD_DRIFT_OWNER_ID)
    await portfolio.initialize()

    db = get_db_client()
    open_shorts = load_open_shorts(db, portfolio.id) if (db and portfolio.id) else []
    open_short_tickers = {s.ticker for s in open_shorts}

    await _refresh_pead_history(db, portfolio, open_shorts)
    with httpx.Client(timeout=15.0) as client:
        holding_context = _load_pead_holding_context(db, portfolio, open_shorts)
        current_holdings, holding_evaluations, current_prices = _evaluate_pead_holdings(
            client,
            portfolio,
            open_shorts,
            max_holding_days=max_holding_days,
            trailing_stop_pct=trailing_stop_pct,
            holding_context=holding_context,
        )

        long_candidates = fetch_pead_candidates_for_evaluation(
            db=db, min_sue=min_sue, max_days_since_report=5, limit=20
        )
        short_candidates = fetch_pead_short_candidates_for_evaluation(
            db=db, max_sue=-abs(min_sue), max_days_since_report=5, limit=20
        )

        qualified_candidates: list[dict[str, Any]] = []
        seen_entry_tickers: set[str] = set()
        for signal, cands, criteria in (
            ("BUY", long_candidates, PEAD_DEFAULT_CRITERIA),
            ("SHORT", short_candidates, PEAD_SHORT_CRITERIA),
        ):
            for cand in cands:
                ticker = (cand.get("ticker") or "").upper()
                if (
                    not ticker
                    or ticker in seen_entry_tickers
                    or ticker in portfolio.positions
                    or ticker in open_short_tickers
                ):
                    continue

                jev_res = await evaluate_candidate_with_jev(cand, criteria=criteria, min_confidence=min_confidence)
                if jev_res.get("is_qualified"):
                    seen_entry_tickers.add(ticker)
                    price = fetch_current_price(client, ticker, FMP_API_KEY)
                    if price <= 0:
                        logger.warning(f"PEAD skipped {signal} {ticker}: no live price available (price={price})")
                        continue
                    current_prices[ticker] = price

                    qualified_candidates.append(
                        {
                            "ticker": ticker,
                            "signal": signal,
                            "price": price,
                            "sue_score": cand.get("sue_score", 0.0),
                            "jev_confidence": jev_res.get("confidence", 0.0),
                        }
                    )

    deployable_cash = deployable_cash_for_portfolio(portfolio.cash_balance, open_shorts)
    plan = compute_pead_rebalance_orders(
        current_holdings=current_holdings,
        holding_evaluations=holding_evaluations,
        qualified_candidates=qualified_candidates,
        available_cash=deployable_cash,
        max_holdings=max_holdings,
        slippage_bps=DEFAULT_SLIPPAGE_BPS,
    )

    if not dry_run and portfolio.id:
        await _execute_pead_plan(db, portfolio, plan, open_shorts, current_prices)
        _record_completed_pead_session(session_day)

    return {
        "status": "success",
        "dry_run": dry_run,
        "sales": plan["sales"],
        "covers": plan.get("covers") or [],
        "retained": plan["retained"],
        "buys": plan["buys"],
        "shorts": plan.get("shorts") or [],
        "freed_cash": plan["freed_cash"],
        "remaining_cash": plan["remaining_cash"],
    }


def main():
    parser = argparse.ArgumentParser(description="PEAD Drift Strategy Task")
    parser.add_argument("--dry-run", action="store_true", help="Simulate execution without modifying DB")
    parser.add_argument("--max-holdings", type=int, default=DEFAULT_MAX_HOLDINGS, help="Target max holdings")
    parser.add_argument("--holding-days", type=int, default=DEFAULT_MAX_HOLDING_DAYS, help="Max holding days")
    parser.add_argument("--min-sue", type=float, default=2.0, help="Minimum SUE score threshold")
    parser.add_argument("--min-confidence", type=float, default=70.0, help="Minimum Jev confidence threshold")
    args = parser.parse_args()

    asyncio.run(
        run_pead_drift_task(
            dry_run=args.dry_run,
            max_holdings=args.max_holdings,
            max_holding_days=args.holding_days,
            min_sue=args.min_sue,
            min_confidence=args.min_confidence,
        )
    )


if __name__ == "__main__":
    main()
