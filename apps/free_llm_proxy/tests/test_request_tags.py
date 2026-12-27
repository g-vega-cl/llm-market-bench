"""TDD suite: provider-required attribution tags on outbound request bodies."""

from apps.free_llm_proxy.tests.limit_helpers import (
    capture,
    install_catalog,
    install_chain,
    post,
    provider_cfg,
)


def test_nous_request_adds_required_user_tag(client, monkeypatch):
    """Nous rejects API-key requests that lack a user= attribution tag."""
    install_chain(monkeypatch, [("nous", provider_cfg("nous"))])
    install_catalog(monkeypatch, {"nous": ["upstage/solar-mini-4-5:free"]})
    dispatched = capture(monkeypatch)

    resp = post(client, "nous/upstage/solar-mini-4-5:free")

    assert resp.status_code == 200
    assert dispatched[0][1]["tags"] == ["user=free-llm-proxy"]


def test_nous_request_preserves_caller_user_tag(client, monkeypatch):
    """A caller-supplied user= tag is kept and never duplicated."""
    install_chain(monkeypatch, [("nous", provider_cfg("nous"))])
    install_catalog(monkeypatch, {"nous": ["upstage/solar-mini-4-5:free"]})
    dispatched = capture(monkeypatch)

    resp = post(
        client,
        "nous/upstage/solar-mini-4-5:free",
        tags=["product=pi", "user=cv"],
    )

    assert resp.status_code == 200
    assert dispatched[0][1]["tags"] == ["product=pi", "user=cv"]


def test_nous_request_merges_required_tag_with_non_user_tags(client, monkeypatch):
    install_chain(monkeypatch, [("nous", provider_cfg("nous"))])
    install_catalog(monkeypatch, {"nous": ["upstage/solar-mini-4-5:free"]})
    dispatched = capture(monkeypatch)

    resp = post(client, "nous/upstage/solar-mini-4-5:free", tags=["product=pi"])

    assert resp.status_code == 200
    assert dispatched[0][1]["tags"] == ["product=pi", "user=free-llm-proxy"]


def test_non_nous_provider_payload_has_no_injected_tags(client, monkeypatch):
    install_chain(monkeypatch, [("gemini", provider_cfg("gemini"))])
    install_catalog(monkeypatch, {"gemini": ["gemini-3.8-flash"]})
    dispatched = capture(monkeypatch)

    resp = post(client, "gemini/gemini-3.8-flash")

    assert resp.status_code == 200
    assert "tags" not in dispatched[0][1]
