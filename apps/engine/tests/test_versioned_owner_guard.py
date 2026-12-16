"""The DB trigger refusing versioned model owner ids must mirror models.json."""

import json
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
MIGRATION = REPO_ROOT / "db" / "migrations" / "20261215203000_reject_versioned_model_owner.sql"


def test_trigger_lists_every_versioned_portfolio_model_pair():
    models = json.loads((REPO_ROOT / "packages" / "config" / "models.json").read_text())
    expected = {(slot, model_id) for slot, model_id in models["PORTFOLIO_MODELS"].items() if slot != model_id}
    sql = MIGRATION.read_text()
    block = sql.split("-- versioned_owner_map_begin", 1)[1].split("-- versioned_owner_map_end", 1)[0]
    pairs = set(re.findall(r"\('([^']+)', '([^']+)'\)", block))

    assert pairs == expected


def test_trigger_covers_the_prefixes_used_by_model_driven_books():
    sql = MIGRATION.read_text()
    for prefix in ("sys-picks-", "sys-daily-spy-", "sys-daily-spy-close-", "sys-daily-tlt-close-"):
        assert f"'{prefix}'" in sql
