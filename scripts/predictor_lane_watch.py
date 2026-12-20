#!/usr/bin/env python3
"""Watchdog for the local predictor lane. Silent while healthy.

Checks, in order of what actually costs money:
1. the newest sector prediction cycle is from the latest completed Sunday slot and complete (4 models x 4 timeframes),
2. nothing is stuck pending past the last Sunday evaluation's window,
3. every lane timer is enabled and its last receipt says every step exited 0,
4. the FRED series cache is fresh enough for the keyless macro path,
5. the order-status sync ran within the last 90 minutes while the session is open.

Receipt freshness is judged against each lane's own weekly slot, not a fixed
hour age: a healthy Sunday run must stay quiet all week, while a missed Sunday
speaks on the Monday. A timer that has never triggered and whose first elapse
is still ahead is pending install, not a failure.

Any failed check prints one line and the process exits 0, so a Hermes
``no_agent`` job stays quiet unless something is wrong.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

_ET = ZoneInfo("America/New_York")

REPO_ROOT = Path(__file__).resolve().parents[1]
ENGINE_DIR = REPO_ROOT / "apps" / "engine"
STATE_DIR = Path.home() / ".hermes" / "state"
DEFAULT_DB_URL = "http://127.0.0.1:3001"

MAX_CACHE_AGE_DAYS = 5
MAX_RUNNING_HOURS = 2
EXPECTED_MODELS = 4
EXPECTED_TIMEFRAMES = 4
EXPECTED_SECTOR_ROWS = EXPECTED_MODELS * EXPECTED_TIMEFRAMES
LANES = ("sector", "daily-ar", "autoresearch")
# Mirrors OnCalendar in scripts/install-predictor-lane-units.sh:
# weekday (Monday=0), hour, minute, all America/New_York.
LANE_SCHEDULES = {
    "sector": (6, 19, 0),
    "daily-ar": (6, 19, 30),
    "autoresearch": (6, 20, 0),
}
SLOT_GRACE_HOURS = 3


def receipt_path(lane: str) -> Path:
    return STATE_DIR / f"predictor_lane_{lane}.json"


def _engine_env_path() -> Path:
    """The engine .env, borrowing the main checkout's copy from a worktree."""
    env_path = ENGINE_DIR / ".env"
    if env_path.exists():
        return env_path
    try:
        common = subprocess.run(
            [
                "git",
                "-C",
                str(REPO_ROOT),
                "rev-parse",
                "--path-format=absolute",
                "--git-common-dir",
            ],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return env_path
    candidate = Path(common).parent / "apps" / "engine" / ".env" if common else env_path
    return candidate if candidate.exists() else env_path


def client():
    import requests

    load_dotenv(_engine_env_path(), override=False)
    base = os.environ.get("PREDICTOR_LANE_DB_URL", DEFAULT_DB_URL)
    key = os.environ.get("ARCHIVE_DB_SERVICE_ROLE_KEY", "")
    if not key:
        raise RuntimeError("ARCHIVE_DB_SERVICE_ROLE_KEY missing from the engine .env")

    class Client:
        def get(self, path: str, **params):
            params.setdefault("select", "*")
            resp = requests.get(
                f"{base}/rest/v1/{path}"
                if not base.endswith("/rest/v1")
                else f"{base}/{path}",
                params=params,
                headers={"apikey": key, "Authorization": f"Bearer {key}"},
                timeout=30,
            )
            resp.raise_for_status()
            return resp.json()

    return Client()


def parse_ts(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def check_cycle(db, now: datetime | None = None) -> list[str]:
    """Flag a cycle missing from the latest completed Sunday slot.

    The sector lane is weekly (Sun 19:00 America/New_York), so the newest
    ``prediction_date`` legitimately ages up to seven days between slots; compare
    it with the slot's date instead of a wall-clock age.
    """
    problems = []
    latest = db.get(
        "sector_predictions",
        select="prediction_date",
        order="prediction_date.desc",
        limit="1",
    )
    if not latest:
        return ["no sector predictions at all"]
    prediction_date = latest[0]["prediction_date"]
    now_et = (now or datetime.now(_ET)).astimezone(_ET)
    slot = last_completed_slot("sector", now_et)
    cycle_date = datetime.fromisoformat(prediction_date).date()
    if cycle_date < slot.date():
        age = (now_et.date() - cycle_date).days
        problems.append(
            f"newest sector cycle is {age}d old ({prediction_date}) — "
            f"no cycle from the {slot:%Y-%m-%d %H:%M} ET slot"
        )

    rows = db.get(
        "sector_predictions",
        select="model_name,timeframe",
        prediction_date=f"eq.{prediction_date}",
    )
    models = {row["model_name"] for row in rows}
    timeframes = {row["timeframe"] for row in rows}
    if len(models) < EXPECTED_MODELS or len(timeframes) < EXPECTED_TIMEFRAMES:
        problems.append(
            f"cycle {prediction_date} incomplete: {len(rows)} rows, "
            f"{len(models)} models {sorted(models)}, {len(timeframes)} timeframes {sorted(timeframes)}"
        )
    return problems


def last_completed_slot(lane: str, now: datetime | None = None) -> datetime:
    """Most recent weekly slot whose grace window has passed."""
    now_et = (now or datetime.now(_ET)).astimezone(_ET)
    slot = last_expected_slot(lane, now_et)
    if now_et < slot + timedelta(hours=SLOT_GRACE_HOURS):
        slot -= timedelta(days=7)
    return slot


def overdue_cutoff(now: datetime | None = None) -> str:
    """First target_date the latest sector evaluation should already have scored.

    `tasks/evaluate_predictions.py` runs only in the weekly Sunday sector lane and
    on a Sunday scores pending rows with ``target_date <= today + 1`` (Monday), so
    a target that falls midweek legitimately stays pending until the next slot.
    Only rows older than that covered window can be stuck.
    """
    slot = last_completed_slot("sector", now)
    covered_through = slot.date() + timedelta(days=1)
    return (covered_through + timedelta(days=1)).isoformat()


def check_overdue(db, now: datetime | None = None) -> list[str]:
    cutoff = overdue_cutoff(now)
    rows = db.get(
        "sector_predictions",
        select="timeframe,target_date",
        status="eq.pending",
        target_date=f"lt.{cutoff}",
    )
    if not rows:
        return []
    by_timeframe: dict[str, int] = {}
    for row in rows:
        by_timeframe[row["timeframe"]] = by_timeframe.get(row["timeframe"], 0) + 1
    detail = ", ".join(f"{tf}:{count}" for tf, count in sorted(by_timeframe.items()))
    return [f"{len(rows)} sector predictions still pending past target ({detail})"]


def _timer_health_problem(unit: str, run_fn=None) -> str | None:
    """Verify a systemd user timer is both enabled and active."""
    if run_fn is None:

        def run_fn(*args: str):
            return subprocess.run(
                ["systemctl", "--user", *args],
                capture_output=True,
                text=True,
                timeout=10,
            )

    try:
        enabled = run_fn("is-enabled", unit)
    except (OSError, subprocess.SubprocessError) as exc:
        return f"cannot query {unit}: {exc}"
    state = (enabled.stdout or enabled.stderr).strip()
    if state != "enabled":
        return f"{unit} is {state or 'missing'}"
    try:
        active = run_fn("is-active", unit)
    except (OSError, subprocess.SubprocessError) as exc:
        return f"cannot query active state for {unit}: {exc}"
    active_state = (active.stdout or active.stderr).strip()
    if active_state != "active":
        return f"{unit} is {active_state or 'inactive'}"
    return None


def timer_enabled(lane: str) -> str | None:
    """A disabled, inactive, or missing timer is invisible to receipt age for a whole week."""
    unit = f"llm-bench-predictor-{lane}.timer"
    return _timer_health_problem(unit)


def _parse_systemd_timestamp(value: str | None) -> datetime | None:
    """Parse `systemctl --timestamp=unix` output ('@1765...' or empty)."""
    if not value:
        return None
    raw = value.strip().lstrip("@")
    try:
        return datetime.fromtimestamp(int(raw), UTC)
    except (TypeError, ValueError):
        return None


def timer_times(lane: str) -> tuple[datetime | None, datetime | None]:
    """(last trigger, next elapse) for a lane timer; both None when unknown.

    ``LastTriggerUSec`` is empty until the timer fires at least once, which is
    how a freshly installed lane is told apart from one that fired and wrote no
    receipt.
    """
    unit = f"llm-bench-predictor-{lane}.timer"
    try:
        proc = subprocess.run(
            [
                "systemctl",
                "--user",
                "show",
                "--timestamp=unix",
                unit,
                "-p",
                "LastTriggerUSec",
                "-p",
                "NextElapseUSecRealtime",
            ],
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None, None
    props = dict(line.split("=", 1) for line in proc.stdout.splitlines() if "=" in line)
    return (
        _parse_systemd_timestamp(props.get("LastTriggerUSec")),
        _parse_systemd_timestamp(props.get("NextElapseUSecRealtime")),
    )


def last_expected_slot(lane: str, now: datetime | None = None) -> datetime:
    """Most recent scheduled start for a lane, in America/New_York."""
    now = (now or datetime.now(_ET)).astimezone(_ET)
    weekday, hour, minute = LANE_SCHEDULES[lane]
    slot = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    slot -= timedelta(days=(now.weekday() - weekday) % 7)
    if slot > now:
        slot -= timedelta(days=7)
    return slot


def check_receipts(now: datetime | None = None) -> list[str]:
    now = now or datetime.now(UTC)
    problems = []
    for lane in LANES:
        timer_problem = timer_enabled(lane)
        if timer_problem:
            problems.append(f"lane {lane}: {timer_problem}")

        path = receipt_path(lane)
        if not path.exists():
            last_trigger, next_elapse = timer_times(lane)
            if last_trigger is None and next_elapse is not None and next_elapse > now:
                continue  # installed, but its first slot has not arrived yet
            problems.append(f"lane {lane}: never recorded a run ({path.name})")
            continue
        try:
            receipt = json.loads(path.read_text())
        except (json.JSONDecodeError, OSError) as exc:
            problems.append(f"lane {lane}: receipt unreadable ({exc})")
            continue

        status = receipt.get("status")
        if status == "running":
            started = receipt.get("started_at")
            if started:
                try:
                    age = now - parse_ts(str(started))
                except ValueError:
                    problems.append(f"lane {lane}: malformed started_at ({started!r})")
                    continue
                if age > timedelta(hours=MAX_RUNNING_HOURS):
                    problems.append(
                        f"lane {lane}: stuck in running for {age.total_seconds() / 3600:.1f}h"
                    )
        elif status != "ok":
            failed = [
                step.get("name")
                for step in receipt.get("steps") or []
                if step.get("rc") not in (0, None)
            ]
            reason = receipt.get("error") or f"failed at {failed or 'unknown step'}"
            problems.append(f"lane {lane}: last run {status} — {reason}")

        finished = receipt.get("finished_at")
        if finished:
            try:
                finished_at = parse_ts(str(finished))
            except ValueError:
                problems.append(f"lane {lane}: malformed finished_at ({finished!r})")
                continue
            slot = last_expected_slot(lane, now)
            if finished_at < slot and now > slot + timedelta(hours=SLOT_GRACE_HOURS):
                age_hours = (now - finished_at).total_seconds() / 3600
                problems.append(
                    f"lane {lane}: no run for {slot:%Y-%m-%d %H:%M} ET slot "
                    f"(last finished {age_hours:.0f}h ago)"
                )
        elif status != "running":
            problems.append(f"lane {lane}: receipt has no finished_at")

        counts = receipt.get("counts")
        if lane == "sector" and status == "ok":
            rows = counts.get("rows") if isinstance(counts, dict) else None
            if not isinstance(rows, int):
                problems.append(
                    "lane sector: receipt carries no row count, so a silent zero is invisible"
                )
            elif rows < EXPECTED_SECTOR_ROWS:
                problems.append(
                    f"lane sector: run reported only {rows} rows for the newest cycle"
                )
    return problems


SYNC_UNIT = "llm-bench-sync-alpaca.service"
SYNC_TIMER = "llm-bench-sync-alpaca.timer"
SYNC_MAX_AGE_MINUTES = 90
_SESSION_OPEN = (9, 30)
_SESSION_CLOSE = (16, 0)


def _systemctl(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["systemctl", "--user", *args], capture_output=True, text=True, timeout=10
    )


def _monotonic_seconds() -> float:
    """CLOCK_MONOTONIC, the same clock systemd stamps ExecMainExitTimestampMonotonic with.

    ``/proc/uptime`` is CLOCK_BOOTTIME: it keeps counting through suspend while the
    systemd stamp does not, so a resume would invent hours of staleness.
    """
    return time.clock_gettime(time.CLOCK_MONOTONIC)


def check_sync(now: datetime | None = None) -> list[str]:
    """The order-status sync runs every 15 minutes while the session is open.

    A gap there is what left eleven fills reading SUBMITTED on 2026-12-14: GitHub's
    cron fired zero times that day. Outside the session the rule stays silent.
    """
    # The timer is the enabled/active unit; the oneshot service has no [Install] and answers
    # `static`, so enabling and active state are checked on the timer.
    timer_problem = _timer_health_problem(SYNC_TIMER, run_fn=_systemctl)
    if timer_problem:
        return [timer_problem]

    now = now or datetime.now(_ET)
    in_session = (
        now.weekday() < 5 and _SESSION_OPEN <= (now.hour, now.minute) <= _SESSION_CLOSE
    )
    if not in_session:
        return []

    shown = _systemctl(
        "show",
        SYNC_UNIT,
        "-p",
        "ActiveState",
        "-p",
        "ExecMainExitTimestampMonotonic",
        "-p",
        "ExecMainStatus",
    )
    props = dict(
        line.split("=", 1) for line in shown.stdout.splitlines() if "=" in line
    )
    if props.get("ActiveState") in ("active", "activating", "reloading"):
        return []  # a run is in flight; there is nothing to judge yet

    mono_now = _monotonic_seconds()
    try:
        exit_us = int(props.get("ExecMainExitTimestampMonotonic") or 0)
    except ValueError:
        exit_us = 0
    raw_status = (props.get("ExecMainStatus") or "").strip()
    if exit_us <= 0:
        if mono_now / 60 < SYNC_MAX_AGE_MINUTES and raw_status in ("", "0"):
            return []  # post-reboot early grace window before first scheduled run
        return [f"{SYNC_UNIT} has never finished a run"]

    age_minutes = max(0.0, (mono_now - exit_us / 1_000_000) / 60)
    if age_minutes > SYNC_MAX_AGE_MINUTES:
        return [
            f"{SYNC_UNIT} last ran {age_minutes:.0f} min ago — fills are not reaching the site"
        ]
    if raw_status and raw_status != "0":
        return [f"{SYNC_UNIT} last run exited {raw_status}"]
    return []


def check_fred_cache(db) -> list[str]:
    rows = db.get(
        "fred_series_cache", select="fetched_at", order="fetched_at.desc", limit="1"
    )
    if not rows:
        return ["fred_series_cache is empty (keyless macro path has no fallback)"]
    age = datetime.now(UTC) - parse_ts(str(rows[0]["fetched_at"]))
    if age > timedelta(days=MAX_CACHE_AGE_DAYS):
        return [
            f"fred_series_cache newest row is {age.days}d old — add FRED_API_KEY or refresh from the daily lane"
        ]
    return []


def main() -> int:
    parser = argparse.ArgumentParser(description="Predictor lane watchdog")
    parser.add_argument(
        "--verbose", action="store_true", help="print the healthy summary too"
    )
    args = parser.parse_args()

    problems: list[str] = []
    try:
        db = client()
    except Exception as exc:  # noqa: BLE001 - report, never crash the cron job
        problems.append(f"config/connect error: {type(exc).__name__}: {exc}")
        db = None

    if db is not None:
        for check in (check_cycle, check_overdue, check_fred_cache):
            try:
                problems += check(db)
            except Exception as exc:  # noqa: BLE001
                problems.append(f"{check.__name__} failed: {type(exc).__name__}: {exc}")

    try:
        problems += check_receipts()
    except Exception as exc:  # noqa: BLE001
        problems.append(f"receipt check failed: {type(exc).__name__}: {exc}")

    try:
        problems += check_sync()
    except Exception as exc:  # noqa: BLE001
        problems.append(f"sync check failed: {type(exc).__name__}: {exc}")

    if problems:
        print("PREDICTOR LANE: " + "; ".join(problems))
        return 0
    if args.verbose:
        print(
            "PREDICTOR LANE: healthy — cycle complete, no overdue rows, every timer enabled, "
            "receipts current or not yet due, FRED cache fresh, order sync current"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
