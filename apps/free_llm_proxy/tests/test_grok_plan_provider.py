"""Contract: the plan-funded Grok CLI tier is removed from free-llm.

The grok CLI gateway cannot call tools, so tool-driven clients (Pi, Hermes)
could never use ``auto-grok``/``auto-go-grok`` — every request was rejected
at the gateway and surfaced as a proxy 502. The provider, both aliases, and
the ``auto-go`` fallthrough are gone. OpenCode Go's own tool-capable grok
models ride the ``opencode-go`` provider and are unaffected.
"""

from __future__ import annotations

from apps.free_llm_proxy.config import load_providers_config
from apps.free_llm_proxy.router import Router


def test_grok_plan_provider_removed() -> None:
    cfg = load_providers_config()
    assert "grok-plan" not in cfg["providers"]
    for p_cfg in cfg["providers"].values():
        aliases = p_cfg.get("auto_aliases", [])
        assert "auto-grok" not in aliases
        assert "auto-go-grok" not in aliases


def test_grok_aliases_not_advertised_but_fail_closed() -> None:
    cfg = load_providers_config()
    # Not in virtual_aliases, so /v1/models never lists them again.
    assert "auto-grok" not in cfg["virtual_aliases"]
    assert "auto-go-grok" not in cfg["virtual_aliases"]
    # Empty-list tombstones: a direct call to a removed name must fail
    # closed (empty chain), never silently serve a free model instead.
    assert cfg["alias_providers"] == {
        "auto-grok": [],
        "auto-go-grok": [],
        "grok-plan": [],
    }
    assert Router().get_candidate_chain("auto-grok") == []
    assert Router().get_candidate_chain("auto-go-grok") == []
    assert Router().get_candidate_chain("grok-plan") == []
    assert Router().get_candidate_chain("grok-plan/grok-4") == []


def test_auto_go_and_free_auto_never_reach_grok_plan(monkeypatch) -> None:
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "go_test_key")
    router = Router()
    for alias in ("auto-go", "free-auto"):
        chain = [p[0] for p in router.get_candidate_chain(alias)]
        assert "grok-plan" not in chain, (alias, chain)
    # The paid fallthrough itself still works and ends at OpenCode Go.
    assert router.get_candidate_chain("auto-go")[-1][0] == "opencode-go"


def test_empty_alias_restriction_still_serves_nothing() -> None:
    """Generic mechanism intact: an explicit empty list restricts to nothing."""
    router = Router()
    router.alias_providers["auto-go"] = []
    assert router.get_candidate_chain("auto-go") == []
