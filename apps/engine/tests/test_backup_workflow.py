"""The nightly backup workflow may not exist unless it actually moves bytes.

A workflow that reports success while writing a placeholder is worse than no
workflow: it occupies the slot where a real backup would live and turns the
absence of a backup into a green check.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
WORKFLOWS = ROOT / ".github" / "workflows"


def workflow_texts() -> dict[str, str]:
    return {path.name: path.read_text() for path in sorted(WORKFLOWS.glob("*.yml"))}


def test_the_fake_database_backup_workflow_is_gone():
    assert not (WORKFLOWS / "db-backup.yml").exists(), (
        "db-backup.yml must be deleted: on a self-hosted database it writes a "
        "placeholder file and exits 0, and the real backup lives in systemd"
    )


def test_no_workflow_writes_a_placeholder_artifact():
    offenders = [
        name for name, text in workflow_texts().items() if "placeholder artifact" in text.lower()
    ]
    assert offenders == [], f"workflows still fabricate a placeholder artifact: {offenders}"


def test_any_backup_artifact_is_verified_as_a_dump():
    """Guard against reintroduction: uploading *backup* requires proving PGDMP."""
    offenders = []
    for name, text in workflow_texts().items():
        if "upload-artifact" not in text:
            continue
        lowered = text.lower()
        if "backup" not in lowered:
            continue
        if "pgdmp" not in lowered and "pg_restore --list" not in lowered:
            offenders.append(name)
    assert offenders == [], (
        "these workflows upload something called a backup without proving it is a "
        f"PostgreSQL dump: {offenders}"
    )
