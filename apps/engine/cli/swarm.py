"""CLI sub-command handlers for the Auto-Go Research Swarm (Phase 1 + Phase 2)."""

from __future__ import annotations

import argparse
import asyncio
import json

from core.config import logger
from swarm.autoresearch import run_swarm_autoresearch
from swarm.live_runner import SWARM_LIVE_INTERVAL_SECONDS, run_swarm_live_loop, run_swarm_live_once
from swarm.predictor_execution import run_swarm_predictor_entry, run_swarm_predictor_exit
from swarm.predictor_runner import run_swarm_predictions
from swarm.runner import run_swarm_daily
from swarm.trust import run_swarm_trust_audit

COMMAND_SWARM_LIVE = "swarm-live"
COMMAND_SWARM_PREDICT = "swarm-predict"
COMMAND_SWARM_PREDICT_ENTRY = "swarm-predict-entry"
COMMAND_SWARM_PREDICT_EXIT = "swarm-predict-exit"


def register_swarm_args(parser: argparse.ArgumentParser) -> None:
    """Register swarm-specific optional CLI flags on the shared parser."""
    parser.add_argument(
        "--swarm-owner",
        type=str,
        default=None,
        help="Optional single swarm owner_id filter for swarm-daily / swarm-predict",
    )
    parser.add_argument(
        "--swarm-batch",
        type=int,
        default=None,
        choices=[0, 1, 2, 3],
        help="Optional forced stagger batch (0-3) for swarm-autoresearch",
    )
    parser.add_argument(
        "--swarm-concurrency",
        type=int,
        default=4,
        help="Max concurrent auto-go slots for swarm-daily / swarm-predict (default: 4)",
    )
    parser.add_argument(
        "--swarm-lane",
        type=str,
        default=None,
        help="Optional lane filter for swarm-live (live_spy, live_btc, or owner_id)",
    )
    parser.add_argument(
        "--swarm-loop",
        "--loop",
        dest="swarm_loop",
        action="store_true",
        default=False,
        help="Run swarm-live continuously every --swarm-interval seconds (default 300s)",
    )
    parser.add_argument(
        "--once",
        dest="swarm_once",
        action="store_true",
        default=False,
        help="Run a single swarm-live pass and exit (default when --loop is omitted)",
    )
    parser.add_argument(
        "--swarm-interval",
        type=int,
        default=SWARM_LIVE_INTERVAL_SECONDS,
        help="Cadence in seconds for swarm-live --swarm-loop (default: 300)",
    )
    parser.add_argument(
        "--include-weekly",
        action="store_true",
        default=False,
        help="Force weekly sector slots during swarm-predict or swarm-predict-exit",
    )


def handle_swarm_daily(args: argparse.Namespace) -> None:
    """Execute Phase 1 daily multi-stock swarm portfolios on auto-go."""
    results = asyncio.run(
        run_swarm_daily(
            dry_run=bool(args.dry_run),
            owner_filter=getattr(args, "swarm_owner", None),
            max_concurrency=int(getattr(args, "swarm_concurrency", 4) or 4),
        )
    )
    if getattr(args, "json", False):
        print(json.dumps(results, indent=2, default=str))
    else:
        logger.info("swarm-daily finished (%d slot result(s))", len(results))


def handle_swarm_live(args: argparse.Namespace) -> None:
    """Run 5-minute live intraday swarm slots (`live_spy` + `live_btc`)."""
    lane_filter = getattr(args, "swarm_lane", None)
    if getattr(args, "swarm_loop", False) and not getattr(args, "swarm_once", False):
        interval = int(getattr(args, "swarm_interval", SWARM_LIVE_INTERVAL_SECONDS) or SWARM_LIVE_INTERVAL_SECONDS)
        asyncio.run(run_swarm_live_loop(interval_seconds=interval, lane_filter=lane_filter))
        return

    results = asyncio.run(
        run_swarm_live_once(
            lane_filter=lane_filter,
            dry_run=bool(args.dry_run),
            force_open=bool(getattr(args, "force", False)),
        )
    )
    if getattr(args, "json", False):
        print(json.dumps(results, indent=2, default=str))
    else:
        logger.info("swarm-live finished (%d slot result(s))", len(results))


def handle_swarm_predict(args: argparse.Namespace) -> None:
    """Run pre-market predictions for Phase 2 swarm predictor slots."""
    force = bool(getattr(args, "force", False))
    include_weekly = True if getattr(args, "include_weekly", False) or force else None
    results = asyncio.run(
        run_swarm_predictions(
            include_weekly=include_weekly,
            owner_filter=getattr(args, "swarm_owner", None),
            dry_run=bool(args.dry_run),
            force=force,
            max_concurrency=int(getattr(args, "swarm_concurrency", 4) or 4),
        )
    )
    if getattr(args, "json", False):
        print(json.dumps(results, indent=2, default=str))
    else:
        logger.info("swarm-predict finished (%d slot result(s))", len(results))


def handle_swarm_predict_entry(args: argparse.Namespace) -> None:
    """Enter open paper positions for pending Phase 2 swarm predictions."""
    results = asyncio.run(
        run_swarm_predictor_entry(dry_run=bool(args.dry_run), force=bool(getattr(args, "force", False)))
    )
    if getattr(args, "json", False):
        print(json.dumps(results, indent=2, default=str))
    else:
        logger.info("swarm-predict-entry finished (%d slot result(s))", len(results))


def handle_swarm_predict_exit(args: argparse.Namespace) -> None:
    """Settle close positions, hit flags, and Brier scores for Phase 2 swarm predictors."""
    force = bool(getattr(args, "force", False))
    include_weekly = True if getattr(args, "include_weekly", False) or force else None
    results = asyncio.run(
        run_swarm_predictor_exit(include_weekly=include_weekly, dry_run=bool(args.dry_run), force=force)
    )
    if getattr(args, "json", False):
        print(json.dumps(results, indent=2, default=str))
    else:
        logger.info("swarm-predict-exit finished (%d slot result(s))", len(results))


def handle_swarm_autoresearch(args: argparse.Namespace) -> None:
    """Run Sunday weekly safety checks + staggered 30-day swarm evolution."""
    result = asyncio.run(
        run_swarm_autoresearch(
            dry_run=bool(args.dry_run),
            force_batch=getattr(args, "swarm_batch", None),
        )
    )
    if getattr(args, "json", False):
        print(json.dumps(result, indent=2, default=str))
    else:
        logger.info(
            "swarm-autoresearch finished (batch=%s, safety=%d, monthly=%d)",
            result.get("stagger_batch"),
            len(result.get("safety") or []),
            len(result.get("monthly") or []),
        )


def handle_swarm_trust(args: argparse.Namespace) -> None:
    """Run post-close isolated shadow-trust audit for the swarm cohort."""
    rows = run_swarm_trust_audit(dry_run=bool(args.dry_run))
    if getattr(args, "json", False):
        print(json.dumps(rows, indent=2, default=str))
    else:
        logger.info("swarm-trust finished (%d book(s) audited)", len(rows))
