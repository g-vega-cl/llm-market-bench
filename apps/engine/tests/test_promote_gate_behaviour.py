"""Behavioural guard for promote_to_primary.sh's gates.

The structural assertions in test_secondary_cluster_config.py cannot distinguish a gate that is
present from one that is bypassable — every string can be there while the comparison is wrong. This
runs the real script with a stub `docker` on PATH and asserts exit codes:

- a standby 190 MB behind, or with no receiver row, refuses
- a receiver that still claims 'streaming' but has been silent for five minutes refuses
- PROMOTE_MAX_LAG_MB=08 (octal-looking) does not silently disable the comparison
- an unreadable pg_is_in_recovery() refuses rather than reporting PASS
- --check-only labels a forced pass as forced, and mutates nothing

The same reasoning applies to lock contention: the deploy watcher records a SHA as attempted before
invoking the deployer, so "busy" must look different from "failed" end to end, and the rebind helper
must speak the same exit code.

Hermetic: temp directories, PATH stubs and held flock files only — no docker daemon, no database, no
network, no ssh. Both probes together run in well under a second, which is above the <100 ms
unit-test guideline but buys the only coverage that catches a semantically dead gate.
"""

import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
PROBE = REPO_ROOT / "apps" / "engine" / "tests" / "fixtures" / "promote_gate_probe.sh"
LOCK_PROBE = REPO_ROOT / "apps" / "engine" / "tests" / "fixtures" / "deploy_lock_probe.sh"
ARCHIVE = REPO_ROOT / "docker" / "archive"


def test_promote_gates_behave_as_documented():
    result = subprocess.run(
        ["bash", str(PROBE), str(REPO_ROOT)],
        capture_output=True,
        text=True,
        timeout=120,
    )

    assert result.returncode == 0, (
        f"promote gate probe failed\n--- stdout ---\n{result.stdout}\n--- stderr ---\n{result.stderr}"
    )
    assert "failed=0" in result.stdout, result.stdout


def _run_probe(path):
    result = subprocess.run(["bash", str(path), str(REPO_ROOT)], capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, (
        f"{path.name} failed\n--- stdout ---\n{result.stdout}\n--- stderr ---\n{result.stderr}"
    )
    assert "failed=0" in result.stdout, result.stdout
    return result.stdout


def test_deployers_exit_75_when_the_lock_is_held():
    """Contention must be distinguishable from failure, or the watcher drops the commit."""
    out = _run_probe(LOCK_PROBE)
    assert out.count("exits 75 on contention") == 3, out


def test_rebind_contention_uses_the_same_exit_code():
    """The retry protocol must not stop at the rebind helper's boundary."""
    content = (ARCHIVE / "ensure_proxy_config.sh").read_text(encoding="utf-8")
    code = "\n".join(line for line in content.splitlines() if not line.lstrip().startswith("#"))
    flock_at = code.index("flock -w 300 9")
    exit_at = code.index("exit 75", flock_at)
    assert exit_at > flock_at, "the rebind lock must exit 75 (EX_TEMPFAIL), not 1"


def test_watcher_rewinds_instead_of_skipping_on_75():
    """The watcher records the SHA before deploying, so 75 must rewind it."""
    content = (ARCHIVE / "watch_web_deploy.sh").read_text(encoding="utf-8")
    code = "\n".join(line for line in content.splitlines() if not line.lstrip().startswith("#"))
    deploy_at = code.index("deploy_web.sh")
    retry_at = code.index("-eq 75", deploy_at)
    rewind_at = code.index('echo "${LAST_SHA}" > "${STATE_FILE}"', retry_at)
    ok_at = code.index("status ok", rewind_at)
    assert deploy_at < retry_at < rewind_at < ok_at
