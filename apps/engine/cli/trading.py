"""CLI sub-command router for trade execution, sector rebalancing, and thematic portfolios."""

import argparse
import asyncio

from core.config import logger
from pipeline.resolver import resolve_dep


def handle_sector_trade(args: argparse.Namespace) -> None:
    """Execute systematic sector rotation entry, exit, or status check.

    A ``partial`` or ``error`` result exits non-zero: a lane frozen by a stranded leg
    otherwise reports success to the caller, and the scheduled hook or a manual run
    cannot tell "all five lanes entered" from "one lane was skipped".
    """
    from execution.sector_trading import run_sector_trade

    result = asyncio.run(
        run_sector_trade(
            action=args.action,
            target_date_str=args.target_date,
            dry_run=args.dry_run,
        )
    )
    status = result.get("status") if isinstance(result, dict) else None
    if status in ("partial", "error"):
        raise SystemExit(f"sector-trade {args.action} returned {status}: {result}")


def handle_picks_trade(args: argparse.Namespace) -> None:
    """Execute daily stock pick portfolio entry, exit, or status check.

    An entry that refused an owner exits non-zero, like ``handle_sector_trade``: a lane
    blocked by a stranded leg otherwise reports success to the caller, and neither the
    scheduled hook nor a manual run can tell "all four books traded" from "one refused".
    """
    from execution.stock_picks_trading import run_picks_trade

    result = asyncio.run(
        run_picks_trade(
            action=args.action,
            target_date=args.target_date,
            dry_run=args.dry_run,
        )
    )
    blocked = (result or {}).get("settlement_blocked") if isinstance(result, dict) else None
    if blocked or (isinstance(result, dict) and result.get("status") == "error"):
        raise SystemExit(f"picks-trade {args.action} blocked for {blocked or 'an owner'}: {result}")


def handle_daily_trade(args: argparse.Namespace) -> None:
    """Execute a daily session lane: SPY (09:31/15:57) or TLT (09:31/15:50)."""
    from execution.daily_session_orders import (
        LANES,
        execute_daily_session_entry,
        execute_daily_session_exit,
        lane_for_ticker,
    )

    log = resolve_dep("logger", logger)
    ticker = (getattr(args, "ticker", "SPY") or "SPY").strip().upper()

    if getattr(args, "target_date", None):
        # Both lanes obey the current session window and cannot replay a past date; refusing
        # is louder than silently trading today while the operator believes otherwise.
        log.error(
            "daily-trade --target-date is not supported: the session lanes trade the current "
            "window only (09:31 entry, close-3/close-10 exit). Nothing was traded."
        )
        return

    if ticker == "ALL":
        lanes = list(LANES)
    else:
        try:
            lanes = [lane_for_ticker(ticker)]
        except ValueError as exc:
            log.error(str(exc))
            return

    if args.action in ("entry", "open"):
        for lane in lanes:
            asyncio.run(execute_daily_session_entry(dry_run=args.dry_run, lane=lane))
    elif args.action in ("exit", "close"):
        for lane in lanes:
            asyncio.run(execute_daily_session_exit(dry_run=args.dry_run, lane=lane))
    else:
        log.error(f"Unknown action '{args.action}' for daily-trade.")


def handle_frontier_tech(args: argparse.Namespace) -> None:
    """Run Frontier Tech systematic thematic portfolio execution."""
    from tasks.frontier_tech_task import run_frontier_tech_task

    asyncio.run(
        run_frontier_tech_task(
            mode=args.mode,
            dry_run=args.dry_run,
            target_weight=args.target_weight,
        )
    )


def handle_future_forces(args: argparse.Namespace) -> None:
    """Run Future Forces thematic portfolio rebalancing and sentinel auditing."""
    from tasks.future_forces_task import run_future_forces_task

    asyncio.run(
        run_future_forces_task(
            mode=args.mode,
            dry_run=args.dry_run,
            force_market=args.force_market,
            target_weight=args.target_weight,
        )
    )


def handle_tail_risk(args: argparse.Namespace) -> None:
    """Run the weekly tail-risk anticipation pass and print its result."""
    import json

    from tasks.tail_risk_task import run_weekly_tail_risks

    result = asyncio.run(run_weekly_tail_risks(dry_run=args.dry_run, days=args.days))
    print(json.dumps(result, indent=2, default=str))
    if result.get("status") == "partial":
        raise SystemExit("tail-risk stored only part of the weekly risk set")


def handle_allocation_books(args: argparse.Namespace) -> None:
    """Run mechanical ETF allocation books (TSM, vol-scaled sector mom, factor core)."""
    import json

    from tasks.allocation_books_task import run_allocation_books_task

    result = asyncio.run(run_allocation_books_task(dry_run=args.dry_run, force=args.force))
    if getattr(args, "json", False):
        print(json.dumps(result, indent=2, default=str))
    else:
        for owner_id, book in (result.get("books") or {}).items():
            buys = len(book.get("buys") or [])
            sales = len(book.get("sales") or [])
            reason = book.get("reason") or ""
            print(f"{owner_id}: {book.get('status')} (sales={sales}, buys={buys}) {reason}".strip())
    if result.get("status") in ("error", "partial"):
        raise SystemExit(f"allocation-books returned {result.get('status')}: {result}")
