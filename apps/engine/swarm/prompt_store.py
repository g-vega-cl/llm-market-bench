"""Isolated prompt_experiments store for the Auto-Go Research Swarm.

Stores swarm variants under `prompt_name = "SWARM_CORE_ANALYSIS_SYSTEM_PROMPT"` with
globally unique `variant_tag` values so swarm tracks never leak into the benchmark
`/autoresearch` page or `meta_autoresearch.py`, never collide on concurrent inserts,
and always revert cleanly on weekly safety failures.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

from core.db import get_async_db_client

SWARM_PROMPT_NAME = "SWARM_CORE_ANALYSIS_SYSTEM_PROMPT"
SWARM_LIVE_PROMPT_NAME = "SWARM_LIVE_INTRADAY_PROMPT"
SWARM_PREDICTOR_PROMPT_NAME = "SWARM_PREDICTOR_PROMPT"
SWARM_PROMPT_NAMES = frozenset({SWARM_PROMPT_NAME, SWARM_LIVE_PROMPT_NAME, SWARM_PREDICTOR_PROMPT_NAME})


def prompt_name_for_lane(lane: str) -> str:
    """Map a swarm lane onto its isolated SWARM_* prompt_experiments namespace."""
    clean = str(lane or "daily_portfolio").strip().lower()
    if clean in ("live_spy", "live_btc"):
        return SWARM_LIVE_PROMPT_NAME
    if clean in ("daily_spy", "daily_tlt", "daily_picks", "weekly_sector"):
        return SWARM_PREDICTOR_PROMPT_NAME
    return SWARM_PROMPT_NAME


def build_swarm_variant_tag(track_id: str, *, now: datetime | None = None) -> str:
    """Generate a globally unique variant_tag safe for concurrent swarm inserts."""
    ts = (now or datetime.now(UTC)).strftime("%Y%m%d-%H%M%S")
    short_track = track_id.removeprefix("swarm-")[:20]
    return f"swarm-{short_track}-{ts}-{uuid.uuid4().hex[:6]}"


async def get_active_swarm_variant(
    track_id: str,
    *,
    prompt_name: str = SWARM_PROMPT_NAME,
    sb_client: Any = None,
) -> dict[str, Any] | None:
    """Return the active swarm prompt variant row for `track_id`, or None."""
    client = sb_client or await get_async_db_client()
    res = await (
        client.table("prompt_experiments")
        .select("*")
        .eq("prompt_name", prompt_name)
        .eq("track_id", track_id)
        .eq("is_backtest", False)
        .eq("status", "active")
        .order("created_at", desc=True)
        .limit(1)
        .execute()
    )
    rows = getattr(res, "data", None) or []
    return rows[0] if rows else None


async def save_swarm_variant(
    *,
    track_id: str,
    prompt_content: str,
    week_start: date,
    week_end: date,
    change_description: str,
    prompt_name: str = SWARM_PROMPT_NAME,
    experiment_type: str = "incremental",
    metrics: dict[str, Any] | None = None,
    research_output: dict[str, Any] | None = None,
    parent_tag: str | None = None,
    sb_client: Any = None,
) -> str:
    """Persist and activate a new isolated swarm prompt variant, demoting prior active rows."""
    client = sb_client or await get_async_db_client()
    tag = build_swarm_variant_tag(track_id)

    await (
        client.table("prompt_experiments")
        .update({"status": "saved"})
        .eq("prompt_name", prompt_name)
        .eq("track_id", track_id)
        .eq("is_backtest", False)
        .eq("status", "active")
        .execute()
    )

    row = {
        "variant_tag": tag,
        "prompt_name": prompt_name,
        "track_id": track_id,
        "is_backtest": False,
        "status": "active",
        "prompt_content": prompt_content,
        "week_start": week_start.isoformat(),
        "week_end": week_end.isoformat(),
        "change_description": change_description,
        "experiment_type": experiment_type,
        "metrics": metrics or {},
        "research_output": research_output or {},
        "parent_tag": parent_tag,
    }
    await client.table("prompt_experiments").insert(row).execute()
    return tag


async def revert_swarm_to_baseline(
    track_id: str,
    *,
    fallback_prompt: str,
    charter: str,
    seed_blocks: tuple[str, ...],
    prompt_name: str = SWARM_PROMPT_NAME,
    as_of: date | None = None,
    sb_client: Any = None,
) -> str:
    """Mark the current active swarm variant `crashed` and restore the best baseline or re-seed."""
    client = sb_client or await get_async_db_client()
    today = as_of or datetime.now(UTC).date()

    res = await (
        client.table("prompt_experiments")
        .select("*")
        .eq("prompt_name", prompt_name)
        .eq("track_id", track_id)
        .eq("is_backtest", False)
        .order("created_at", desc=True)
        .limit(30)
        .execute()
    )
    rows = list(getattr(res, "data", None) or [])

    active_tags = [str(r["variant_tag"]) for r in rows if str(r.get("status") or "") == "active"]
    for active_tag in active_tags:
        await client.table("prompt_experiments").update({"status": "crashed"}).eq("variant_tag", active_tag).execute()

    candidates = [
        r
        for r in rows
        if str(r.get("variant_tag") or "") not in active_tags
        and str(r.get("status") or "") in ("baseline", "saved")
        and r.get("prompt_content")
    ]
    if candidates:
        best = max(
            candidates,
            key=lambda r: (
                1 if str(r.get("experiment_type") or "") == "baseline" else 0,
                float((r.get("metrics") or {}).get("score", 0.0)),
                str(r.get("created_at") or ""),
            ),
        )
        restored_tag = str(best["variant_tag"])
        await client.table("prompt_experiments").update({"status": "active"}).eq("variant_tag", restored_tag).execute()
        return restored_tag

    return await save_swarm_variant(
        track_id=track_id,
        prompt_content=fallback_prompt,
        week_start=today,
        week_end=today + timedelta(days=28),
        change_description="Safety revert: re-seeded charter baseline",
        prompt_name=prompt_name,
        experiment_type="baseline",
        metrics={"score": 0.0},
        research_output={"selected_prompt_blocks": list(seed_blocks), "charter": charter, "safety_reseed": True},
        sb_client=client,
    )
