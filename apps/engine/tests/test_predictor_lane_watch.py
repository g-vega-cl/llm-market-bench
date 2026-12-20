"""Hermetic regression tests for scripts/predictor_lane_watch.py.

No network, no systemd, no sleep.
"""

from __future__ import annotations

import importlib.util
import json
import re
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[3]
MODULE_PATH = ROOT / "scripts" / "predictor_lane_watch.py"
INSTALL_SCRIPT = ROOT / "scripts" / "install-predictor-lane-units.sh"

_spec = importlib.util.spec_from_file_location("predictor_lane_watch", MODULE_PATH)
assert _spec and _spec.loader
plw = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(plw)

ET = ZoneInfo("America/New_York")


def _completed(stdout: str = "", stderr: str = "", returncode: int = 0) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(args=["systemctl"], returncode=returncode, stdout=stdout, stderr=stderr)


def test_lane_schedules_match_install_unit_script():
    text = INSTALL_SCRIPT.read_text()
    weekdays = {"Mon": 0, "Tue": 1, "Wed": 2, "Thu": 3, "Fri": 4, "Sat": 5, "Sun": 6}
    matches = re.findall(r'^write_unit\s+(\S+)\s+"(\w+)\s+(\d{2}):(\d{2})\s+America/New_York"', text, re.MULTILINE)
    parsed = {lane: (weekdays[day], int(hour), int(minute)) for lane, day, hour, minute in matches}
    assert parsed == plw.LANE_SCHEDULES


def test_malformed_timestamps_report_only_that_lane_and_continue(monkeypatch, tmp_path):
    monkeypatch.setattr(plw, "STATE_DIR", tmp_path)
    monkeypatch.setattr(plw, "timer_enabled", lambda _lane: None)

    (tmp_path / "predictor_lane_sector.json").write_text(
        json.dumps({"status": "running", "started_at": "not-a-timestamp"})
    )
    (tmp_path / "predictor_lane_daily-ar.json").write_text(json.dumps({"status": "ok", "finished_at": "also-bad"}))
    (tmp_path / "predictor_lane_autoresearch.json").write_text(
        json.dumps({"status": "failed", "error": "boom", "finished_at": "2026-12-20T01:00:00Z"})
    )

    problems = plw.check_receipts(now=datetime(2026, 12, 20, 12, 0, tzinfo=UTC))
    joined = "\n".join(problems)
    assert "lane sector:" in joined and "started_at" in joined
    assert "lane daily-ar:" in joined and "finished_at" in joined
    assert "lane autoresearch:" in joined and "boom" in joined


def test_timer_enabled_requires_active_state(monkeypatch):
    def fake_run(cmd, **_kwargs):
        if "is-enabled" in cmd:
            return _completed(stdout="enabled\n")
        if "is-active" in cmd:
            return _completed(stdout="inactive\n", returncode=3)
        raise AssertionError(cmd)

    monkeypatch.setattr(plw.subprocess, "run", fake_run)
    problem = plw.timer_enabled("sector")
    assert problem is not None
    assert "inactive" in problem


def test_check_sync_requires_active_timer(monkeypatch):
    def fake_systemctl(*args):
        if args[0] == "is-enabled":
            return _completed(stdout="enabled\n")
        if args[0] == "is-active":
            return _completed(stdout="inactive\n", returncode=3)
        raise AssertionError(args)

    monkeypatch.setattr(plw, "_systemctl", fake_systemctl)
    problems = plw.check_sync(now=datetime(2026, 12, 18, 11, 0, tzinfo=ET))
    assert len(problems) == 1
    assert "inactive" in problems[0]


def test_check_sync_handles_post_reboot_empty_status_and_boot_grace(monkeypatch):
    def fake_systemctl(*args):
        if args[0] == "is-enabled":
            return _completed(stdout="enabled\n")
        if args[0] == "is-active":
            return _completed(stdout="active\n")
        if args[0] == "show":
            return _completed(stdout="ActiveState=inactive\nExecMainExitTimestampMonotonic=0\nExecMainStatus=\n")
        raise AssertionError(args)

    monkeypatch.setattr(plw, "_systemctl", fake_systemctl)
    session_now = datetime(2026, 12, 18, 11, 0, tzinfo=ET)  # Friday 11:00 ET

    # Within boot grace window (< 90m uptime): no false alert.
    monkeypatch.setattr(plw, "_monotonic_seconds", lambda: 15 * 60.0)
    assert plw.check_sync(now=session_now) == []

    # Past boot grace window: clearly reports never finished a run (not empty ExecMainStatus).
    monkeypatch.setattr(plw, "_monotonic_seconds", lambda: 180 * 60.0)
    problems = plw.check_sync(now=session_now)
    assert problems == [f"{plw.SYNC_UNIT} has never finished a run"]


def test_check_sync_ignores_empty_exec_main_status_after_recent_exit(monkeypatch):
    def fake_systemctl(*args):
        if args[0] == "is-enabled":
            return _completed(stdout="enabled\n")
        if args[0] == "is-active":
            return _completed(stdout="active\n")
        if args[0] == "show":
            return _completed(
                stdout=(
                    f"ActiveState=inactive\nExecMainExitTimestampMonotonic={int(1000 * 1_000_000)}\nExecMainStatus=\n"
                )
            )
        raise AssertionError(args)

    monkeypatch.setattr(plw, "_systemctl", fake_systemctl)
    monkeypatch.setattr(plw, "_monotonic_seconds", lambda: 1300.0)  # 5m ago
    assert plw.check_sync(now=datetime(2026, 12, 18, 11, 0, tzinfo=ET)) == []
