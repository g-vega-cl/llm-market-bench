"""CLI sub-command router for autoresearch optimization loops and backtests."""

import argparse
import asyncio


def handle_autoresearch(args: argparse.Namespace) -> None:
    """Run continuous prompt autoresearch loop across tracks."""
    from autoresearch.runner import run, run_all

    forced_cold = True if args.cold_start else None
    if args.track_id == "all":
        asyncio.run(run_all(dry_run=args.dry_run, cold_start=forced_cold))
    else:
        asyncio.run(run(dry_run=args.dry_run, track_id=args.track_id, cold_start=forced_cold))


def handle_bootstrap_autoresearch(args: argparse.Namespace) -> None:
    """Bootstrap initial autoresearch prompt blocks and baseline programs."""
    from autoresearch.bootstrap import bootstrap

    asyncio.run(bootstrap())


def handle_daily_autoresearch(args: argparse.Namespace) -> None:
    """Run daily autoresearch session."""
    from tasks.bond_autoresearch import run_bond_autoresearch
    from tasks.daily_autoresearch import run_daily_autoresearch

    forced_cold = True if args.cold_start else None
    asyncio.run(run_daily_autoresearch(dry_run=args.dry_run, cold_start=forced_cold))
    asyncio.run(run_bond_autoresearch(dry_run=args.dry_run, cold_start=forced_cold))


def handle_backtest_daily_autoresearch(args: argparse.Namespace) -> None:
    """Run multi-week historical backtest of daily autoresearch prompts."""
    from tasks.backtest_daily_autoresearch import run_backtest_daily_autoresearch

    asyncio.run(run_backtest_daily_autoresearch(start_date_str=args.start_date, weeks=args.weeks))


def handle_stock_picker_autoresearch(args: argparse.Namespace) -> None:
    """Run weekly stock picker autoresearch optimization loop."""
    from tasks.stock_picker_autoresearch import run_stock_picker_autoresearch

    forced_cold = True if getattr(args, "cold_start", False) else None
    days = getattr(args, "days", 7)
    dry_run = getattr(args, "dry_run", False)
    asyncio.run(run_stock_picker_autoresearch(days=days, dry_run=dry_run, cold_start=forced_cold))


def handle_live_trader_autoresearch(args: argparse.Namespace) -> None:
    """Run weekly autoresearch and rollback checks for live SPY/BTC intraday traders."""
    from autoresearch.live_trader_autoresearch import (
        VALID_LIVE_AUTORESEARCH_MODES,
        run_all_live_trader_autoresearch,
    )

    raw_mode = getattr(args, "mode", "auto")
    if raw_mode not in VALID_LIVE_AUTORESEARCH_MODES:
        valid_modes = ", ".join(sorted(VALID_LIVE_AUTORESEARCH_MODES))
        raise ValueError(f"Invalid mode '{raw_mode}' for live-trader-autoresearch. Valid options: {valid_modes}")
    forced_cold = True if getattr(args, "cold_start", False) else None
    track_id = getattr(args, "track_id", "all")
    dry_run = getattr(args, "dry_run", False)
    force = getattr(args, "force", False)
    results = asyncio.run(
        run_all_live_trader_autoresearch(
            mode=raw_mode,
            track_id=track_id,
            dry_run=dry_run,
            force=force,
            cold_start=forced_cold,
        )
    )
    for t_id, res in results.items():
        detail = res.get("error") or res.get("reason") or res.get("variant_tag") or ""
        print(f"{t_id}: {res.get('action')} ({detail})")
