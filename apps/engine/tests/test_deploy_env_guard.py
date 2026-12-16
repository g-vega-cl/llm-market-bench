"""Guards against `deploy_secondary.sh` shipping a dirty tree or deleting the edge host's env files.

`deploy_secondary.sh` syncs `apps/engine/` and `apps/free_llm_proxy/` with `--delete`. A checkout
without the gitignored `.env` — a fresh worktree, a clean clone — therefore removes the file on the
host serving production, and the "sync .env if present" steps then skip silently. The failure appears
later as `docker compose` refusing to start a container whose `env_file` is gone, which reads like a
compose problem rather than a missing credential. The rsyncs also copy the working tree, not HEAD, so
an uncommitted edit under a synced path rides to the edge and into the rebuilt image.

Two properties are pinned here, and `fixtures/deploy_env_probe.sh` proves both against stubbed
ssh/rsync/git: the run refuses before touching the remote when it would delete an env file or when a
synced path is dirty, and every `--delete` sync carries `--exclude .env` as defence in depth.
"""

import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
PROBE = REPO_ROOT / "apps" / "engine" / "tests" / "fixtures" / "deploy_env_probe.sh"
DEPLOY_SCRIPT = REPO_ROOT / "docker" / "archive" / "deploy_secondary.sh"


def test_deploy_refuses_to_delete_remote_env_files():
    result = subprocess.run(
        ["bash", str(PROBE), str(REPO_ROOT)],
        capture_output=True,
        text=True,
        timeout=120,
    )

    assert result.returncode == 0, (
        f"deploy env probe failed\n--- stdout ---\n{result.stdout}\n--- stderr ---\n{result.stderr}"
    )
    assert "failed=0" in result.stdout, result.stdout


def test_env_guard_runs_before_the_first_rsync():
    """A guard placed after the sync it protects is not a guard."""
    content = DEPLOY_SCRIPT.read_text(encoding="utf-8")
    code = "\n".join(line for line in content.splitlines() if not line.lstrip().startswith("#"))

    guard_at = code.index("would remove it")
    first_rsync = code.index("rsync -avz")
    assert guard_at < first_rsync, "the env-file guard must run before any rsync, or the deletion has already happened"


def test_tree_guard_runs_before_the_first_rsync_and_covers_every_synced_path():
    """The dirty-tree refusal must precede every rsync and name every path the script syncs."""
    content = DEPLOY_SCRIPT.read_text(encoding="utf-8")
    code = "\n".join(line for line in content.splitlines() if not line.lstrip().startswith("#"))

    guard_at = code.index("dirty working tree")
    first_rsync = code.index("rsync -avz")
    assert guard_at < first_rsync, (
        "the dirty-tree guard must run before any rsync, or the sync has already shipped the edit"
    )

    for path in ("apps/engine", "apps/free_llm_proxy", "docker/archive", "packages/config"):
        assert f'"{path}"' in code[:first_rsync], f"the dirty-tree guard must cover synced path {path}"
