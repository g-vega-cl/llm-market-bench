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
    """Idempotently seed starter Push v2 templates into strategy_recipes."""
    templates = load_starter_recipes()
    existing_res = sb_client.table("strategy_recipes").select("name").eq("is_template", True).limit(100).execute()
    existing_names = {str(r.get("name", "")) for r in (existing_res.data or [])}

    inserted = 0
    for tmpl in templates:
        name = str(tmpl.get("name", ""))
        if not name or name in existing_names:
            continue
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
        inserted += 1
        logger.info("Seeded starter recipe template: %s", name)
    return inserted
