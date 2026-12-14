"""Hermetic fixtures: every test runs the fake CLI, never the real one."""

from __future__ import annotations

import os
import stat
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

_REPO_ROOT = Path(__file__).resolve().parents[4]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from apps.grok_cli_gateway.app import create_app  # noqa: E402
from apps.grok_cli_gateway.settings import Settings  # noqa: E402

FAKE_GROK = Path(__file__).resolve().parent / "fake_grok.py"
AUTH = {"Authorization": "Bearer test-token"}


@pytest.fixture(autouse=True)
def make_fake_executable() -> None:
    mode = FAKE_GROK.stat().st_mode
    FAKE_GROK.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


@pytest.fixture(autouse=True)
def clean_fake_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "FAKE_GROK_MODE",
        "FAKE_GROK_ARGV_FILE",
        "FAKE_GROK_ENV_FILE",
        "GROK_BIN",
        "GROK_GATEWAY_TOKEN",
    ):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        token="test-token",
        grok_bin=str(FAKE_GROK),
        sandbox_dir=tmp_path / "sandbox",
        timeout_seconds=10.0,
        queue_timeout_seconds=1.0,
    )


@pytest.fixture
def client(settings: Settings) -> TestClient:
    return TestClient(create_app(settings))


def pytest_configure(config: pytest.Config) -> None:
    os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
