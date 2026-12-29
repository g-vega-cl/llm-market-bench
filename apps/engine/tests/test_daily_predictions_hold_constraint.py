"""Contract test for the daily_predictions HOLD constraint migration.

The original allow-HOLD migration (20261109000000) also replaced
``get_llm_leaderboard_metrics`` with a version that later migrations have since
superseded. Re-running that file on production would roll the leaderboard RPC
backwards, so production needs a constraint-only migration published after the
latest leaderboard definition.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

_MIGRATIONS = Path(__file__).resolve().parents[3] / "db" / "migrations"


def _migration_files() -> list[tuple[str, str]]:
    if not _MIGRATIONS.is_dir():
        raise FileNotFoundError(f"Could not find {_MIGRATIONS}")
    return [
        (name, (_MIGRATIONS / name).read_text(encoding="utf-8"))
        for name in sorted(os.listdir(_MIGRATIONS))
        if name.endswith(".sql")
    ]


def _normalise(sql: str) -> str:
    sql = re.sub(r"/\*.*?\*/", " ", sql, flags=re.DOTALL)
    sql = re.sub(r"--[^\n]*", " ", sql)
    return re.sub(r"\s+", " ", sql).lower()


def _touches_predicted_direction_constraint(sql: str) -> bool:
    normalised = _normalise(sql)
    return "daily_predictions_predicted_direction_check" in normalised and (
        "drop constraint" in normalised or "add constraint" in normalised
    )


def test_latest_predicted_direction_migration_is_constraint_only_and_allows_hold():
    migrations = _migration_files()
    constraint_migrations = [(name, sql) for name, sql in migrations if _touches_predicted_direction_constraint(sql)]
    assert constraint_migrations, "No migration updates the predicted_direction constraint"

    latest_name, latest_sql = constraint_migrations[-1]
    latest_sql_norm = _normalise(latest_sql)
    assert "predicted_direction in ('up', 'down', 'hold')" in latest_sql_norm, (
        f"Latest predicted_direction migration {latest_name} must allow HOLD"
    )
    assert "get_llm_leaderboard_metrics" not in latest_sql_norm, (
        f"Latest predicted_direction migration {latest_name} must not replace leaderboard RPC"
    )

    leaderboard_migrations = [
        name
        for name, sql in migrations
        if "create or replace function public.get_llm_leaderboard_metrics" in _normalise(sql)
    ]
    assert leaderboard_migrations, "No migration defines get_llm_leaderboard_metrics"
    assert latest_name > leaderboard_migrations[-1], (
        f"Constraint migration {latest_name} predates the latest leaderboard definition "
        f"{leaderboard_migrations[-1]}; replaying old allow-HOLD would roll it back"
    )
