"""CLI sub-command handlers for the Auto-Go Research Swarm."""

from __future__ import annotations

import argparse
import asyncio
import json

from core.config import logger
from swarm.autoresearch import run_swarm_autoresearch
from swarm.runner import run_swarm_daily
from swarm.trust import run_swarm_trust_audit


def register_swarm_args(parser: argparse.ArgumentParser) -> None:
    """Register swarm-specific optional CLI flags on the shared parser."""
    parser.add_argument(
        "--swarm-owner",
        type=str,
        default=None,
        help="Optional single swarm owner_id filter for swarm-daily",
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
        help="Max concurrent auto-go slots for swarm-daily (default: 4)",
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
