"""CLI sub-command router for trade execution, sector rebalancing, and thematic portfolios."""

import argparse
import asyncio

from core.config import logger
from pipeline.resolver import resolve_dep


def handle_sector_trade(args: argparse.Namespace) -> None:
    """Execute systematic sector rotation entry, exit, or status check."""
    from execution.sector_trading import run_sector_trade

    asyncio.run(
        run_sector_trade(
            action=args.action,
            target_date_str=args.target_date,
            dry_run=args.dry_run,
        )
    )


def handle_picks_trade(args: argparse.Namespace) -> None:
    """Execute daily stock pick portfolio entry, exit, or status check."""
    from execution.stock_picks_trading import run_picks_trade

    asyncio.run(
        run_picks_trade(
            action=args.action,
            target_date=args.target_date,
            dry_run=args.dry_run,
        )
    )


def handle_daily_trade(args: argparse.Namespace) -> None:
    """Execute the daily lane: SPY session orders (09:31/15:57) or the TLT bond lane."""
    from execution.daily_session_orders import execute_daily_session_entry, execute_daily_session_exit

    log = resolve_dep("logger", logger)
    ticker = (getattr(args, "ticker", "SPY") or "SPY").strip().upper()

    replay_date = getattr(args, "target_date", None)
    if ticker in ("SPY", "ALL") and replay_date:
        # The SPY lane obeys its session window and cannot replay a past date; refusing is
        # louder than silently operating on today while the operator believes otherwise.
        log.error(
            "daily-trade --ticker SPY does not accept --target-date: the session lane trades "
            "the current window only (09:31 entry, close-3min exit). Skipping the SPY leg; "
            "use --ticker TLT for a replay."
        )
        if ticker == "SPY":
            return
        ticker = "TLT"

    if args.action in ("entry", "open"):
        if ticker in ("TLT", "ALL"):
            from execution.daily_bond_trading import execute_daily_bond_moo_entries

            asyncio.run(execute_daily_bond_moo_entries(target_date=args.target_date, dry_run=args.dry_run))
        if ticker in ("SPY", "ALL"):
            asyncio.run(execute_daily_session_entry(dry_run=args.dry_run))
    elif args.action in ("exit", "close"):
        if ticker in ("TLT", "ALL"):
            from execution.daily_bond_trading import execute_daily_bond_close_exits

            asyncio.run(execute_daily_bond_close_exits(target_date=args.target_date, dry_run=args.dry_run))
        if ticker in ("SPY", "ALL"):
            asyncio.run(execute_daily_session_exit(dry_run=args.dry_run))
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
