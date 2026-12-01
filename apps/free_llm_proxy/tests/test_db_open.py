"""Startup diagnostics for the audit database."""

from __future__ import annotations

import os

import pytest

from apps.free_llm_proxy.db import AuditDB


@pytest.mark.skipif(os.geteuid() == 0, reason="root bypasses directory permissions")
def test_unwritable_directory_names_the_fix_instead_of_a_bare_traceback(tmp_path):
    blocked = tmp_path / "blocked"
    blocked.mkdir()
    blocked.chmod(0o500)
    try:
        with pytest.raises(RuntimeError, match="must be writable by uid"):
            AuditDB(db_path=str(blocked / "audit.db"))
    finally:
        blocked.chmod(0o700)
