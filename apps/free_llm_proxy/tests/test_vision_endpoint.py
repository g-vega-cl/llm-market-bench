"""TDD suite: /v1/vision/chat/completions only ever routes to vision-capable providers.

A provider opts in with ``"vision": true`` in providers.json. The endpoint never
sends an image to a text-only provider, rejects text-only requests, and fails
with a clear ``no_vision_providers`` error when nothing capable is available.
"""

import pytest
from fastapi.testclient import TestClient

from apps.free_llm_proxy.server import app
from apps.free_llm_proxy.tests.limit_helpers import (
    HEADERS,
    capture,
    install_catalog,
    install_chain,
    provider_cfg,
)

CATALOG = {"kilo": ["kilo-auto/free"], "gemini": ["gemini-flash-latest"]}
IMAGE_MESSAGES = [
    {
        "role": "user",
        "content": [
            {"type": "text", "text": "what is on the whiteboard?"},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}},
        ],
    }
]


@pytest.fixture
def client():
    return TestClient(app)


def vision_post(client, messages=IMAGE_MESSAGES, model="auto-go"):
    return client.post(
        "/v1/vision/chat/completions",
        headers=HEADERS,
        json={"model": model, "messages": messages},
    )


def _chain(*pairs):
    return [(name, cfg) for name, cfg in pairs]


def test_only_vision_providers_are_dispatched(client, monkeypatch):
    chain = _chain(
        ("kilo", provider_cfg("kilo")),
        ("gemini", {**provider_cfg("gemini"), "vision": True}),
    )
    install_chain(monkeypatch, chain)
    install_catalog(monkeypatch, CATALOG)
    dispatched = capture(monkeypatch)

    resp = vision_post(client)

    assert resp.status_code == 200
    names = [name for name, _ in dispatched]
    assert names and all(n == provider_cfg("gemini")["name"] for n in names)


def test_no_vision_provider_gives_clear_error(client, monkeypatch):
    install_chain(monkeypatch, _chain(("kilo", provider_cfg("kilo"))))
    install_catalog(monkeypatch, CATALOG)
    dispatched = capture(monkeypatch)

    resp = vision_post(client)

    assert resp.status_code == 503
    assert resp.json()["detail"]["error"]["type"] == "no_vision_providers"
    assert dispatched == []


def test_text_only_request_is_rejected(client, monkeypatch):
    install_chain(
        monkeypatch,
        _chain(("gemini", {**provider_cfg("gemini"), "vision": True})),
    )
    resp = vision_post(client, messages=[{"role": "user", "content": "hi"}])

    assert resp.status_code == 400
    assert resp.json()["detail"]["error"]["type"] == "invalid_request_error"


def test_vision_endpoint_requires_master_key(client):
    resp = client.post(
        "/v1/vision/chat/completions",
        json={"model": "auto-go", "messages": IMAGE_MESSAGES},
    )
    assert resp.status_code in (401, 403)


def test_regular_chat_endpoint_still_routes_text_only_providers(client, monkeypatch):
    install_chain(monkeypatch, _chain(("kilo", provider_cfg("kilo"))))
    install_catalog(monkeypatch, CATALOG)
    dispatched = capture(monkeypatch)

    resp = client.post(
        "/v1/chat/completions",
        headers=HEADERS,
        json={"model": "auto-go", "messages": [{"role": "user", "content": "hi"}]},
    )

    assert resp.status_code == 200 and dispatched
