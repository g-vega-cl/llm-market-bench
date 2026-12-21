"""Tests for the local predictor lane runner and watchdog (scripts/).

The lane lists are pinned against the workflow files, not against themselves:
a step silently dropped from a lane is exactly the failure this suite exists to
catch, so every command is written out literally here and must also appear in
the workflow the lane replaces.
"""

import importlib.util
import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from subprocess import CompletedProcess

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]

EXPECTED_LANES = {
    "sector": [
        ["tasks/evaluate_predictions.py"],
        ["tasks/predictor_autoresearch.py"],
        ["tasks/sector_predictor.py"],
    ],
    "daily-ar": [
        ["main.py", "daily-autoresearch"],
        ["main.py", "stock-picker-autoresearch"],
    ],
    "autoresearch": [
        ["main.py", "autoresearch"],
        ["-m", "marketing.cli", "--event", "weekly_digest"],
    ],
}

WORKFLOW_BY_LANE = {
    "sector": "sector-predictions.yml",
    "daily-ar": "daily-predictor.yml",
    "autoresearch": "autoresearch.yml",
}

# How each lane's commands appear in its workflow. daily-predictor passes the
# command through a dispatch input, so its first step is the variable form and
# the concrete name is pinned by the inputs list below.
EXPECTED_WORKFLOW_SIGNATURES = {
    "sector": [
        "tasks/evaluate_predictions.py",
        "tasks/predictor_autoresearch.py",
        "tasks/sector_predictor.py",
    ],
    "daily-ar": [
        "main.py ${{ steps.cmd.outputs.command }}",
        "main.py stock-picker-autoresearch",
    ],
    "autoresearch": [
        "main.py autoresearch",
        "-m marketing.cli --event weekly_digest",
    ],
}


def _load(name: str):
    path = REPO_ROOT / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


runner = _load("predictor_lane_runner")
watch = _load("predictor_lane_watch")


@pytest.fixture(autouse=True)
def _restore_env():
    """load_env() mutates os.environ; never leak that into other test modules."""
    snapshot = dict(os.environ)
    yield
    os.environ.clear()
    os.environ.update(snapshot)


def _workflow_run_text(workflow: str) -> str:
    config = yaml.safe_load((REPO_ROOT / ".github" / "workflows" / workflow).read_text())
    chunks = []
    for job in (config.get("jobs") or {}).values():
        for step in job.get("steps", []):
            if "run" in step:
                chunks.append(step["run"])
    return "\n".join(chunks)


def test_lanes_match_an_independent_expectation():
    assert list(runner.LANES) == list(EXPECTED_LANES)
    for lane, expected in EXPECTED_LANES.items():
        assert [args for _, args in runner.LANES[lane]] == expected


def test_every_lane_command_exists_in_the_workflow_it_replaces():
    for lane, signatures in EXPECTED_WORKFLOW_SIGNATURES.items():
        text = _workflow_run_text(WORKFLOW_BY_LANE[lane])
        for signature in signatures:
            assert signature in text, f"{lane}: {signature} missing from {WORKFLOW_BY_LANE[lane]}"

    # The dispatch input list is what makes daily-ar's variable step concrete.
    daily = yaml.safe_load((REPO_ROOT / ".github" / "workflows" / "daily-predictor.yml").read_text())
    choices = daily[True]["workflow_dispatch"]["inputs"]["action"]["options"]
    for command in ("daily-autoresearch", "stock-picker-autoresearch"):
        assert command in choices


def test_workflows_add_no_step_the_lane_omits():
    """The other direction: a step added to a workflow must appear in its lane."""
    import re

    sector = _workflow_run_text("sector-predictions.yml")
    assert len(re.findall(r"tasks/\w+\.py", sector)) == len(runner.LANES["sector"])

    auto = _workflow_run_text("autoresearch.yml")
    python_commands = [
        command for command in re.findall(r"(?:python3|python)\s+(.+)$", auto, re.MULTILINE) if "-m venv" not in command
    ]
    assert len(python_commands) == len(runner.LANES["autoresearch"])

    daily = yaml.safe_load((REPO_ROOT / ".github" / "workflows" / "daily-predictor.yml").read_text())
    steps = daily["jobs"]["run-daily-predictor"]["steps"]
    gated = [step for step in steps if "daily-autoresearch" in str(step.get("if", "")) and "run" in step]
    gated_commands = {
        match.group(1)
        for step in gated
        if (match := re.search(r"main\.py (\S+)", step["run"])) and not match.group(1).startswith("$")
    }
    lane_commands = {args[-1] for _, args in runner.LANES["daily-ar"]}
    assert gated_commands <= lane_commands, gated_commands - lane_commands


def test_load_env_forces_the_local_write_path(monkeypatch, tmp_path):
    (tmp_path / ".env").write_text("ARCHIVE_DB_SERVICE_ROLE_KEY=test-key\n")
    monkeypatch.setattr(runner, "ENGINE_DIR", tmp_path)
    monkeypatch.delenv("PREDICTOR_LANE_DB_URL", raising=False)

    assert runner.load_env() is None
    assert os.environ["ARCHIVE_DB_URL"] == runner.DEFAULT_DB_URL
    assert os.environ["PYTHONPATH"] == "."


def test_load_env_reports_a_missing_env_file(monkeypatch, tmp_path):
    monkeypatch.setattr(runner, "ENGINE_DIR", tmp_path)
    monkeypatch.setattr(runner, "main_worktree", lambda: None)

    assert "no engine .env" in (runner.load_env() or "")


def test_dry_run_does_not_execute_steps(monkeypatch, capsys):
    executed = []
    monkeypatch.setattr(runner, "load_env", lambda: None)
    monkeypatch.setattr(runner, "engine_python", lambda: Path("/usr/bin/python3"))
    monkeypatch.setattr(runner.subprocess, "run", lambda *a, **k: executed.append(a))
    monkeypatch.setattr(runner.sys, "argv", ["runner", "--lane", "sector", "--dry-run"])

    assert runner.main() == 0
    assert executed == []
    output = capsys.readouterr().out
    assert "[dry-run] evaluate:" in output
    assert "lane=sector steps=3" in output


class _NullContext:
    def __enter__(self):
        return None

    def __exit__(self, *exc):
        return False


def _fake_main_env(monkeypatch, tmp_path, lane: str) -> None:
    monkeypatch.setattr(runner, "STATE_DIR", tmp_path)
    monkeypatch.setattr(runner, "load_env", lambda: None)
    monkeypatch.setattr(runner, "engine_python", lambda: Path("/usr/bin/python3"))
    monkeypatch.setattr(runner, "wait_for_db", lambda: None)
    monkeypatch.setattr(runner, "lane_lock", lambda: _NullContext())
    monkeypatch.setattr(runner.sys, "argv", ["runner", "--lane", lane])


def test_failure_short_circuits_and_records_a_failed_receipt(monkeypatch, tmp_path):
    calls = []
    _fake_main_env(monkeypatch, tmp_path, "daily-ar")

    def fake_step(name, args, python, dry_run):
        calls.append(name)
        return {"name": name, "rc": 3, "seconds": 0.1}

    monkeypatch.setattr(runner, "run_step", fake_step)

    assert runner.main() == 1
    # stock-picker-autoresearch carries `always()` in the workflow, so it runs even
    # after the first step fails; the lane still reports failed.
    assert calls == ["daily-autoresearch", "stock-picker-autoresearch"]
    receipt = json.loads((tmp_path / "predictor_lane_daily-ar.json").read_text())
    assert receipt["status"] == "failed"
    assert receipt["steps"][0]["rc"] == 3


def test_running_receipt_exists_before_the_first_step(monkeypatch, tmp_path):
    observed = {}
    _fake_main_env(monkeypatch, tmp_path, "autoresearch")

    def fake_step(name, args, python, dry_run):
        path = tmp_path / "predictor_lane_autoresearch.json"
        observed["status_at_step"] = json.loads(path.read_text())["status"]
        return {"name": name, "rc": 0, "seconds": 0.1}

    monkeypatch.setattr(runner, "run_step", fake_step)

    assert runner.main() == 0
    assert observed["status_at_step"] == "running"


def test_receipts_are_per_lane_files(monkeypatch, tmp_path):
    monkeypatch.setattr(runner, "STATE_DIR", tmp_path)

    runner.write_receipt("sector", {"status": "ok"})
    runner.write_receipt("daily-ar", {"status": "failed"})

    assert json.loads((tmp_path / "predictor_lane_sector.json").read_text()) == {"status": "ok"}
    assert json.loads((tmp_path / "predictor_lane_daily-ar.json").read_text()) == {"status": "failed"}


def test_tolerated_failure_does_not_fail_the_lane(monkeypatch, tmp_path):
    _fake_main_env(monkeypatch, tmp_path, "autoresearch")
    calls = []

    def fake_step(name, args, python, dry_run):
        calls.append(name)
        return {"name": name, "rc": 1 if name == "weekly-digest" else 0, "seconds": 0.1}

    monkeypatch.setattr(runner, "run_step", fake_step)

    assert runner.main() == 0
    assert calls == ["autoresearch", "weekly-digest"]


def test_always_run_step_executes_after_a_failure(monkeypatch, tmp_path):
    _fake_main_env(monkeypatch, tmp_path, "autoresearch")
    calls = []

    def fake_step(name, args, python, dry_run):
        calls.append(name)
        return {"name": name, "rc": 1 if name == "autoresearch" else 0, "seconds": 0.1}

    monkeypatch.setattr(runner, "run_step", fake_step)

    assert runner.main() == 1
    assert calls == ["autoresearch", "weekly-digest"]


def test_ordinary_step_is_skipped_after_a_failure(monkeypatch, tmp_path):
    _fake_main_env(monkeypatch, tmp_path, "sector")
    calls = []

    def fake_step(name, args, python, dry_run):
        calls.append(name)
        return {"name": name, "rc": 1, "seconds": 0.1}

    monkeypatch.setattr(runner, "run_step", fake_step)

    assert runner.main() == 1
    assert calls == ["evaluate"]
    receipt = json.loads((tmp_path / "predictor_lane_sector.json").read_text())
    assert [step.get("skipped") for step in receipt["steps"][1:]] == [True, True]


def _write_receipt(tmp_path: Path, lane: str, payload: dict) -> None:
    (tmp_path / f"predictor_lane_{lane}.json").write_text(json.dumps(payload))


def _quiet_timers(monkeypatch, times=(None, None)):
    monkeypatch.setattr(watch, "timer_enabled", lambda lane: None)
    monkeypatch.setattr(watch, "timer_times", lambda lane: times)


def test_receipt_check_is_silent_before_the_first_timer_fire(monkeypatch, tmp_path):
    """A freshly installed lane has no receipt yet; the next elapse is still ahead."""
    monkeypatch.setattr(watch, "STATE_DIR", tmp_path)
    now = datetime(2026, 12, 15, 12, 30, tzinfo=watch._ET)
    next_elapse = datetime(2026, 12, 20, 19, 0, tzinfo=watch._ET).astimezone(UTC)
    _quiet_timers(monkeypatch, (None, next_elapse))

    assert watch.check_receipts(now=now) == []


def test_receipt_check_reports_a_missing_receipt_after_the_first_slot(monkeypatch, tmp_path):
    monkeypatch.setattr(watch, "STATE_DIR", tmp_path)
    now = datetime(2026, 12, 21, 7, 30, tzinfo=watch._ET)
    first_slot = datetime(2026, 12, 20, 19, 0, tzinfo=watch._ET).astimezone(UTC)
    _quiet_timers(monkeypatch, (first_slot, first_slot + timedelta(days=7)))

    problems = watch.check_receipts(now=now)

    assert any("never recorded a run" in p for p in problems)


def test_receipt_check_is_silent_midweek_after_a_healthy_sunday(monkeypatch, tmp_path):
    finished = datetime(2026, 12, 13, 21, 0, tzinfo=watch._ET).astimezone(UTC)
    for lane in watch.LANES:
        _write_receipt(
            tmp_path,
            lane,
            {
                "status": "ok",
                "finished_at": finished.isoformat(),
                "steps": [],
                "counts": {"rows": 16},
            },
        )
    monkeypatch.setattr(watch, "STATE_DIR", tmp_path)
    _quiet_timers(monkeypatch)

    now = datetime(2026, 12, 16, 7, 30, tzinfo=watch._ET)
    assert watch.check_receipts(now=now) == []


def test_receipt_check_reports_a_missed_sunday_on_the_monday(monkeypatch, tmp_path):
    finished = datetime(2026, 12, 13, 21, 0, tzinfo=watch._ET).astimezone(UTC)
    for lane in watch.LANES:
        _write_receipt(
            tmp_path,
            lane,
            {
                "status": "ok",
                "finished_at": finished.isoformat(),
                "steps": [],
                "counts": {"rows": 16},
            },
        )
    monkeypatch.setattr(watch, "STATE_DIR", tmp_path)
    _quiet_timers(monkeypatch)

    now = datetime(2026, 12, 21, 7, 30, tzinfo=watch._ET)
    problems = watch.check_receipts(now=now)

    assert any("no run for 2026-12-20 19:00 ET slot" in p for p in problems), problems


def test_receipt_check_waits_for_grace_after_the_slot(monkeypatch, tmp_path):
    finished = datetime(2026, 12, 13, 21, 0, tzinfo=watch._ET).astimezone(UTC)
    for lane in watch.LANES:
        _write_receipt(
            tmp_path,
            lane,
            {
                "status": "ok",
                "finished_at": finished.isoformat(),
                "steps": [],
                "counts": {"rows": 16},
            },
        )
    monkeypatch.setattr(watch, "STATE_DIR", tmp_path)
    _quiet_timers(monkeypatch)

    now = datetime(2026, 12, 20, 19, 30, tzinfo=watch._ET)
    assert watch.check_receipts(now=now) == []


def test_timer_times_parses_systemctl_unix_timestamps(monkeypatch):
    seen = []

    def fake_run(args, **kwargs):
        seen.append(args)
        return CompletedProcess(
            args,
            0,
            "LastTriggerUSec=@1766181000\nNextElapseUSecRealtime=@1797811200\n",
            "",
        )

    monkeypatch.setattr(watch.subprocess, "run", fake_run)

    last_trigger, next_elapse = watch.timer_times("sector")

    assert last_trigger == datetime.fromtimestamp(1766181000, UTC)
    assert next_elapse == datetime.fromtimestamp(1797811200, UTC)
    assert "--timestamp=unix" in seen[0]


def test_last_expected_slot_uses_the_previous_week_before_the_slot():
    sunday_before = datetime(2026, 12, 20, 18, 0, tzinfo=watch._ET)
    sunday_at = datetime(2026, 12, 20, 19, 0, tzinfo=watch._ET)

    assert watch.last_expected_slot("sector", sunday_before).date().isoformat() == "2026-12-13"
    assert watch.last_expected_slot("sector", sunday_at).date().isoformat() == "2026-12-20"


def test_receipt_check_reports_missing_lane(monkeypatch, tmp_path):
    monkeypatch.setattr(watch, "STATE_DIR", tmp_path)
    _quiet_timers(monkeypatch)

    problems = watch.check_receipts()

    assert any("sector" in p and "never recorded" in p for p in problems)


def test_receipt_check_reports_a_missed_week(monkeypatch, tmp_path):
    now = datetime(2026, 12, 21, 7, 30, tzinfo=watch._ET)
    stale = (now - timedelta(days=8)).astimezone(UTC).isoformat()
    for lane in watch.LANES:
        _write_receipt(tmp_path, lane, {"status": "ok", "finished_at": stale, "steps": []})
    monkeypatch.setattr(watch, "STATE_DIR", tmp_path)
    _quiet_timers(monkeypatch)

    problems = watch.check_receipts(now=now)

    assert any("h ago" in p for p in problems), problems


def test_receipt_check_reports_a_failed_lane(monkeypatch, tmp_path):
    _write_receipt(
        tmp_path,
        "sector",
        {
            "status": "failed",
            "finished_at": datetime.now(UTC).isoformat(),
            "error": "archive DB unreachable",
            "steps": [{"name": "generate", "rc": 1}],
        },
    )
    monkeypatch.setattr(watch, "STATE_DIR", tmp_path)
    _quiet_timers(monkeypatch)

    problems = watch.check_receipts()

    assert any("archive DB unreachable" in p for p in problems)


def test_receipt_check_reports_a_stuck_running_lane(monkeypatch, tmp_path):
    started = (datetime.now(UTC) - timedelta(hours=3)).isoformat()
    _write_receipt(tmp_path, "sector", {"status": "running", "started_at": started, "steps": []})
    monkeypatch.setattr(watch, "STATE_DIR", tmp_path)
    _quiet_timers(monkeypatch)

    problems = watch.check_receipts()

    assert any("stuck in running" in p for p in problems)


def test_receipt_check_flags_a_short_sector_cycle(monkeypatch, tmp_path):
    for lane in watch.LANES:
        _write_receipt(
            tmp_path,
            lane,
            {
                "status": "ok",
                "finished_at": datetime.now(UTC).isoformat(),
                "steps": [],
                "counts": {"rows": 4},
            },
        )
    monkeypatch.setattr(watch, "STATE_DIR", tmp_path)
    _quiet_timers(monkeypatch)

    problems = watch.check_receipts()

    assert any("only 4 rows" in p for p in problems)


def test_receipt_check_flags_a_sector_ok_without_counts(monkeypatch, tmp_path):
    for lane in watch.LANES:
        payload = {
            "status": "ok",
            "finished_at": datetime.now(UTC).isoformat(),
            "steps": [],
        }
        _write_receipt(tmp_path, lane, payload)
    monkeypatch.setattr(watch, "STATE_DIR", tmp_path)
    _quiet_timers(monkeypatch)

    problems = watch.check_receipts()

    assert any("no row count" in p for p in problems)


def _sync_systemctl(
    exit_mono_us: int,
    status: str = "0",
    enabled: str = "enabled",
    active: str = "inactive",
    seen: list | None = None,
):
    def fake(*args: str):
        if seen is not None:
            seen.append(args)
        if args[0] == "is-enabled":
            return CompletedProcess(args, 0, f"{enabled}\n", "")
        if args[0] == "is-active":
            return CompletedProcess(args, 0, "active\n", "")
        return CompletedProcess(
            args,
            0,
            f"ActiveState={active}\nExecMainExitTimestampMonotonic={exit_mono_us}\nExecMainStatus={status}\n",
            "",
        )

    return fake


def test_sync_check_reports_a_stale_run_inside_the_session(monkeypatch):
    monkeypatch.setattr(watch, "_systemctl", _sync_systemctl(90_000_000_000))
    monkeypatch.setattr(watch, "_monotonic_seconds", lambda: 100_000.0)
    noon_et = datetime(2026, 12, 14, 12, 30, tzinfo=watch._ET)

    problems = watch.check_sync(noon_et)

    assert any("last ran" in problem for problem in problems)


def test_sync_check_asks_the_timer_not_the_oneshot_service(monkeypatch):
    """The oneshot service has no [Install] and answers `static`; the timer is enabled."""
    seen = []
    monkeypatch.setattr(watch, "_systemctl", _sync_systemctl(99_600_000_000, seen=seen))
    monkeypatch.setattr(watch, "_monotonic_seconds", lambda: 100_000.0)

    watch.check_sync(datetime(2026, 12, 14, 12, 30, tzinfo=watch._ET))

    queried = [call for call in seen if call[0] == "is-enabled"]
    assert queried == [("is-enabled", watch.SYNC_TIMER)]


def test_sync_check_is_silent_while_a_run_is_in_flight(monkeypatch):
    monkeypatch.setattr(watch, "_systemctl", _sync_systemctl(0, active="activating"))
    monkeypatch.setattr(watch, "_monotonic_seconds", lambda: 100_000.0)

    assert watch.check_sync(datetime(2026, 12, 14, 12, 30, tzinfo=watch._ET)) == []


def test_sync_check_is_silent_for_a_recent_run(monkeypatch):
    monkeypatch.setattr(watch, "_systemctl", _sync_systemctl(99_600_000_000))
    monkeypatch.setattr(watch, "_monotonic_seconds", lambda: 100_000.0)
    noon_et = datetime(2026, 12, 14, 12, 30, tzinfo=watch._ET)

    assert watch.check_sync(noon_et) == []


def test_sync_check_is_silent_outside_the_session(monkeypatch):
    monkeypatch.setattr(watch, "_systemctl", _sync_systemctl(90_000_000_000))
    monkeypatch.setattr(watch, "_monotonic_seconds", lambda: 100_000.0)
    saturday = datetime(2026, 12, 19, 12, 30, tzinfo=watch._ET)

    assert watch.check_sync(saturday) == []


def test_sync_check_reports_a_disabled_timer(monkeypatch):
    monkeypatch.setattr(watch, "_systemctl", _sync_systemctl(0, enabled="disabled"))
    noon_et = datetime(2026, 12, 14, 12, 30, tzinfo=watch._ET)

    problems = watch.check_sync(noon_et)

    assert any("timer is disabled" in problem for problem in problems)


def test_sync_check_reports_a_failed_last_run(monkeypatch):
    monkeypatch.setattr(watch, "_systemctl", _sync_systemctl(99_600_000_000, status="1"))
    monkeypatch.setattr(watch, "_monotonic_seconds", lambda: 100_000.0)
    noon_et = datetime(2026, 12, 14, 12, 30, tzinfo=watch._ET)

    problems = watch.check_sync(noon_et)

    assert any("exited 1" in problem for problem in problems)


def test_installer_enables_the_timer_and_leaves_the_service_static():
    """The watchdog checks `is-enabled` on the timer, so the installer must enable it."""
    import re

    installer = (REPO_ROOT / "scripts" / "install-sync-alpaca-units.sh").read_text()

    assert "systemctl --user enable --now llm-bench-sync-alpaca.timer" in installer

    def unit_body(unit: str) -> str:
        match = re.search(rf'llm-bench-sync-alpaca\.{unit}" <<EOF\n(.*?)\nEOF', installer, re.DOTALL)
        assert match is not None, f"no heredoc for llm-bench-sync-alpaca.{unit}"
        return match.group(1)

    assert "[Install]" not in unit_body("service")
    assert "WantedBy=timers.target" in unit_body("timer")


def test_receipt_check_reports_a_disabled_timer(monkeypatch, tmp_path):
    monkeypatch.setattr(watch, "STATE_DIR", tmp_path)
    monkeypatch.setattr(watch, "timer_enabled", lambda lane: f"llm-bench-predictor-{lane}.timer is disabled")

    problems = watch.check_receipts()

    assert any("disabled" in p for p in problems)


class FakeDb:
    def __init__(self, responses):
        self.responses = responses

    def get(self, path, **params):
        for pattern, value in self.responses.items():
            if pattern[0] == path and all(params.get(k) == v for k, v in pattern[1]):
                return value
        raise KeyError(f"unexpected query {path} {params}")


def test_cycle_check_flags_a_stale_incomplete_cycle():
    old = (datetime.now(UTC).date() - timedelta(days=10)).isoformat()
    db = FakeDb(
        {
            (
                "sector_predictions",
                (("limit", "1"), ("order", "prediction_date.desc"), ("select", "prediction_date")),
            ): [{"prediction_date": old}],
            (
                "sector_predictions",
                (("prediction_date", f"eq.{old}"), ("select", "model_name,timeframe")),
            ): [{"model_name": "deepseek-flash", "timeframe": "7d"}],
        }
    )

    problems = watch.check_cycle(db)

    assert any("old" in p for p in problems)
    assert any("incomplete" in p for p in problems)


def _complete_sector_cycle_db(prediction_date: str) -> FakeDb:
    rows = [
        {"model_name": model, "timeframe": tf}
        for model in ("deepseek-flash", "gemini", "minimax", "openai")
        for tf in ("7d", "30d", "60d", "90d")
    ]
    return FakeDb(
        {
            (
                "sector_predictions",
                (("limit", "1"), ("order", "prediction_date.desc"), ("select", "prediction_date")),
            ): [{"prediction_date": prediction_date}],
            (
                "sector_predictions",
                (("prediction_date", f"eq.{prediction_date}"), ("select", "model_name,timeframe")),
            ): rows,
        }
    )


def test_cycle_check_is_silent_midweek_when_the_latest_slot_wrote_a_cycle():
    """A Sunday 19:00 ET lane legitimately holds the newest cycle all week."""
    midweek = datetime(2026, 12, 19, 7, 30, tzinfo=watch._ET)
    db = _complete_sector_cycle_db("2026-12-14")

    assert watch.check_cycle(db, now=midweek) == []


def test_cycle_check_accepts_a_fresh_cycle_from_the_sunday_slot():
    monday = datetime(2026, 12, 21, 7, 30, tzinfo=watch._ET)
    db = _complete_sector_cycle_db("2026-12-20")

    assert watch.check_cycle(db, now=monday) == []


def test_cycle_check_reports_a_missed_sunday_slot_on_the_monday():
    monday = datetime(2026, 12, 21, 7, 30, tzinfo=watch._ET)
    db = _complete_sector_cycle_db("2026-12-14")

    problems = watch.check_cycle(db, now=monday)

    assert len(problems) == 1
    assert "old" in problems[0]
    assert "2026-12-20" in problems[0]


def test_cycle_check_waits_for_the_slot_grace():
    slot = datetime(2026, 12, 20, 19, 0, tzinfo=watch._ET)
    db = _complete_sector_cycle_db("2026-12-14")

    assert watch.check_cycle(db, now=slot + timedelta(hours=2)) == []
    assert watch.check_cycle(db, now=slot + timedelta(hours=3, minutes=1)) != []


def test_overdue_check_counts_by_timeframe():
    now = datetime(2026, 12, 19, 12, 0, tzinfo=watch._ET)
    db = FakeDb(
        {
            (
                "sector_predictions",
                (
                    ("select", "timeframe,target_date"),
                    ("status", "eq.pending"),
                    ("target_date", "lt.2026-12-15"),
                ),
            ): [{"timeframe": "30d"}, {"timeframe": "30d"}, {"timeframe": "7d"}]
        }
    )

    problems = watch.check_overdue(db, now=now)

    assert len(problems) == 1
    assert "30d:2" in problems[0]


def test_overdue_check_ignores_midweek_targets_inside_the_evaluation_window():
    """The 2026-11-15 30d rows target 2026-12-15 (Tuesday); the Sun 12-20 slot clears them."""
    now = datetime(2026, 12, 16, 7, 30, tzinfo=watch._ET)
    db = FakeDb(
        {
            (
                "sector_predictions",
                (
                    ("select", "timeframe,target_date"),
                    ("status", "eq.pending"),
                    ("target_date", "lt.2026-12-15"),
                ),
            ): []
        }
    )

    assert watch.check_overdue(db, now=now) == []


def test_overdue_cutoff_is_the_day_after_the_completed_slot_covers():
    """A Sunday slot evaluates target_date <= Monday; only older rows can be stuck."""
    midweek = datetime(2026, 12, 16, 7, 30, tzinfo=watch._ET)
    during_grace = datetime(2026, 12, 20, 19, 30, tzinfo=watch._ET)
    after_grace = datetime(2026, 12, 20, 22, 1, tzinfo=watch._ET)

    assert watch.overdue_cutoff(midweek) == "2026-12-15"
    assert watch.overdue_cutoff(during_grace) == "2026-12-15"
    assert watch.overdue_cutoff(after_grace) == "2026-12-22"
