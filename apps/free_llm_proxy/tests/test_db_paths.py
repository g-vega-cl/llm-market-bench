"""The audit database must resolve to host state, never inside the checkout."""

from __future__ import annotations

from pathlib import Path

import pytest

from apps.free_llm_proxy import paths

REPO_ROOT = Path(__file__).resolve().parents[3]


def test_env_override_wins(tmp_path, monkeypatch):
    target = tmp_path / "custom.db"
    monkeypatch.setenv("SQLITE_DB_PATH", str(target))

    assert paths.resolve_db_path() == str(target)


def test_relative_override_is_refused(monkeypatch):
    """A relative path resolves differently in the container, systemd and a shell."""
    monkeypatch.setenv("SQLITE_DB_PATH", "data/free_llm_proxy.db")

    with pytest.raises(RuntimeError, match="must be an absolute path"):
        paths.resolve_db_path()


def test_memory_database_is_still_allowed(monkeypatch):
    monkeypatch.setenv("SQLITE_DB_PATH", ":memory:")

    assert paths.resolve_db_path() == ":memory:"


def test_empty_env_override_falls_through(tmp_path, monkeypatch):
    monkeypatch.setenv("SQLITE_DB_PATH", "   ")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))

    assert paths.resolve_db_path() == str(paths.default_db_path())


def test_default_uses_xdg_data_home(tmp_path, monkeypatch):
    monkeypatch.delenv("SQLITE_DB_PATH", raising=False)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))

    assert paths.resolve_db_path() == str(
        tmp_path / "llm-market-bench" / "free-llm-proxy" / "free_llm_proxy.db"
    )


def test_default_without_xdg_uses_local_share(tmp_path, monkeypatch):
    monkeypatch.delenv("SQLITE_DB_PATH", raising=False)
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))

    assert paths.default_db_path() == (
        tmp_path
        / ".local"
        / "share"
        / "llm-market-bench"
        / "free-llm-proxy"
        / "free_llm_proxy.db"
    )


def test_default_never_lands_in_the_checkout(tmp_path, monkeypatch):
    """A gitignored database inside the tree is one `git clean -xdf` from deletion."""
    monkeypatch.delenv("SQLITE_DB_PATH", raising=False)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))

    resolved = Path(paths.resolve_db_path()).resolve()

    assert REPO_ROOT not in resolved.parents
