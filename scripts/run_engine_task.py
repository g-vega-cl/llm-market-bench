"""Run an engine script with the engine env, from a checkout or a worktree.

systemd user units cannot read ``apps/engine/.env`` — the secrets would show up in
``systemctl show`` — and a shell ``source`` mangles values that contain spaces or
quotes. This launcher loads the env exactly the way the predictor lane runner does,
optionally forces writes at the local PostgREST, and then replaces itself with the
target interpreter so the unit supervises one process and one exit status.

Usage:
    python3 scripts/run_engine_task.py [--local-db] apps/engine/scripts/foo.py [args...]
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parent.parent
ENGINE_DIR = REPO_ROOT / "apps" / "engine"
DEFAULT_DB_URL = "http://127.0.0.1:3001"


def main_worktree() -> Path | None:
    """The main checkout, derived from the shared git dir (not sibling order)."""
    import subprocess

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
    candidate = Path(common).parent if common else None
    return candidate if candidate and candidate != REPO_ROOT else None


def env_path() -> Path:
    """The engine .env, borrowing the main checkout's copy from a worktree."""
    local = ENGINE_DIR / ".env"
    if local.exists():
        return local
    main = main_worktree()
    if main is not None:
        borrowed = main / "apps" / "engine" / ".env"
        if borrowed.exists():
            return borrowed
    return local


def engine_python() -> Path | None:
    """The engine interpreter, borrowing the main checkout's venv from a worktree."""
    local = ENGINE_DIR / ".venv" / "bin" / "python3"
    if local.exists():
        return local
    main = main_worktree()
    if main is not None:
        borrowed = main / "apps" / "engine" / ".venv" / "bin" / "python3"
        if borrowed.exists():
            return borrowed
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run an engine script with the engine env"
    )
    parser.add_argument(
        "--local-db",
        action="store_true",
        help=f"force ARCHIVE_DB_URL to the local PostgREST ({DEFAULT_DB_URL})",
    )
    parser.add_argument(
        "target", help="script path, absolute or relative to the repo root"
    )
    parser.add_argument(
        "rest", nargs=argparse.REMAINDER, help="arguments for the target"
    )
    args = parser.parse_args(argv)

    # argparse.REMAINDER swallows anything after the target, so a misplaced flag would
    # reach the target script as an argument and silently leave the DB URL remote.
    if "--local-db" in args.rest:
        parser.error("--local-db must come before the target script")

    path = env_path()
    if not path.exists():
        print(f"no engine .env found at {path}", file=sys.stderr)
        return 2
    load_dotenv(path, override=False)

    if args.local_db:
        # Always the local PostgREST: an env override here is how a "local" run would
        # quietly write through the Cloudflare tunnel instead.
        os.environ["ARCHIVE_DB_URL"] = DEFAULT_DB_URL

    target = Path(args.target)
    if not target.is_absolute():
        target = REPO_ROOT / target
    if not target.exists():
        print(f"target script not found: {target}", file=sys.stderr)
        return 2

    python = engine_python() or Path(sys.executable)
    os.execv(str(python), [str(python), str(target), *args.rest])
    return 0  # unreachable


if __name__ == "__main__":
    sys.exit(main())
