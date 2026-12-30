"""Hermetic unit tests for scripts/ship_preflight.py deterministic routing and blast-radius classification."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT_PATH = REPO_ROOT / "scripts" / "ship_preflight.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("ship_preflight", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_classify_blast_radius_green_for_small_isolated_edits():
    mod = _load_module()
    lane, reasons = mod.classify_blast_radius(
        ["apps/engine/scripts/trade_watch.py", "apps/engine/scripts/test_trade_watch_predicates.py", "wiki/index.md"],
        redline_paths=[],
    )
    assert lane == "green"
    assert reasons == ["low-risk isolated scope"]


def test_classify_blast_radius_red_for_migrations_trading_or_many_prod_files():
    mod = _load_module()
    lane_mig, reasons_mig = mod.classify_blast_radius(
        ["db/migrations/20261230_add_col.sql"], ["db/migrations/20261230_add_col.sql"]
    )
    assert lane_mig == "red"
    assert any("red-line" in r for r in reasons_mig)

    lane_many, reasons_many = mod.classify_blast_radius(
        ["apps/engine/a.py", "apps/engine/b.py", "apps/engine/c.py"],
        redline_paths=[],
    )
    assert lane_many == "red"
    assert any("3 production files" in r for r in reasons_many)


def test_minipc_deploy_postgrest_and_dirty_rsync_detection():
    mod = _load_module()
    needed, triggers = mod.needs_minipc_deploy(["wiki/index.md", "apps/web/src/App.tsx"])
    assert not needed and triggers == []

    needed2, triggers2 = mod.needs_minipc_deploy(["apps/engine/trading/live_trader.py", "db/migrations/001.sql"])
    assert needed2 and len(triggers2) == 2
    assert mod.needs_postgrest_probe(["db/migrations/001.sql"]) is True
    assert mod.needs_postgrest_probe(["apps/engine/trading/live_trader.py"]) is False

    collisions = mod.detect_dirty_rsync_collisions(["apps/engine/scripts/trade_watch.py", "wiki/index.md"])
    assert collisions == ["apps/engine/scripts/trade_watch.py"]


def test_recommend_verify_command_routes_by_scope():
    mod = _load_module()
    assert mod.recommend_verify_command(["AGENTS.md", "wiki/index.md"]).endswith("--fast")
    assert mod.recommend_verify_command(["apps/engine/core/foo.py"]).endswith("--engine")
    assert mod.recommend_verify_command(["apps/web/src/App.tsx"]).endswith("--web")
    assert mod.recommend_verify_command(["apps/engine/core/foo.py", "apps/web/src/App.tsx"]).endswith("verify.sh")
    assert mod.recommend_verify_command(["db/migrations/001.sql"]).endswith("verify.sh")


def test_cli_json_on_temp_git_repo(tmp_path: Path):
    subprocess.run(["git", "init", "-b", "main", str(tmp_path)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(tmp_path), "config", "user.email", "test@example.com"], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "config", "user.name", "Test"], check=True)
    (tmp_path / "README.md").write_text("init\n")
    subprocess.run(["git", "-C", str(tmp_path), "add", "README.md"], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "commit", "-m", "chore: init"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(tmp_path), "branch", "origin/main"], check=True)

    mig_dir = tmp_path / "db" / "migrations"
    mig_dir.mkdir(parents=True)
    (mig_dir / "20261230_test.sql").write_text("SELECT 1;\n")
    subprocess.run(["git", "-C", str(tmp_path), "add", "db/migrations/20261230_test.sql"], check=True)

    res = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--cwd", str(tmp_path), "--base", "origin/main", "--json"],
        capture_output=True,
        text=True,
        check=True,
    )
    payload = json.loads(res.stdout)
    assert payload["blast_radius"] == "red"
    assert payload["needs_minipc_deploy"] is True
    assert payload["needs_postgrest_probe"] is True
    assert payload["redline_paths"] == ["db/migrations/20261230_test.sql"]
