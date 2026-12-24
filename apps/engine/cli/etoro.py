"""CLI subcommand handlers for eToro mirror status, Demo smoke test, and initial sync."""

from __future__ import annotations

import argparse
import json
import sys

from core.db import get_db_client
from execution.etoro_mirror import (
    ETORO_ENABLED,
    ETORO_MODE,
    ETORO_SLEEVE_BUDGETS,
    build_etoro_client,
    run_demo_smoke,
    sync_initial_holdings,
)


def handle_etoro_status(args: argparse.Namespace) -> None:
    """Print eToro mirror mode, free credit, managed positions, and sleeve utilization."""
    client = build_etoro_client()
    if client is None:
        print(json.dumps({"enabled": ETORO_ENABLED, "mode": ETORO_MODE, "configured": False}, indent=2))
        sys.exit(1)

    with client:
        portfolio = client.get_portfolio()
        sb = get_db_client()
        managed = (
            sb.table("etoro_orders")
            .select(
                "id,owner_id,source_ticker,execution_ticker,status,amount_usd,remaining_amount_usd,etoro_position_id,closed_at"
            )
            .eq("mode", client.mode)
            .eq("execution_action", "OPEN_LONG")
            .is_("closed_at", "null")
            .execute()
            .data
            or []
        )
        managed_pids = {r.get("etoro_position_id") for r in managed if r.get("etoro_position_id") is not None}
        all_positions = portfolio.get("positions") or []
        personal_count = sum(1 for p in all_positions if p.get("positionID") not in managed_pids)
        sleeve_summary = {
            owner: {
                "budget_usd": float(cap),
                "open_orders": sum(1 for r in managed if r.get("owner_id") == owner),
            }
            for owner, cap in ETORO_SLEEVE_BUDGETS.items()
        }
        payload = {
            "enabled": ETORO_ENABLED,
            "mode": client.mode,
            "free_credit_usd": float(portfolio["credit"]),
            "total_account_positions": len(all_positions),
            "managed_open_positions": len(managed_pids),
            "personal_untouched_positions": personal_count,
            "sleeves": sleeve_summary,
        }
        print(json.dumps(payload, indent=2))


def handle_etoro_smoke(args: argparse.Namespace) -> None:
    """Run an end-to-end open/fill/close smoke test strictly against eToro Demo."""
    _ = args
    client = build_etoro_client(mode="demo")
    if client is None:
        print("eToro API keys are not configured.", file=sys.stderr)
        sys.exit(1)
    with client:
        result = run_demo_smoke(client)
    print(json.dumps(result, indent=2))
    failed = [leg for leg in result["legs"] if leg.get("status") != "FILLED" or not leg.get("close_order_id")]
    if failed:
        sys.exit(1)


def handle_etoro_sync_initial(args: argparse.Namespace) -> None:
    """Preview (or execute with --confirm) initial mirroring of an existing long sleeve."""
    owner_id = str(getattr(args, "owner", None) or "gemini-flash-lite")
    confirm = bool(getattr(args, "confirm", False))
    client = build_etoro_client()
    if client is None:
        print("eToro API keys are not configured.", file=sys.stderr)
        sys.exit(1)
    sb = get_db_client()
    with client:
        result = sync_initial_holdings(sb, client, owner_id=owner_id, confirm=confirm)
    print(json.dumps(result, indent=2))


def register_etoro_args(parser: argparse.ArgumentParser) -> None:
    """Register eToro CLI flags on the shared top-level parser."""
    parser.add_argument(
        "--owner", type=str, default="gemini-flash-lite", help="Portfolio owner_id for etoro-sync-initial"
    )
    parser.add_argument(
        "--confirm",
        action="store_true",
        help="Actually submit orders for etoro-sync-initial (default: dry-run preview)",
    )
