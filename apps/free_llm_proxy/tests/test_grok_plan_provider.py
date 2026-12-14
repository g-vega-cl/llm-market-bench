"""Contract for the plan-funded Grok provider (local CLI gateway).

The gateway is not an API key in disguise: it must stay out of free aliases,
never carry a metered endpoint, and never hold a credential in the file.
"""

from __future__ import annotations

from pathlib import Path

from apps.free_llm_proxy.config import load_providers_config
from apps.free_llm_proxy.router import Router

PROVIDERS_FILE = Path(__file__).resolve().parents[1] / "providers.json"


def entry() -> dict:
    return load_providers_config()["providers"]["grok-plan"]


def test_paid_and_only_reachable_through_auto_go() -> None:
    cfg = entry()
    assert cfg["billing"] == "paid"
    # Both aliases are paid, so neither can be reached from a free one.
    # ``auto-go-grok`` stays as a deprecated alias for ``auto-grok``.
    assert set(cfg["auto_aliases"]) == {"auto-go", "auto-go-grok", "auto-grok"}
    assert "free_model_patterns" not in cfg, "plan usage must never enter free aliases"
    assert cfg.get("enabled_in_auto") is not True


def test_last_resort_tier() -> None:
    # A request is a ~6s subprocess with one slot; other paid providers go first.
    assert entry()["tier"] == 4


def test_points_at_local_gateway_not_a_metered_api() -> None:
    cfg = entry()
    assert cfg["base_url"].startswith("http://")
    assert "x.ai" not in cfg["base_url"]
    assert cfg["env_key"] == "GROK_GATEWAY_TOKEN"


def test_no_inline_credential() -> None:
    assert "api_key" not in entry()
    assert "xai-" not in PROVIDERS_FILE.read_text(encoding="utf-8")


def test_prefers_the_frontier_model() -> None:
    assert entry()["preferred_patterns"][0] == "*grok-4.7*"


def test_declares_reasoning_effort_support() -> None:
    # The proxy strips thinking keys unless the provider declares them.
    assert entry()["thinking_params"] == ["reasoning_effort"]


def test_grok_only_alias_resolves_to_grok_plan_alone(monkeypatch) -> None:
    monkeypatch.setenv("GROK_GATEWAY_TOKEN", "test-gateway-token")
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "go_test_key")
    chain = [p[0] for p in Router().get_candidate_chain("auto-go-grok")]
    assert chain == ["grok-plan"], chain


def test_auto_grok_alias_resolves_to_grok_plan_alone(monkeypatch) -> None:
    monkeypatch.setenv("GROK_GATEWAY_TOKEN", "test-gateway-token")
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "go_test_key")
    chain = [p[0] for p in Router().get_candidate_chain("auto-grok")]
    assert chain == ["grok-plan"], chain


def test_auto_grok_alias_fails_closed_without_a_token(monkeypatch) -> None:
    monkeypatch.delenv("GROK_GATEWAY_TOKEN", raising=False)
    assert Router().get_candidate_chain("auto-grok") == []


def test_empty_alias_restriction_serves_nothing(monkeypatch) -> None:
    """An explicit empty list is a restriction, not a missing restriction."""
    monkeypatch.setenv("GROK_GATEWAY_TOKEN", "test-gateway-token")
    router = Router()
    router.alias_providers["auto-go-grok"] = []
    assert router.get_candidate_chain("auto-go-grok") == []


def test_grok_only_alias_fails_closed_without_a_token(monkeypatch) -> None:
    monkeypatch.delenv("GROK_GATEWAY_TOKEN", raising=False)
    assert Router().get_candidate_chain("auto-go-grok") == []


def test_free_auto_never_reaches_grok_plan(monkeypatch) -> None:
    monkeypatch.setenv("GROK_GATEWAY_TOKEN", "test-gateway-token")
    chain = [p[0] for p in Router().get_candidate_chain("free-auto")]
    assert "grok-plan" not in chain
