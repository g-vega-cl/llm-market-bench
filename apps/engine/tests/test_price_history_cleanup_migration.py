"""Contract test for the mtm intraday price-history cleanup migration.

The behaviour itself is exercised against a throwaway PostgreSQL in
scripts/test_cleanup_mtm_intraday_price_history.sh; CI has no database, so this
test pins the SQL surface that makes the delete safe to replay.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
MIGRATION = REPO_ROOT / "db" / "migrations" / "20261215170000_cleanup_mtm_intraday_price_history.sql"


def test_cleanup_deletes_only_mtm_tick_shaped_price_history_rows():
    sql = MIGRATION.read_text()
    lower = sql.lower()

    deletes = [d.lower() for d in re.findall(r"(?i)\bdelete\s+from\s+([a-z_.]+)", sql)]
    assert deletes == ["public.price_history"]
    assert not re.search(r"(?i)\b(update|truncate)\b", sql)

    assert "fetched_at >= timestamptz '2026-12-15 18:08:00+00'" in lower
    assert "fetched_at < timestamptz '2026-12-15 20:10:00+00'" in lower
    for column in ("open", "high", "low", "volume"):
        assert re.search(rf"\b{column}\s+is\s+null\b", lower), column
    assert re.search(r"\bprice\s*=\s*close\b", lower)
