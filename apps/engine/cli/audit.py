"""CLI sub-command router for audit, portfolio reconciliation, and database cleanup."""

import argparse
import asyncio
from typing import Any


def handle_audit(args: argparse.Namespace) -> None:
    """Run LLM and SQL pipeline integrity audit."""
    from core.audit import run_audit
    from core.audit.analyzer import configure as configure_analyzer
    from core.audit.runner import configure as configure_audit
    from core.config import ARCHIVE_DB_SERVICE_ROLE_KEY, ARCHIVE_DB_URL, FREE_PROXY_MASTER_KEY

    configure_audit(ARCHIVE_DB_URL, ARCHIVE_DB_SERVICE_ROLE_KEY)
    configure_analyzer(FREE_PROXY_MASTER_KEY)
    asyncio.run(run_audit(dry_run=args.dry_run))


def handle_audit_alpaca(args: argparse.Namespace) -> None:
    """Reconcile simulated trade decisions against Alpaca broker executions."""
    from audit.alpaca_audit import run_alpaca_audit

    asyncio.run(run_alpaca_audit(model_name=args.model, days=args.days, json_output=args.json))


def handle_audit_portfolios(args: argparse.Namespace) -> None:
    """Audit portfolio holdings and equity drift (read-only; never reconstructs trades)."""
    from audit.portfolio_auditor import run_portfolio_auditor_cli

    asyncio.run(
        run_portfolio_auditor_cli(
            target_date=args.target_date,
            lookback_days=args.lookback_days or 5,
        )
    )


def handle_audit_trust(args: argparse.Namespace) -> None:
    """Compute live SPY significance, CUSUM decay, and mirror trust verdicts."""
    from audit.strategy_trust import backfill_trust_history, run_strategy_trust_audit

    run_strategy_trust_audit()
    backfill_days = int(getattr(args, "backfill_days", 0) or 0)
    if backfill_days > 0:
        backfill_trust_history(days=backfill_days)


def sync_model_epochs(
    slot: str,
    *,
    client=None,
    now: str | None = None,
    provider_revision: str | None = None,
) -> dict:
    """Close/open model epochs so one slot's portfolios follow the current model version.

    Idempotent: portfolios whose open epoch already records the slot's current model
    and provider revision are left alone. A changed provider revision for the same
    model id closes the old epoch and opens a new one. Never creates, renames or
    deletes a portfolio row.
    """
    from datetime import UTC, datetime

    from core.config import PORTFOLIO_MODELS
    from core.db import get_db_client

    normalized = str(slot or "").strip()
    if normalized not in PORTFOLIO_MODELS:
        raise ValueError(f"Unknown model slot '{slot}'. Known slots: {sorted(PORTFOLIO_MODELS)}")
    model_id = PORTFOLIO_MODELS[normalized]
    stamp = now or datetime.now(UTC).isoformat()
    client = client or get_db_client()

    portfolios_res = client.table("portfolios").select("id, owner_id").execute()
    owned = [
        row
        for row in (portfolios_res.data or [])
        if str(row.get("owner_id", "")) == normalized or str(row.get("owner_id", "")).endswith(f"-{normalized}")
    ]

    summary: dict[str, Any] = {
        "slot": normalized,
        "model_id": model_id,
        "provider_revision": provider_revision,
        "closed": [],
        "opened": [],
        "unchanged": [],
    }

    def open_epoch(portfolio_id: str) -> None:
        payload: dict[str, Any] = {
            "portfolio_id": portfolio_id,
            "model_id": model_id,
            "started_at": stamp,
        }
        if provider_revision:
            payload["provider_revision"] = provider_revision
        client.table("portfolio_model_epochs").insert(payload).execute()

    for portfolio in owned:
        owner_id = str(portfolio["owner_id"])
        epochs = (
            client.table("portfolio_model_epochs")
            .select("id, model_id, started_at, ended_at, provider_revision")
            .eq("portfolio_id", portfolio["id"])
            .order("started_at", desc=True)
            .execute()
            .data
            or []
        )
        open_epochs = [e for e in epochs if not e.get("ended_at")]
        if not open_epochs:
            open_epoch(portfolio["id"])
            summary["opened"].append(owner_id)
            continue
        current = open_epochs[0]
        model_changed = current.get("model_id") != model_id
        revision_changed = bool(provider_revision) and provider_revision != current.get("provider_revision")
        if not model_changed and not revision_changed:
            summary["unchanged"].append(owner_id)
            continue
        client.table("portfolio_model_epochs").update({"ended_at": stamp}).eq("id", current["id"]).execute()
        try:
            open_epoch(portfolio["id"])
        except Exception:
            try:
                client.table("portfolio_model_epochs").update({"ended_at": None}).eq("id", current["id"]).execute()
            except Exception:
                from core.config import logger

                logger.exception(
                    "Failed to reopen model epoch %s after new epoch insert failed for %s",
                    current["id"],
                    owner_id,
                )
            raise
        summary["closed"].append(owner_id)
        summary["opened"].append(owner_id)
    return summary


def handle_model_epoch(args: argparse.Namespace) -> None:
    """Close/open model epochs for a slot's portfolios after a model version bump."""
    import json

    from core.config import PORTFOLIO_MODELS
    from core.llm.model_catalog import resolve_provider_revision

    slot = str(getattr(args, "slot", "") or "").strip()
    model_id = PORTFOLIO_MODELS.get(slot)
    revision = resolve_provider_revision(model_id) if model_id else None
    summary = sync_model_epochs(slot, provider_revision=revision)
    print(json.dumps(summary, sort_keys=True))


def handle_cleanup(args: argparse.Namespace) -> None:
    """Run database log retention and table cleanup routine."""
    from core.cleanup import run_cleanup

    asyncio.run(run_cleanup())
