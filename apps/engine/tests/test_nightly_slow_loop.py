"""Hermetic unit tests for scripts/nightly_slow_loop.py candidate filtering and safety caps."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT_PATH = REPO_ROOT / "scripts" / "nightly_slow_loop.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("nightly_slow_loop", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_is_safe_slow_loop_target_blocks_redline_and_high_risk():
    mod = _load_module()
    assert mod.is_safe_slow_loop_target("apps/engine/scripts/trade_watch.py") is True
    assert mod.is_safe_slow_loop_target("db/migrations/20261230_col.sql") is False
    assert mod.is_safe_slow_loop_target("apps/engine/trading/live_trader.py") is False
    assert mod.is_safe_slow_loop_target("apps/engine/execution/portfolio.py") is False
    assert mod.is_safe_slow_loop_target("apps/engine/gate_policies.py") is False
    assert mod.is_safe_slow_loop_target(".github/workflows/ci.yml") is False


def test_parse_triage_inbox_filters_to_existing_green_files(tmp_path: Path):
    mod = _load_module()
    safe_file = tmp_path / "apps" / "engine" / "scripts" / "helper.py"
    safe_file.parent.mkdir(parents=True)
    safe_file.write_text("x = 1\n")
    risky_file = tmp_path / "apps" / "engine" / "trading" / "order.py"
    risky_file.parent.mkdir(parents=True)
    risky_file.write_text("y = 2\n")

    inbox_text = "\n".join(
        [
            "- [x] [UNVERIFIED] `apps/engine/scripts/helper.py:1` - already fixed",
            "- [ ] [UNVERIFIED] `apps/engine/trading/order.py:1` - risky trading file must be skipped",
            "- [ ] [UNVERIFIED] `apps/engine/scripts/missing.py:9` - missing file must be skipped",
            "- [ ] [UNVERIFIED] `apps/engine/scripts/helper.py:1` - clean up redundant branch",
        ]
    )
    found = mod.parse_triage_inbox(inbox_text, tmp_path)
    assert len(found) == 1
    assert found[0].path == "apps/engine/scripts/helper.py"
    assert found[0].line == 1
    assert found[0].slug == "slow-helper-1"


def test_dry_run_cli_returns_valid_json():
    res = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--repo", str(REPO_ROOT), "--limit", "1", "--json"],
        capture_output=True,
        text=True,
        check=True,
    )
    parsed = json.loads(res.stdout)
    assert isinstance(parsed, list)
    for item in parsed:
        assert item["source"] in {"triage-inbox", "forma-bugs"}
        assert not item["path"].startswith("db/migrations/")
