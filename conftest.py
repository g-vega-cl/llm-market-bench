"""Repo-wide pytest defaults.

The autouse fixture below keeps any test that logs an LLM call, without passing an
explicit database path, away from the live audit database: ``XDG_DATA_HOME`` decides
where host-side writers put the proxy's SQLite file, and a development run must not
append rows to production telemetry.
"""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def isolate_xdg_data_home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
