"""Runner rules that do not need the HTTP layer."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from apps.grok_cli_gateway import runner
from apps.grok_cli_gateway.prompt import flatten
from apps.grok_cli_gateway.settings import Settings, child_env


def collect(settings: Settings, messages: list[dict], effort: str | None = None) -> list:
    prompt = flatten(messages, max_chars=settings.max_prompt_chars)

    async def go() -> list:
        items = []
        async for item in runner.run(settings, "grok-4.7", prompt, effort):
            items.append(item)
        return items

    return asyncio.run(go())


def test_argv_is_sandboxed_and_never_auto_approves(settings: Settings, tmp_path: Path) -> None:
    argv = runner.build_argv(settings, "grok-4.7", tmp_path / "p.txt", tmp_path)
    assert argv[argv.index("--permission-mode") + 1] == "plan"
    assert "--always-approve" not in argv
    assert "--disable-web-search" in argv
    assert argv[argv.index("--cwd") + 1] == str(tmp_path)
    assert argv[argv.index("--output-format") + 1] == "streaming-json"
    assert argv[argv.index("--prompt-file") + 1] == str(tmp_path / "p.txt")
    disallowed = argv[argv.index("--disallowed-tools") + 1]
    for tool in ("run_terminal_command", "write", "search_replace"):
        assert tool in disallowed


def test_effort_flag_is_only_added_when_asked(settings: Settings, tmp_path: Path) -> None:
    without = runner.build_argv(settings, "grok-4.7", tmp_path / "p.txt", tmp_path)
    assert "--reasoning-effort" not in without
    with_effort = runner.build_argv(
        settings, "grok-4.7", tmp_path / "p.txt", tmp_path, "high"
    )
    assert with_effort[with_effort.index("--reasoning-effort") + 1] == "high"


def test_effort_reaches_the_cli_argv(settings: Settings, tmp_path: Path, monkeypatch) -> None:
    argv_file = tmp_path / "argv.json"
    monkeypatch.setenv("FAKE_GROK_ARGV_FILE", str(argv_file))

    collect(settings, [{"role": "user", "content": "hi"}], "xhigh")
    argv = json.loads(argv_file.read_text(encoding="utf-8"))["argv"]
    assert argv[argv.index("--reasoning-effort") + 1] == "xhigh"


def test_metered_credentials_are_stripped_from_child_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XAI_API_KEY", "xai-secret")
    monkeypatch.setenv("CURSOR_API_KEY", "cursor-secret")
    monkeypatch.setenv("HOME", "/home/tester")
    env = child_env()
    assert "XAI_API_KEY" not in env
    assert "CURSOR_API_KEY" not in env
    assert env["HOME"] == "/home/tester"


def test_rate_limit_stderr_maps_to_429(settings: Settings, monkeypatch) -> None:
    monkeypatch.setenv("FAKE_GROK_MODE", "crash_ratelimit")
    with pytest.raises(runner.GatewayError) as excinfo:
        collect(settings, [{"role": "user", "content": "hi"}])
    assert excinfo.value.status == 429
    assert excinfo.value.code == "rate_limited"


def test_success_reports_real_usage(settings: Settings) -> None:
    items = collect(settings, [{"role": "user", "content": "hi"}])
    text = "".join(i.text for i in items if isinstance(i, runner.Delta) and i.kind == "text")
    result = next(i for i in items if isinstance(i, runner.RunResult))
    assert text == "pong"
    assert result.usage.prompt_tokens == 120
    assert result.usage.completion_tokens == 3
    assert result.usage.total_tokens == 123
    assert result.usage.reasoning_tokens == 1
    assert result.session_id == "session-1"


def test_run_dir_is_removed_afterwards(settings: Settings) -> None:
    collect(settings, [{"role": "user", "content": "hi"}])
    assert list(settings.sandbox_dir.glob("run-*")) == []


def test_prompt_is_written_outside_argv(settings: Settings, tmp_path: Path, monkeypatch) -> None:
    argv_file = tmp_path / "argv.json"
    monkeypatch.setenv("FAKE_GROK_ARGV_FILE", str(argv_file))
    collect(settings, [{"role": "user", "content": "super-secret-prompt"}])
    recorded = json.loads(argv_file.read_text(encoding="utf-8"))
    assert "super-secret-prompt" not in json.dumps(recorded["argv"])
    assert recorded["prompt_mode"] == "0o600"


def test_available_models_filters_to_allowlist(settings: Settings) -> None:
    models = asyncio.run(runner.available_models(settings))
    assert models == ["grok-4.7", "grok-4.6", "composer-2.5"]


def test_available_models_fails_loudly(settings: Settings, monkeypatch) -> None:
    monkeypatch.setenv("FAKE_GROK_MODE", "models_fail")
    with pytest.raises(runner.GatewayError) as excinfo:
        asyncio.run(runner.available_models(settings))
    assert excinfo.value.status == 502
