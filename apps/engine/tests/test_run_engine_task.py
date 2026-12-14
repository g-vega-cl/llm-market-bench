"""Tests for the systemd launcher (scripts/run_engine_task.py).

The launcher is what lets a user unit run engine scripts without exporting secrets
into the unit file, so the two things that matter are: it finds the engine `.env`
(writing at the local PostgREST when asked), and it hands the target its arguments.
"""

import importlib.util
import os
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]


def _load(name: str):
    path = REPO_ROOT / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


launcher = _load("run_engine_task")


@pytest.fixture(autouse=True)
def _restore_env():
    snapshot = dict(os.environ)
    yield
    os.environ.clear()
    os.environ.update(snapshot)


def test_env_path_prefers_the_local_engine_env(monkeypatch, tmp_path):
    monkeypatch.setattr(launcher, "ENGINE_DIR", tmp_path)
    (tmp_path / ".env").write_text("SOME_KEY=1\n")

    assert launcher.env_path() == tmp_path / ".env"


def test_env_path_borrows_the_main_checkout_from_a_worktree(monkeypatch, tmp_path):
    engine = tmp_path / "wt" / "apps" / "engine"
    engine.mkdir(parents=True)
    main = tmp_path / "main"
    (main / "apps" / "engine").mkdir(parents=True)
    (main / "apps" / "engine" / ".env").write_text("SOME_KEY=1\n")
    monkeypatch.setattr(launcher, "ENGINE_DIR", engine)
    monkeypatch.setattr(launcher, "main_worktree", lambda: main)

    assert launcher.env_path() == main / "apps" / "engine" / ".env"


def test_local_db_flag_forces_the_archive_url_and_passes_arguments(monkeypatch, tmp_path):
    engine = tmp_path / "engine"
    engine.mkdir()
    (engine / ".env").write_text("ARCHIVE_DB_URL=https://remote.example\n")
    monkeypatch.setattr(launcher, "ENGINE_DIR", engine)
    monkeypatch.setenv("PREDICTOR_LANE_DB_URL", "https://sneaky.example")
    target = tmp_path / "task.py"
    target.write_text("")
    captured = {}
    monkeypatch.setattr(
        launcher.os,
        "execv",
        lambda path, argv: captured.update(path=path, argv=argv),
    )

    assert launcher.main(["--local-db", str(target), "--flag", "value"]) == 0
    # The flag means 127.0.0.1, never "whatever the environment says".
    assert os.environ["ARCHIVE_DB_URL"] == launcher.DEFAULT_DB_URL
    assert captured["argv"][1:] == [str(target), "--flag", "value"]


def test_without_the_flag_the_env_url_survives(monkeypatch, tmp_path):
    engine = tmp_path / "engine"
    engine.mkdir()
    (engine / ".env").write_text("ARCHIVE_DB_URL=https://remote.example\n")
    monkeypatch.setattr(launcher, "ENGINE_DIR", engine)
    monkeypatch.delenv("ARCHIVE_DB_URL", raising=False)
    target = tmp_path / "task.py"
    target.write_text("")
    monkeypatch.setattr(launcher.os, "execv", lambda path, argv: None)

    assert launcher.main([str(target)]) == 0
    assert os.environ["ARCHIVE_DB_URL"] == "https://remote.example"


def test_missing_env_is_a_hard_error(monkeypatch, tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setattr(launcher, "ENGINE_DIR", empty)
    monkeypatch.setattr(launcher, "main_worktree", lambda: None)

    assert launcher.main([str(tmp_path / "task.py")]) == 2


def test_missing_target_is_a_hard_error(monkeypatch, tmp_path):
    engine = tmp_path / "engine"
    engine.mkdir()
    (engine / ".env").write_text("SOME_KEY=1\n")
    monkeypatch.setattr(launcher, "ENGINE_DIR", engine)

    assert launcher.main([str(tmp_path / "absent.py")]) == 2
