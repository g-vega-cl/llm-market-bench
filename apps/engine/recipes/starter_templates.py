"""Canonical starter recipe catalogue and idempotent database seeding."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from core.config import logger
from recipes.portfolio_engine import DEFAULT_CONCURRENCY_CONFIG

ANONYMOUS_USER_ID = "00000000-0000-0000-0000-000000000000"


def load_starter_recipes() -> list[dict[str, Any]]:
    """Load canonical starter recipes from packages/config/starter-recipes.json."""
    repo_root = Path(__file__).resolve().parents[3]
    path = repo_root / "packages" / "config" / "starter-recipes.json"
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    return list(data)


def seed_starter_recipes(sb_client: Any) -> int:
    """Idempotently sync starter Push v2 templates into strategy_recipes.

    Inserts templates that are missing and repairs rows whose catalogue entry
    changed. An insert-only seeder let a row keep whatever `graph_json` it had at
    first seed, so `/recipes` (which reads the JSON) and every fork or backtest
    (which read the row) could disagree about the same template. Only differing
    rows are written, so a steady-state boot produces zero updates and never
    touches `updated_at`.
    """
    templates = load_starter_recipes()
    existing_res = (
        sb_client.table("strategy_recipes")
        .select("id, name, description, cadence, graph_json")
        .eq("is_template", True)
        .order("name", ascending=True)
        .limit(100)
        .execute()
    )
    existing_by_name = {str(row.get("name", "")): row for row in (existing_res.data or [])}

    written = 0
    for tmpl in templates:
        name = str(tmpl.get("name", ""))
        if not name:
            continue
        existing = existing_by_name.get(name)
        if existing is None:
            payload = {
                "user_id": ANONYMOUS_USER_ID,
                "name": name,
                "description": tmpl.get("description", ""),
                "is_public": True,
                "is_template": True,
                "is_live": False,
                "cadence": tmpl.get("cadence", "3h"),
                "graph_json": tmpl,
                "concurrency_config": dict(DEFAULT_CONCURRENCY_CONFIG),
            }
            sb_client.table("strategy_recipes").insert(payload).execute()
            written += 1
            logger.info("Seeded starter recipe template: %s", name)
            continue

        changes: dict[str, Any] = {}
        if existing.get("graph_json") != tmpl:
            changes["graph_json"] = tmpl
        if str(existing.get("description") or "") != str(tmpl.get("description", "")):
            changes["description"] = tmpl.get("description", "")
        if str(existing.get("cadence") or "") != str(tmpl.get("cadence", "3h")):
            changes["cadence"] = tmpl.get("cadence", "3h")
        if not changes:
            continue

        sb_client.table("strategy_recipes").update(changes).eq("id", existing.get("id")).execute()
        written += 1
        logger.info(
            "Updated starter recipe template %s (%s)",
            name,
            ", ".join(sorted(changes)),
        )
    return written
