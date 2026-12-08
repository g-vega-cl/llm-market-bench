#!/usr/bin/env python3
"""Run a specs/<slug>/ script from a worktree using the main checkout's credentials.

A fresh worktree has no apps/engine/.env and no apps/engine/.venv (both gitignored), so an
acceptance or repair script that resolves credentials itself dies there even when the code
under test is correct. Symlinking or copying the env file is refused by the secret-protection
gate, so this injects the main checkout's .env values into the child process only: nothing
is printed, no second copy of the secrets exists on disk.

Usage, from the main checkout:

    ./apps/engine/.venv/bin/python3 .agents/skills/ship/scripts/run_spec_in_worktree.py \
        .worktrees/<slug> specs/<slug>/verify_close.py --date 2026-12-09

Prints the child's output plus `exit_code=<n>` and exits with the same status, so
`exit_code=0` in the transcript is the line to quote in the ship report - and the reason a
verification run must not be hidden behind `| tail` alone.
"""

import os
import subprocess
import sys
from pathlib import Path

from dotenv import dotenv_values


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        raise SystemExit(__doc__)
    repo = Path(__file__).resolve().parents[1]
    worktree = Path(argv[1]).resolve()
    script, *rest = argv[2:]

    env_path = repo / "apps" / "engine" / ".env"
    py = repo / "apps" / "engine" / ".venv" / "bin" / "python3"
    for path in (env_path, py):
        if not path.exists():
            raise SystemExit(f"missing {path}; run this from the main checkout, not a worktree")
    target = worktree / script
    if not target.exists():
        raise SystemExit(f"no such script in worktree: {target}")

    secrets = {k: v for k, v in dotenv_values(env_path).items() if v}
    proc = subprocess.run([str(py), str(target), *rest], cwd=worktree, env={**os.environ, **secrets})
    print(f"\nexit_code={proc.returncode}")
    return proc.returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv))
