"""Fail-closed behaviour of scripts/backup_dump.sh.

Every case runs the real script with a stubbed dump command. The script must
never leave an object behind when any stage of the pipeline fails, and must
refuse to write at all when the target mount is absent — otherwise a nightly
run silently fills the internal SSD instead of the drive.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from shutil import which

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts" / "backup_dump.sh"


def _gpg_available() -> bool:
    return which("gpg") is not None and which("zstd") is not None


pytestmark = pytest.mark.skipif(not _gpg_available(), reason="gpg/zstd not installed")


def make_key(home: Path) -> None:
    """A throwaway key with an encryption subkey (a cert-only primary cannot encrypt)."""
    base = ["gpg", "--batch", "--homedir", str(home), "--pinentry-mode", "loopback", "--passphrase", ""]
    subprocess.run(
        [*base, "--quick-generate-key", "test@backup", "ed25519", "cert", "never"], check=True, capture_output=True
    )
    cols = subprocess.run(
        [*base, "--with-colons", "--list-keys", "test@backup"], check=True, capture_output=True, text=True
    ).stdout
    fingerprint = next(line.split(":")[9] for line in cols.splitlines() if line.startswith("fpr"))
    subprocess.run([*base, "--quick-add-key", fingerprint, "cv25519", "encr", "never"], check=True, capture_output=True)


@pytest.fixture()
def gpg_home(tmp_path, monkeypatch):
    home = tmp_path / "gnupg"
    home.mkdir(mode=0o700)
    make_key(home)
    monkeypatch.setenv("GNUPGHOME", str(home))
    return home


def run_dump(tmp_path, gpg_home, **overrides) -> subprocess.CompletedProcess:
    backup_root = overrides.pop("backup_root", tmp_path / "backups")
    backup_root.mkdir(exist_ok=True)
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(tmp_path),
        "GNUPGHOME": str(gpg_home),
        "BACKUP_ROOT": str(backup_root),
        "MOUNT_TARGET": str(tmp_path),
        "MOUNT_CHECK_CMD": "true",
        "GPG_RECIPIENT": "test@backup",
        "MIN_FREE_KB": "0",
        "RETRY_DELAYS": "",
        "NOTIFY_DRY_RUN": "1",
        "ENV_FILE": str(tmp_path / "missing.env"),
    }
    env.update({k: str(v) for k, v in overrides.items()})
    proc = subprocess.run(
        ["bash", str(SCRIPT)],
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    return proc


def objects(backup_root: Path) -> list[Path]:
    return sorted(backup_root.glob("*.dump.zst.gpg"))


def test_success_publishes_one_object_and_a_state_file(tmp_path, gpg_home):
    proc = run_dump(tmp_path, gpg_home, DUMP_CMD="printf 'PGDMP fake dump payload'")
    root = tmp_path / "backups"

    assert proc.returncode == 0, proc.stderr
    assert len(objects(root)) == 1
    assert (root / "state.json").exists()


def test_partial_dump_publishes_nothing(tmp_path, gpg_home):
    proc = run_dump(tmp_path, gpg_home, DUMP_CMD="sh -c 'echo partial; exit 1'")
    root = tmp_path / "backups"

    assert proc.returncode == 11, proc.stderr
    assert objects(root) == [], "a failed dump must leave no object behind"
    assert (root / "state.json").exists()


def test_missing_mount_refuses_before_writing(tmp_path, gpg_home):
    unmounted = tmp_path / "not-a-mount"
    # The directory exists, so only the mount assertion can fail here: without it
    # the run would happily write to a plain directory on the internal disk.
    backup_root = unmounted / "backups"
    backup_root.mkdir(parents=True)
    proc = run_dump(
        tmp_path,
        gpg_home,
        backup_root=backup_root,
        MOUNT_CHECK_CMD="false",
        DUMP_CMD="printf 'PGDMP should never run'",
    )
    assert proc.returncode == 13, proc.stderr
    assert "not a mount point" in proc.stderr
    assert objects(backup_root) == []


def test_payload_without_pgdmp_header_is_rejected(tmp_path, gpg_home):
    proc = run_dump(tmp_path, gpg_home, DUMP_CMD="printf 'not a postgres archive'")
    assert proc.returncode == 10, proc.stderr
    assert "PGDMP" in proc.stderr
    assert objects(tmp_path / "backups") == []


def test_empty_dump_is_rejected(tmp_path, gpg_home):
    """gpg always emits ~170 bytes of framing, so an empty dump must be caught by content."""
    proc = run_dump(tmp_path, gpg_home, DUMP_CMD="true")
    assert proc.returncode == 10, proc.stderr
    assert objects(tmp_path / "backups") == []


def test_stray_encrypt_to_does_not_widen_recipients(tmp_path, gpg_home):
    """`encrypt-to` in gpg.conf silently adds a recipient to every message."""
    base = ["gpg", "--batch", "--homedir", str(gpg_home), "--pinentry-mode", "loopback", "--passphrase", ""]
    subprocess.run(
        [*base, "--quick-generate-key", "other@backup", "ed25519", "cert", "never"], check=True, capture_output=True
    )
    cols = subprocess.run(
        [*base, "--with-colons", "--list-keys", "other@backup"], check=True, capture_output=True, text=True
    ).stdout
    fingerprint = next(line.split(":")[9] for line in cols.splitlines() if line.startswith("fpr"))
    subprocess.run([*base, "--quick-add-key", fingerprint, "cv25519", "encr", "never"], check=True, capture_output=True)
    (gpg_home / "gpg.conf").write_text(f"encrypt-to {fingerprint}\n")

    proc = run_dump(tmp_path, gpg_home, DUMP_CMD="printf 'PGDMP two recipients'")

    assert proc.returncode == 10, proc.stderr
    assert "addressed to 2 key" in proc.stderr
    assert objects(tmp_path / "backups") == []


def test_size_outside_band_is_rejected(tmp_path, gpg_home):
    root = tmp_path / "backups"
    root.mkdir()
    (root / "history.tsv").write_text("2026-12-05T00:00:00Z\t1000000\n")

    proc = run_dump(tmp_path, gpg_home, DUMP_CMD="printf 'PGDMP tiny'")

    assert proc.returncode == 10, proc.stderr
    assert objects(root) == []
    assert "outside band" in proc.stderr


def test_retried_failed_attempts_leave_no_partial_temp_files(tmp_path, gpg_home):
    root = tmp_path / "backups"
    root.mkdir()

    proc = run_dump(
        tmp_path,
        gpg_home,
        RETRY_DELAYS="0 0",
        DUMP_CMD="sh -c 'echo partial; exit 1'",
    )

    assert proc.returncode == 11, proc.stderr
    assert list(root.glob(".partial.*")) == [], "retry loop leaked .partial.* temp file(s)"
