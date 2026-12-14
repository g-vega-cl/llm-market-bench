"""HTTP contract of the gateway."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from apps.grok_cli_gateway.app import ChatRequest, create_app
from apps.grok_cli_gateway.settings import Settings

from .conftest import AUTH


def test_health_is_open(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer wrong"}])
def test_auth_is_required(client: TestClient, headers: dict) -> None:
    assert client.get("/v1/models", headers=headers).status_code == 401
    assert (
        client.post(
            "/v1/chat/completions",
            headers=headers,
            json={"model": "grok-4.7", "messages": [{"role": "user", "content": "hi"}]},
        ).status_code
        == 401
    )


def test_models_are_listed_openai_style(client: TestClient) -> None:
    response = client.get("/v1/models", headers=AUTH)
    assert response.status_code == 200
    body = response.json()
    assert body["object"] == "list"
    ids = [item["id"] for item in body["data"]]
    assert ids == ["grok-4.7", "grok-4.6", "composer-2.5"]
    assert all(item["object"] == "model" for item in body["data"])


def test_completion_returns_text_and_usage(client: TestClient) -> None:
    response = client.post(
        "/v1/chat/completions",
        headers=AUTH,
        json={
            "model": "grok-4.7",
            "messages": [{"role": "user", "content": "Say pong"}],
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["object"] == "chat.completion"
    assert body["choices"][0]["message"]["content"] == "pong"
    assert body["choices"][0]["message"]["reasoning"] == "one moment"
    assert body["choices"][0]["finish_reason"] == "stop"
    assert body["usage"] == {
        "prompt_tokens": 120,
        "completion_tokens": 3,
        "total_tokens": 123,
        "completion_tokens_details": {"reasoning_tokens": 1},
    }


def test_empty_model_defaults_and_unknown_model_is_rejected(client: TestClient) -> None:
    ok = client.post(
        "/v1/chat/completions",
        headers=AUTH,
        json={"model": "", "messages": [{"role": "user", "content": "hi"}]},
    )
    assert ok.status_code == 200
    bad = client.post(
        "/v1/chat/completions",
        headers=AUTH,
        json={"model": "gpt-5", "messages": [{"role": "user", "content": "hi"}]},
    )
    assert bad.status_code == 400
    assert "not served" in bad.json()["detail"]


def test_tools_are_rejected_explicitly(client: TestClient) -> None:
    response = client.post(
        "/v1/chat/completions",
        headers=AUTH,
        json={
            "model": "grok-4.7",
            "messages": [{"role": "user", "content": "hi"}],
            "tools": [{"type": "function", "function": {"name": "f"}}],
        },
    )
    assert response.status_code == 400
    assert "tool calling" in response.json()["detail"]


def test_effort_is_normalized_and_forwarded(client: TestClient, tmp_path, monkeypatch) -> None:
    argv_file = tmp_path / "argv.json"
    monkeypatch.setenv("FAKE_GROK_ARGV_FILE", str(argv_file))
    response = client.post(
        "/v1/chat/completions",
        headers=AUTH,
        json={
            "model": "grok-4.7",
            "messages": [{"role": "user", "content": "hi"}],
            "reasoning_effort": "HIGH",
        },
    )
    assert response.status_code == 200
    argv = json.loads(argv_file.read_text(encoding="utf-8"))["argv"]
    assert argv[argv.index("--reasoning-effort") + 1] == "high"


def test_unknown_effort_is_rejected(client: TestClient) -> None:
    response = client.post(
        "/v1/chat/completions",
        headers=AUTH,
        json={
            "model": "grok-4.7",
            "messages": [{"role": "user", "content": "hi"}],
            "reasoning_effort": "ultra",
        },
    )
    assert response.status_code == 400
    assert "reasoning_effort" in response.json()["detail"]


def test_streaming_emits_chunks_then_done(client: TestClient) -> None:
    with client.stream(
        "POST",
        "/v1/chat/completions",
        headers=AUTH,
        json={
            "model": "grok-4.7",
            "messages": [{"role": "user", "content": "Say pong"}],
            "stream": True,
        },
    ) as response:
        assert response.status_code == 200
        body = "".join(response.iter_text())

    frames = [line[len("data: "):] for line in body.splitlines() if line.startswith("data: ")]
    assert frames[-1] == "[DONE]"
    payloads = [json.loads(frame) for frame in frames[:-1]]
    deltas = [p["choices"][0]["delta"] for p in payloads if p.get("choices")]
    assert deltas[0]["role"] == "assistant"
    assert "".join(d.get("content", "") for d in deltas) == "pong"
    final = payloads[-1]
    assert final["choices"][0]["finish_reason"] == "stop"
    assert final["usage"]["total_tokens"] == 123


def test_streaming_error_becomes_error_frame(client: TestClient, monkeypatch) -> None:
    monkeypatch.setenv("FAKE_GROK_MODE", "crash_ratelimit")
    with client.stream(
        "POST",
        "/v1/chat/completions",
        headers=AUTH,
        json={
            "model": "grok-4.7",
            "messages": [{"role": "user", "content": "hi"}],
            "stream": True,
        },
    ) as response:
        body = "".join(response.iter_text())
    assert '"code":"rate_limited"' in body
    # No [DONE] after a failure frame: a done marker would make the proxy book
    # a quota error as a truncated-but-clean stream.
    assert not body.rstrip().endswith("[DONE]")


def test_streaming_rejects_a_bad_prompt_before_headers(client: TestClient) -> None:
    """An image part must be a 400, never a 200 with an empty body."""
    response = client.post(
        "/v1/chat/completions",
        headers=AUTH,
        json={
            "model": "grok-4.7",
            "stream": True,
            "messages": [
                {
                    "role": "user",
                    "content": [{"type": "image_url", "image_url": {"url": "http://x/y.png"}}],
                }
            ],
        },
    )
    assert response.status_code == 400
    assert "not supported" in response.text


def test_saturation_returns_429_on_the_non_streaming_path(tmp_path, monkeypatch) -> None:
    """A queued non-streaming call must fail fast, not wait a full CLI run."""
    from .conftest import FAKE_GROK

    monkeypatch.setenv("FAKE_GROK_MODE", "slow")
    settings = Settings(
        token="test-token",
        grok_bin=str(FAKE_GROK),
        sandbox_dir=tmp_path / "sandbox",
        timeout_seconds=5.0,
        queue_timeout_seconds=0.2,
    )
    app = create_app(settings)
    client = TestClient(app)
    app.state.gateway.semaphore = _LockedSemaphore()
    response = client.post(
        "/v1/chat/completions",
        headers=AUTH,
        json={"model": "grok-4.7", "messages": [{"role": "user", "content": "hi"}]},
    )
    assert response.status_code == 429


class _LockedSemaphore:
    """A semaphore that never grants a permit, so the queue timeout is exercised."""

    def locked(self) -> bool:
        return True

    async def acquire(self) -> bool:
        import asyncio

        await asyncio.sleep(3600)
        return True

    def release(self) -> None:
        raise AssertionError("release without acquire")


def test_dropped_stream_does_not_leak_the_permit(tmp_path) -> None:
    """If the response is never iterated, the gateway must still accept work."""
    import asyncio

    from .conftest import FAKE_GROK

    settings = Settings(
        token="test-token",
        grok_bin=str(FAKE_GROK),
        sandbox_dir=tmp_path / "sandbox",
    )
    app = create_app(settings)
    gateway = app.state.gateway

    async def go() -> None:
        request = ChatRequest(
            model="grok-4.7",
            messages=[{"role": "user", "content": "hi"}],
            stream=True,
        )
        response = await gateway.chat_completions(request, authorization="Bearer test-token")
        del response  # simulate a client that disappeared before iteration
        assert gateway.semaphore.locked() is False

    asyncio.run(go())


def test_sampling_knobs_are_accepted_and_ignored(client: TestClient, tmp_path, monkeypatch) -> None:
    """Pinned behaviour: compatibility fields are dropped, not applied."""
    argv_file = tmp_path / "argv.json"
    monkeypatch.setenv("FAKE_GROK_ARGV_FILE", str(argv_file))
    response = client.post(
        "/v1/chat/completions",
        headers=AUTH,
        json={
            "model": "grok-4.7",
            "messages": [{"role": "user", "content": "hi"}],
            "temperature": 0,
            "top_p": 0.1,
            "stop": ["END"],
            "max_tokens": 5,
        },
    )
    assert response.status_code == 200
    argv = " ".join(json.loads(argv_file.read_text(encoding="utf-8"))["argv"])
    for knob in ("--max-tokens", "--temperature", "--stop"):
        assert knob not in argv


def test_gateway_token_is_not_visible_to_the_cli(client: TestClient, tmp_path, monkeypatch) -> None:
    env_file = tmp_path / "child-env.json"
    monkeypatch.setenv("FAKE_GROK_ENV_FILE", str(env_file))
    monkeypatch.setenv("GROK_GATEWAY_TOKEN", "must-not-leak")
    client.post(
        "/v1/chat/completions",
        headers=AUTH,
        json={"model": "grok-4.7", "messages": [{"role": "user", "content": "hi"}]},
    )
    child_env = json.loads(env_file.read_text(encoding="utf-8"))
    assert "GROK_GATEWAY_TOKEN" not in child_env


def test_rate_limit_maps_to_429_without_retry(client: TestClient, monkeypatch) -> None:
    monkeypatch.setenv("FAKE_GROK_MODE", "crash_ratelimit")
    response = client.post(
        "/v1/chat/completions",
        headers=AUTH,
        json={"model": "grok-4.7", "messages": [{"role": "user", "content": "hi"}]},
    )
    assert response.status_code == 429
    assert response.json()["error"]["code"] == "rate_limited"


def test_cli_error_flag_maps_to_502(client: TestClient, monkeypatch) -> None:
    monkeypatch.setenv("FAKE_GROK_MODE", "is_error")
    response = client.post(
        "/v1/chat/completions",
        headers=AUTH,
        json={"model": "grok-4.7", "messages": [{"role": "user", "content": "hi"}]},
    )
    assert response.status_code == 502


def test_truncated_completion_reports_length(client: TestClient, monkeypatch) -> None:
    monkeypatch.setenv("FAKE_GROK_MODE", "truncated")
    body = client.post(
        "/v1/chat/completions",
        headers=AUTH,
        json={"model": "grok-4.7", "messages": [{"role": "user", "content": "hi"}]},
    ).json()
    assert body["choices"][0]["finish_reason"] == "length"


def test_timeout_maps_to_504(tmp_path, monkeypatch) -> None:
    from .conftest import FAKE_GROK

    monkeypatch.setenv("FAKE_GROK_MODE", "slow")
    settings = Settings(
        token="test-token",
        grok_bin=str(FAKE_GROK),
        sandbox_dir=tmp_path / "sandbox",
        timeout_seconds=0.4,
    )
    client = TestClient(create_app(settings))
    response = client.post(
        "/v1/chat/completions",
        headers=AUTH,
        json={"model": "grok-4.7", "messages": [{"role": "user", "content": "hi"}]},
    )
    assert response.status_code == 504


def test_models_failure_is_not_swallowed(client: TestClient, monkeypatch) -> None:
    monkeypatch.setenv("FAKE_GROK_MODE", "models_fail")
    response = client.get("/v1/models", headers=AUTH)
    assert response.status_code == 502


def test_settings_fail_closed_on_non_ascii_token(monkeypatch) -> None:
    from apps.grok_cli_gateway.settings import SettingsError

    monkeypatch.setenv("GROK_GATEWAY_TOKEN", "tökén")
    with pytest.raises(SettingsError, match="ASCII"):
        Settings.from_env()


def test_settings_fail_closed_without_token(monkeypatch) -> None:
    from apps.grok_cli_gateway.settings import SettingsError

    monkeypatch.delenv("GROK_GATEWAY_TOKEN", raising=False)
    with pytest.raises(SettingsError):
        Settings.from_env()


def test_defaults_fit_inside_the_proxy_attempt_budget(monkeypatch) -> None:
    """The proxy gives a paid attempt 45s; the gateway must give up first.

    Otherwise the proxy drops the request while the CLI keeps running and keeps
    spending plan usage — paid silence.
    """
    monkeypatch.setenv("GROK_GATEWAY_TOKEN", "t")
    monkeypatch.delenv("GROK_GATEWAY_TIMEOUT_SECONDS", raising=False)
    monkeypatch.delenv("GROK_GATEWAY_QUEUE_TIMEOUT_SECONDS", raising=False)
    settings = Settings.from_env()
    assert settings.timeout_seconds < 45
    assert settings.queue_timeout_seconds < settings.timeout_seconds
