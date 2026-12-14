#!/usr/bin/env python3
"""Run a predictor lane locally, the way the GitHub workflows run it.

Each lane executes the same ordered command list its workflow used before the
`schedule:` trigger was removed, as separate engine subprocesses against the
local PostgREST write path. A per-lane receipt lands in
``~/.hermes/state/predictor_lane_<lane>.json``: a running receipt before the
first step (so a kill at the systemd cap still leaves evidence) and a final one
with per-step exit codes, elapsed time, and the sector row counts.

Lanes are serialised by a file lock: after downtime ``Persistent=true`` starts
all three timers at once, and three concurrent LLM-heavy lanes is the worst case
for provider rate limits and the engine's DB writes.

Usage:
    predictor_lane_runner.py --lane sector
    predictor_lane_runner.py --lane daily-ar
    predictor_lane_runner.py --lane autoresearch
    predictor_lane_runner.py --lane sector --dry-run
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[1]
ENGINE_DIR = REPO_ROOT / "apps" / "engine"
STATE_DIR = Path.home() / ".hermes" / "state"
LOCK_PATH = STATE_DIR / "predictor_lane.lock"
DEFAULT_DB_URL = "http://127.0.0.1:3001"
STEP_TIMEOUT_S = 1800
DB_READY_TIMEOUT_S = 60

# Workflow gate semantics carried over: these steps ran with `always()` (so a
# failed earlier step must not skip them) and, for the digest, `continue-on-error`
# (a Telegram hiccup must not mark the lane failed).
ALWAYS_RUN = {"stock-picker-autoresearch", "weekly-digest"}
TOLERATED_FAILURE = {"weekly-digest"}

# Mirrors the workflow command lists exactly; test_predictor_lane_runner parses
# the YAML so this cannot silently drift.
LANES: dict[str, list[tuple[str, list[str]]]] = {
    "sector": [
        ("evaluate", ["tasks/evaluate_predictions.py"]),
        ("sector-autoresearch", ["tasks/predictor_autoresearch.py"]),
        ("generate", ["tasks/sector_predictor.py"]),
    ],
    "daily-ar": [
        ("daily-autoresearch", ["main.py", "daily-autoresearch"]),
        ("stock-picker-autoresearch", ["main.py", "stock-picker-autoresearch"]),
    ],
    "autoresearch": [
        ("autoresearch", ["main.py", "autoresearch"]),
        ("weekly-digest", ["-m", "marketing.cli", "--event", "weekly_digest"]),
    ],
}


def main_worktree() -> Path | None:
    """The main checkout, derived from the shared git dir (not sibling order)."""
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
        return None
    if not common:
        return None
    candidate = Path(common).parent
    return candidate if candidate != REPO_ROOT else None


def engine_python() -> Path | None:
    """This checkout's engine venv, else the main worktree's, else None."""
    candidates = [ENGINE_DIR / ".venv" / "bin" / "python3"]
    main = main_worktree()
    if main is not None:
        candidates.append(main / "apps" / "engine" / ".venv" / "bin" / "python3")
    return next((path for path in candidates if path.exists()), None)


def load_env() -> str | None:
    """Load the engine env and force writes at the local PostgREST.

    Worktrees carry no ``.env``, so a manual re-run from one borrows the main
    checkout's copy rather than launching keyless subprocesses.
    """
    env_path = ENGINE_DIR / ".env"
    if not env_path.exists():
        main = main_worktree()
        if main is not None:
            env_path = main / "apps" / "engine" / ".env"
    if not env_path.exists():
        return f"no engine .env found at {ENGINE_DIR / '.env'} or the main checkout"
    load_dotenv(env_path, override=False)
    os.environ["ARCHIVE_DB_URL"] = os.environ.get(
        "PREDICTOR_LANE_DB_URL", DEFAULT_DB_URL
    )
    os.environ.setdefault("PYTHONPATH", ".")
    return None


def receipt_path(lane: str) -> Path:
    return STATE_DIR / f"predictor_lane_{lane}.json"


def write_receipt(lane: str, receipt: dict[str, object]) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    path = receipt_path(lane)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(receipt, indent=2, default=str))
    tmp.replace(path)


@contextmanager
def lane_lock() -> Iterator[None]:
    """Serialise lanes so a boot catch-up cannot run three model-heavy jobs at once."""
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    with open(LOCK_PATH, "w") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def wait_for_db() -> str | None:
    """The local PostgREST can be seconds behind a boot catch-up."""
    import requests

    key = os.environ.get("ARCHIVE_DB_SERVICE_ROLE_KEY", "")
    base = os.environ["ARCHIVE_DB_URL"].rstrip("/")
    deadline = time.monotonic() + DB_READY_TIMEOUT_S
    while time.monotonic() < deadline:
        try:
            if requests.get(
                f"{base}/sector_predictions",
                params={"select": "id", "limit": "1"},
                headers={"apikey": key, "Authorization": f"Bearer {key}"},
                timeout=10,
            ).ok:
                return None
        except requests.RequestException:
            pass
        time.sleep(2)
    return f"archive DB unreachable at {base} after {DB_READY_TIMEOUT_S}s"


def sector_counts() -> dict[str, object]:
    """Row counts that tell a silent zero from a good run (read-only)."""
    import requests

    key = os.environ.get("ARCHIVE_DB_SERVICE_ROLE_KEY", "")
    headers = {"apikey": key, "Authorization": f"Bearer {key}"}
    base = os.environ["ARCHIVE_DB_URL"].rstrip("/")

    latest = requests.get(
        f"{base}/sector_predictions",
        params={
            "select": "prediction_date",
            "order": "prediction_date.desc",
            "limit": "1",
        },
        headers=headers,
        timeout=30,
    ).json()
    if not latest:
        return {"rows": 0}
    prediction_date = latest[0]["prediction_date"]
    rows = requests.get(
        f"{base}/sector_predictions",
        params={"select": "id", "prediction_date": f"eq.{prediction_date}"},
        headers=headers,
        timeout=30,
    ).json()
    pending = requests.get(
        f"{base}/sector_predictions",
        params={"select": "id", "status": "eq.pending"},
        headers={**headers, "Prefer": "count=exact", "Range": "0-0"},
        timeout=30,
    )
    pending_total = int((pending.headers.get("content-range") or "*/0").split("/")[-1])
    return {
        "prediction_date": prediction_date,
        "rows": len(rows),
        "pending_total": pending_total,
    }


def run_step(
    name: str, args: list[str], python: Path, dry_run: bool
) -> dict[str, object]:
    command = [str(python), *args]
    if dry_run:
        print(f"[dry-run] {name}: {' '.join(command)} (cwd={ENGINE_DIR})", flush=True)
        return {"name": name, "rc": 0, "seconds": 0.0, "dry_run": True}

    started = time.monotonic()
    print(f"=== {name} start {datetime.now(UTC):%H:%M:%SZ}", flush=True)
    try:
        proc = subprocess.run(
            command,
            cwd=ENGINE_DIR,
            env=os.environ.copy(),
            timeout=STEP_TIMEOUT_S,
            check=False,
        )
        rc = proc.returncode
    except subprocess.TimeoutExpired:
        rc = -1
        print(f"=== {name} TIMEOUT after {STEP_TIMEOUT_S}s", flush=True)
    elapsed = round(time.monotonic() - started, 1)
    print(f"=== {name} exit={rc} {elapsed}s", flush=True)
    return {"name": name, "rc": rc, "seconds": elapsed}


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a predictor lane locally")
    parser.add_argument("--lane", required=True, choices=sorted(LANES))
    parser.add_argument(
        "--dry-run", action="store_true", help="print the step plan and exit"
    )
    args = parser.parse_args()

    lane = args.lane
    steps = LANES[lane]

    if args.dry_run:
        env_error = load_env()
        if env_error:
            print(f"[dry-run] env: {env_error}")
        python = engine_python()
        print(f"[dry-run] python={python}")
        for name, step_args in steps:
            run_step(name, step_args, python or Path("python3"), dry_run=True)
        print(
            f"[dry-run] lane={lane} steps={len(steps)} db_url={os.environ.get('ARCHIVE_DB_URL', DEFAULT_DB_URL)}"
        )
        return 0

    with lane_lock():
        env_error = load_env()
        python = engine_python()
        receipt: dict[str, object] = {
            "lane": lane,
            "status": "running",
            "started_at": datetime.now(UTC).isoformat(),
            "steps": [],
        }
        write_receipt(lane, receipt)

        failure = env_error or (
            None if python else "engine venv not found in this or the main checkout"
        )
        if failure is None:
            failure = wait_for_db()

        results: list[dict[str, object]] = []
        ok = failure is None
        if failure is None and python is not None:
            for name, step_args in steps:
                if not ok and name not in ALWAYS_RUN:
                    results.append({"name": name, "rc": None, "skipped": True})
                    continue
                result = run_step(name, step_args, python, dry_run=False)
                results.append(result)
                if result["rc"] != 0 and name not in TOLERATED_FAILURE:
                    ok = False

        receipt.update(
            {
                "status": "ok" if ok else "failed",
                "finished_at": datetime.now(UTC).isoformat(),
                "db_url": os.environ.get("ARCHIVE_DB_URL", DEFAULT_DB_URL),
                "steps": results,
            }
        )
        if failure:
            receipt["error"] = failure
        if lane == "sector" and ok:
            try:
                receipt["counts"] = sector_counts()
            except Exception as exc:  # noqa: BLE001 - receipt is best-effort
                receipt["counts"] = {"error": f"{type(exc).__name__}: {exc}"}

        write_receipt(lane, receipt)
        suffix = f" ({failure})" if failure else ""
        print(
            f"LANE {lane} {'OK' if ok else 'FAILED'}{suffix} — receipt {receipt_path(lane)}"
        )
        return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
