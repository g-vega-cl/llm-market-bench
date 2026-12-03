"""Daily Options Max Pain Systematic Task.

Executes the Daily Index Max Pain pinning strategy:
1. Queries 0DTE options chain metrics and Max Pain strikes for SPY and QQQ via MassiveOptionsClient.
2. Identifies mean-reversion discount opportunities where spot price trades below today's strike.
3. Submits typed admission questions to TypeSafe Jev via the OpenRouter Decisions API.
4. Executes rebalance orders against `sys-max-pain` portfolio with 0.01% (1 bps) slippage,
   profit target strike touches, and 3:50 PM market-on-close liquidations.
"""

import argparse
import asyncio
import os
import sys
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

# Ensure apps/engine is in sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import httpx

from core.config import FMP_API_KEY, JEV_MODEL, OPENROUTER_API_KEY, logger
from core.db import get_supabase_client
from core.llm.max_pain_prompts import (
    MAX_PAIN_DEFAULT_CRITERIA,
    MAX_PAIN_JEV_INSTRUCTIONS,
    MAX_PAIN_JEV_QUESTION_KEY,
    MAX_PAIN_JEV_QUESTION_TYPE,
)
from core.llm.openrouter_calls import DECISIONS_URL, post_decisions
from execution.max_pain import (
    DEFAULT_ADVERSE_STOP_PCT,
    DEFAULT_MAX_HOLDINGS,
    DEFAULT_MAX_PAIN_SLIPPAGE_BPS,
    DEFAULT_TARGET_PROXIMITY_PCT,
    SYS_MAX_PAIN_OWNER_ID,
    compute_max_pain_rebalance_orders,
    evaluate_max_pain_holding_exit,
)
from execution.max_pain_history import build_attempt, record_max_pain_history
from execution.portfolio import Portfolio
from execution.providers.alpaca_max_pain import get_verified_max_pain

DEFAULT_TARGET_TICKERS: tuple[str, ...] = ("SPY", "QQQ")


def fetch_current_price(client: httpx.Client, ticker: str, fmp_key: str) -> float:
    """Fetch real-time price for an index ticker via FMP /stable/quote."""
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


def fetch_quote_snapshot(client: httpx.Client, ticker: str, fmp_key: str) -> dict[str, float]:
    """Fetch real-time price, session high, and session low for an index ticker via FMP /stable/quote."""
    if not fmp_key:
        return {"price": 0.0, "day_high": 0.0, "day_low": 0.0}
    url = f"https://financialmodelingprep.com/stable/quote?symbol={ticker.upper()}&apikey={fmp_key}"
    try:
        resp = client.get(url, timeout=10.0)
        if resp.status_code == 200 and resp.json():
            data = resp.json()
            if isinstance(data, list) and data:
                row = data[0]
                price = float(row.get("price") or 0.0)
                day_high = float(row.get("dayHigh") or price)
                day_low = float(row.get("dayLow") or price)
                return {"price": price, "day_high": max(price, day_high), "day_low": day_low}
    except Exception as e:
        logger.debug(f"Failed to fetch FMP quote snapshot for {ticker}: {e}")
    return {"price": 0.0, "day_high": 0.0, "day_low": 0.0}


def has_entered_today(portfolio_id: Any, ticker: str, today_et: str) -> bool:
    """Check whether sys-max-pain has already executed a BUY trade for ticker on today_et."""
    if not portfolio_id or str(portfolio_id).startswith("mock-"):
        return False
    try:
        sb = get_supabase_client()
        if not sb:
            return False
        res = (
            sb.table("trades")
            .select("id")
            .eq("portfolio_id", str(portfolio_id))
            .eq("ticker", ticker.upper())
            .eq("signal", "BUY")
            .gte("executed_at", f"{today_et}T00:00:00Z")
            .limit(1)
            .execute()
        )
        return bool(res.data)
    except Exception as e:
        logger.debug(f"Could not check same-day entry history for {ticker}: {e}")
        return False


async def fetch_max_pain_snapshot(ticker: str, min_dte: int = 0) -> dict[str, Any] | None:
    """Retrieve Max Pain from the full Alpaca open-interest chain for the nearest expiration.

    Returns None (so the strategy sits out) rather than trading on a thin or unavailable chain.
    The free-tier Massive sample (~4 contracts) and its cached copies are deliberately not used.
    """
    verified = await get_verified_max_pain(ticker, min_dte=min_dte)
    if not verified:
        logger.warning(f"Max Pain skip {ticker}: data_insufficient (no verified Alpaca open-interest chain).")
        return None
    return {
        "max_pain": verified["max_pain"],
        "expiration": verified["expiration"],
        "put_call_oi_ratio": verified.get("put_call_oi_ratio"),
        "total_contracts_analyzed": verified.get("n_contracts"),
        "oi_date": verified.get("open_interest_date"),
        "oi_age_days": verified.get("open_interest_age_days"),
        "n_strikes": verified.get("n_strikes"),
        "n_contracts": verified.get("n_contracts"),
        "source": verified.get("source"),
        "oi_by_strike": verified.get("oi_by_strike"),
        "staleness_note": (
            f"Open interest as of {verified.get('open_interest_date')} "
            f"({verified.get('n_strikes')} strikes, expiration {verified['expiration']})"
        ),
    }


async def evaluate_candidate_with_jev(
    candidate: dict[str, Any],
    criteria: dict[str, str] | None = None,
    min_confidence: float = 70.0,
    model_name: str = JEV_MODEL,
) -> dict[str, Any]:
    """Evaluates an index options candidate using TypeSafe Jev on the OpenRouter Decisions API."""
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
    crit = criteria or MAX_PAIN_DEFAULT_CRITERIA

    state = {
        "ticker": ticker,
        "underlying_price": candidate.get("price"),
        "max_pain_strike": candidate.get("max_pain_strike"),
        "discount_pct": candidate.get("discount_pct"),
        "put_call_oi_ratio": candidate.get("put_call_oi_ratio"),
        "atm_implied_volatility": candidate.get("atm_implied_volatility"),
        "total_contracts_analyzed": candidate.get("total_contracts_analyzed"),
        "staleness_note": candidate.get("staleness_note"),
    }

    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model_name,
        "state": state,
        "questions": {
            MAX_PAIN_JEV_QUESTION_KEY: {
                "type": MAX_PAIN_JEV_QUESTION_TYPE,
                "instructions": MAX_PAIN_JEV_INSTRUCTIONS,
                "criteria": {
                    "QUALIFIED": crit.get("QUALIFIED", MAX_PAIN_DEFAULT_CRITERIA["QUALIFIED"]),
                    "DISQUALIFIED": crit.get("DISQUALIFIED", MAX_PAIN_DEFAULT_CRITERIA["DISQUALIFIED"]),
                },
            }
        },
    }

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await post_decisions(
                client,
                url=DECISIONS_URL,
                headers=headers,
                payload=payload,
                model=model_name,
                purpose="engine:jev_decisions:max_pain",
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
    except Exception as e:
        logger.warning(f"Network error evaluating candidate {ticker} with Jev: {e}")
        return {
            "is_qualified": False,
            "choice": "DISQUALIFIED",
            "confidence": 0.0,
            "probabilities": {},
        }

    answers = data.get("answers", {})
    ans = answers.get(MAX_PAIN_JEV_QUESTION_KEY, {})
    choice = str(ans.get("choice", "DISQUALIFIED")).upper()
    probabilities = ans.get("probabilities", {})

    prob = float(probabilities.get(choice, ans.get("confidence", 0.5)))
    confidence = round(prob * 100.0, 1) if prob <= 1.0 else round(prob, 1)
    is_qualified = (choice == "QUALIFIED") and (confidence >= min_confidence)

    logger.info(f"Jev Max Pain Decision for {ticker}: {choice} (Conf: {confidence:.1f}%, Qualified: {is_qualified})")

    return {
        "is_qualified": is_qualified,
        "choice": choice,
        "confidence": confidence,
        "probabilities": probabilities,
    }


async def _evaluate_max_pain_holdings(
    portfolio: Any,
    attempts: list[dict[str, Any]],
    client: Any,
    action: str,
    is_market_close_window: bool,
    target_proximity_pct: float,
    stop_loss_pct: float,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]], dict[str, float], dict[str, Any]]:
    """Evaluates active max pain positions for exits."""
    current_holdings: list[dict[str, Any]] = []
    holding_evaluations: dict[str, dict[str, Any]] = {}
    current_prices: dict[str, float] = {}
    snapshots_cache: dict[str, dict[str, Any] | None] = {}

    for ticker, pos in list(portfolio.positions.items()):
        sym = ticker.upper().strip()
        quote = fetch_quote_snapshot(client, sym, FMP_API_KEY)
        price = quote["price"] if quote["price"] > 0 else fetch_current_price(client, sym, FMP_API_KEY)
        current_p = price if price > 0 else pos.average_cost_basis
        session_high = max(current_p, float(quote.get("day_high") or 0.0))
        current_prices[ticker] = current_p

        held_metrics = await fetch_max_pain_snapshot(sym, min_dte=0)
        snapshots_cache[sym] = held_metrics
        verified_strike = float(held_metrics.get("max_pain") or 0.0) if held_metrics else 0.0
        target_strike = verified_strike if verified_strike > 0 else pos.average_cost_basis * 1.008

        holding_info = {
            "ticker": ticker,
            "shares": pos.quantity,
            "current_price": current_p,
            "cost_basis": pos.average_cost_basis,
            "entry_price": pos.average_cost_basis,
            "target_strike": target_strike,
        }
        current_holdings.append(holding_info)

        should_exit, reason = evaluate_max_pain_holding_exit(
            holding_info,
            current_price=current_p,
            session_high=session_high,
            is_market_close_window=is_market_close_window or (action == "exit"),
            target_proximity_pct=target_proximity_pct,
            stop_loss_pct=stop_loss_pct,
        )
        holding_evaluations[ticker] = {"should_exit": should_exit, "reason": reason}
        attempts.append(
            build_attempt(
                sym,
                "hold",
                "holding_exit" if should_exit else "holding_keep",
                held_metrics,
                spot=current_p,
                discount_pct=(
                    round(((verified_strike - current_p) / current_p) * 100.0, 4)
                    if verified_strike > 0 and current_p > 0
                    else None
                ),
                should_exit=should_exit,
                exit_reason=reason,
                entry_price=pos.average_cost_basis,
            )
        )

    return current_holdings, holding_evaluations, current_prices, snapshots_cache


async def _screen_single_candidate(
    sym: str,
    attempts: list[dict[str, Any]],
    client: Any,
    snapshots_cache: dict[str, Any],
    today_et: str,
    min_discount_pct: float,
    max_discount_pct: float,
    min_confidence: float,
    current_prices: dict[str, float],
) -> dict[str, Any] | None:
    """Evaluates an individual candidate ticker against 0DTE criteria and Jev admission."""
    spot_px = fetch_current_price(client, sym, FMP_API_KEY)
    metrics = snapshots_cache[sym] if sym in snapshots_cache else await fetch_max_pain_snapshot(sym, min_dte=0)
    if not metrics:
        logger.info(f"Max Pain skip {sym}: no verified options chain available.")
        attempts.append(build_attempt(sym, "screen", "skip_no_chain", skip_reason="no verified options chain"))
        return None

    max_pain_strike = metrics.get("max_pain")
    if not max_pain_strike or float(max_pain_strike) <= 0:
        logger.info(f"Max Pain skip {sym}: no max pain strike in snapshot.")
        attempts.append(build_attempt(sym, "screen", "skip_no_strike", metrics, skip_reason="no max pain strike"))
        return None

    expiration = metrics.get("expiration")
    if expiration and expiration != today_et:
        logger.info(f"Max Pain skip {sym}: nearest expiration {expiration} is not 0DTE ({today_et}).")
        attempts.append(
            build_attempt(
                sym,
                "screen",
                "skip_not_0dte",
                metrics,
                skip_reason=f"nearest expiration {expiration} is not 0DTE ({today_et})",
            )
        )
        return None

    if spot_px <= 0:
        spot_px = float(metrics.get("underlying_price") or 0.0)
    if spot_px <= 0:
        logger.info(f"Max Pain skip {sym}: spot price unavailable.")
        attempts.append(build_attempt(sym, "screen", "skip_no_spot", metrics, skip_reason="spot price unavailable"))
        return None

    current_prices[sym] = spot_px
    discount_pct = ((float(max_pain_strike) - spot_px) / spot_px) * 100.0

    if not (min_discount_pct <= discount_pct <= max_discount_pct):
        logger.info(
            f"Max Pain skip {sym}: spot {spot_px:.2f} vs max pain {float(max_pain_strike):.2f} "
            f"(discount {discount_pct:.2f}% outside {min_discount_pct}%-{max_discount_pct}%)."
        )
        attempts.append(
            build_attempt(
                sym,
                "screen",
                "skip_discount",
                metrics,
                skip_reason=(f"discount {discount_pct:.2f}% outside {min_discount_pct}%-{max_discount_pct}%"),
                spot=spot_px,
                discount_pct=round(discount_pct, 4),
            )
        )
        return None

    cand_data = {
        "ticker": sym,
        "price": spot_px,
        "max_pain_strike": float(max_pain_strike),
        "discount_pct": round(discount_pct, 2),
        "put_call_oi_ratio": metrics.get("put_call_oi_ratio"),
        "atm_implied_volatility": metrics.get("atm_implied_volatility"),
        "total_contracts_analyzed": metrics.get("total_contracts_analyzed"),
        "staleness_note": metrics.get("staleness_note"),
    }
    jev_res = await evaluate_candidate_with_jev(cand_data, min_confidence=min_confidence)
    jev_fields = {
        "jev_choice": jev_res.get("choice"),
        "jev_confidence": jev_res.get("confidence", 0.0),
    }
    if jev_res.get("is_qualified"):
        cand_data["jev_confidence"] = jev_res.get("confidence", 0.0)
        attempts.append(
            build_attempt(
                sym,
                "screen",
                "entered",
                metrics,
                spot=spot_px,
                discount_pct=round(discount_pct, 4),
                **jev_fields,
            )
        )
        return cand_data

    logger.info(f"Max Pain skip {sym}: Jev rejected ({jev_res.get('choice')}, conf {jev_res.get('confidence')}%).")
    attempts.append(
        build_attempt(
            sym,
            "screen",
            "skip_jev",
            metrics,
            skip_reason=f"Jev {jev_res.get('choice')} at {jev_res.get('confidence', 0.0)}%",
            spot=spot_px,
            discount_pct=round(discount_pct, 4),
            **jev_fields,
        )
    )
    return None


def _stamp_trade_id(attempts: list[dict[str, Any]], ticker: str, trade_id: Any) -> None:
    """Attach the executed ledger trade to this tick's snapshot row.

    A qualified entry with no trade id means the ledger write failed, so the row is
    downgraded rather than left claiming an entry that never happened.
    """
    for attempt in attempts:
        if (
            attempt.get("ticker") == ticker.upper().strip()
            and attempt.get("outcome") in ("entered", "holding_exit")
            and attempt.get("trade_id") is None
        ):
            if trade_id:
                attempt["trade_id"] = str(trade_id)
            elif attempt.get("outcome") == "entered":
                attempt["outcome"] = "entry_failed"
                attempt["skip_reason"] = "execute_trade returned no trade id"
            return


def _mark_unallocated_entries(attempts: list[dict[str, Any]], planned_tickers: set[str]) -> None:
    """A Jev-qualified candidate the planner did not allocate is not an entry."""
    for attempt in attempts:
        if attempt.get("outcome") == "entered" and attempt.get("ticker") not in planned_tickers:
            attempt["outcome"] = "skip_no_order"
            attempt["skip_reason"] = "qualified but the planner allocated no order (slot, cash or size)"


def _record_history(portfolio_id: Any, session_date: str, captured_at: Any, attempts: list[dict[str, Any]]) -> None:
    """Best-effort audit-trail write: never raises, never blocks a trade."""
    try:
        recorded = record_max_pain_history(
            get_supabase_client(),
            portfolio_id=portfolio_id,
            session_date=session_date,
            captured_at=captured_at,
            attempts=attempts,
        )
        if recorded:
            logger.info(f"Max Pain history: {recorded} snapshot row(s) recorded for {session_date}.")
    except Exception:
        logger.exception("Max Pain history write failed")


async def run_max_pain_task(
    dry_run: bool = False,
    action: str = "evaluate",
    tickers: tuple[str, ...] | list[str] = DEFAULT_TARGET_TICKERS,
    max_holdings: int = DEFAULT_MAX_HOLDINGS,
    min_discount_pct: float = 0.25,
    max_discount_pct: float = 2.50,
    min_confidence: float = 70.0,
    target_proximity_pct: float = DEFAULT_TARGET_PROXIMITY_PCT,
    stop_loss_pct: float = DEFAULT_ADVERSE_STOP_PCT,
    is_market_close_window: bool = False,
) -> dict[str, Any]:
    """Runs the systematic Daily Options Max Pain strategy with failure isolation."""
    logger.info(
        f"Starting Daily Max Pain Task (Action: {action}, Dry Run: {dry_run}, "
        f"Tickers: {tickers}, Max Holdings: {max_holdings}, Discount Range: {min_discount_pct}%-{max_discount_pct}%)"
    )

    try:
        portfolio = Portfolio(SYS_MAX_PAIN_OWNER_ID)
        await portfolio.initialize()
    except Exception as e:
        logger.exception(f"Failed to initialize portfolio for {SYS_MAX_PAIN_OWNER_ID}: {e}")
        return {"status": "error", "error": f"Portfolio initialization failed: {e}"}

    now_et = datetime.now(ZoneInfo("America/New_York"))
    today_et = now_et.date().isoformat()
    attempts: list[dict[str, Any]] = []

    with httpx.Client(timeout=15.0) as client:
        # 1. Evaluate current positions for exit triggers
        current_holdings, holding_evaluations, current_prices, snapshots_cache = await _evaluate_max_pain_holdings(
            portfolio, attempts, client, action, is_market_close_window, target_proximity_pct, stop_loss_pct
        )

        # 2. Screen incoming daily 0DTE candidates (only if evaluating or entry action)
        qualified_candidates: list[dict[str, Any]] = []
        if action in ("evaluate", "entry") and not is_market_close_window:
            for t in tickers:
                sym = t.upper().strip()
                if sym in portfolio.positions and not holding_evaluations.get(sym, {}).get("should_exit"):
                    continue

                if has_entered_today(portfolio.id, sym, today_et):
                    logger.info(f"Max Pain skip {sym}: already entered on {today_et}.")
                    attempts.append(
                        build_attempt(
                            sym,
                            "screen",
                            "skip_already_entered",
                            skip_reason=f"already entered on {today_et}",
                        )
                    )
                    continue

                cand = await _screen_single_candidate(
                    sym,
                    attempts,
                    client,
                    snapshots_cache,
                    today_et,
                    min_discount_pct,
                    max_discount_pct,
                    min_confidence,
                    current_prices,
                )
                if cand:
                    qualified_candidates.append(cand)

    # 3. Compute rebalance orders
    plan = compute_max_pain_rebalance_orders(
        current_holdings=current_holdings,
        holding_evaluations=holding_evaluations,
        qualified_candidates=qualified_candidates,
        available_cash=portfolio.cash_balance,
        max_holdings=max_holdings,
        slippage_bps=DEFAULT_MAX_PAIN_SLIPPAGE_BPS,
    )

    # 3b. A candidate Jev qualified is only an entry if the planner actually allocated it.
    _mark_unallocated_entries(attempts, {buy["ticker"] for buy in plan["buys"]})

    # 4. Execute orders if live (not dry-run)
    if not dry_run and portfolio.id:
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
            )
            _stamp_trade_id(attempts, ticker, trade_id)
            logger.info(f"Max Pain Executed SELL {shares} {ticker} @ {exec_p:.2f} ({sale['reason']})")

        for buy in plan["buys"]:
            ticker = buy["ticker"]
            shares = buy["shares"]
            exec_p = buy["execution_price"]
            current_prices[ticker] = exec_p
            trade_id = await portfolio.execute_trade(
                ticker=ticker,
                quantity=shares,
                price=exec_p,
                signal="BUY",
                current_prices=current_prices,
                skip_alpaca_mirror=False,
            )
            _stamp_trade_id(attempts, ticker, trade_id)
            logger.info(
                f"Max Pain Executed BUY {shares} {ticker} @ {exec_p:.2f} (Target Strike: ${buy['target_strike']:.2f})"
            )

        if action == "exit" and not dry_run:
            leftovers = [ticker for ticker, pos in portfolio.positions.items() if int(pos.quantity or 0) > 0]
            if leftovers:
                logger.warning(
                    f"UNLIQUIDATED_MAX_PAIN_AFTER_EXIT_PASS: {leftovers} still open after the exit pass; "
                    f"will retry on next hook tick."
                )

        # Audit trail: what this tick saw, decided and why. Best-effort by design.
        _record_history(portfolio.id, today_et, now_et, attempts)

        # Upsert portfolio performance and persist metrics
        try:
            portfolio.calculate_reg_t_metrics(current_prices)
            await portfolio.save_metrics()

            supabase = get_supabase_client()
            if supabase:
                now = datetime.now(UTC)
                today_str = now.strftime("%Y-%m-%d")
                total_equity = portfolio.total_equity
                supabase.table("portfolio_performance").upsert(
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
        except Exception as e:
            logger.warning(f"Failed to upsert portfolio_performance for {SYS_MAX_PAIN_OWNER_ID}: {e}")

    return {
        "status": "success",
        "dry_run": dry_run,
        "action": action,
        "sales": plan["sales"],
        "retained": plan["retained"],
        "buys": plan["buys"],
        "freed_cash": plan["freed_cash"],
        "remaining_cash": plan["remaining_cash"],
    }


def main():
    parser = argparse.ArgumentParser(description="Daily Options Max Pain Strategy Task")
    parser.add_argument("--dry-run", action="store_true", help="Simulate execution without modifying DB")
    parser.add_argument("--action", choices=["evaluate", "entry", "exit"], default="evaluate", help="Execution phase")
    parser.add_argument("--max-holdings", type=int, default=DEFAULT_MAX_HOLDINGS, help="Target max holdings")
    parser.add_argument("--min-discount", type=float, default=0.25, help="Minimum discount to strike pct")
    parser.add_argument("--max-discount", type=float, default=2.50, help="Maximum discount to strike pct")
    parser.add_argument("--min-confidence", type=float, default=70.0, help="Minimum Jev confidence threshold")
    parser.add_argument("--close-window", action="store_true", help="Flag 3:50 PM MOC liquidation window")
    args = parser.parse_args()

    asyncio.run(
        run_max_pain_task(
            dry_run=args.dry_run,
            action=args.action,
            max_holdings=args.max_holdings,
            min_discount_pct=args.min_discount,
            max_discount_pct=args.max_discount,
            min_confidence=args.min_confidence,
            is_market_close_window=args.close_window,
        )
    )


if __name__ == "__main__":
    main()
