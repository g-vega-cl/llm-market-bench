"""FreeAI is a first-class free provider and belongs in the auto-go cascade."""

from __future__ import annotations

from apps.free_llm_proxy.config import load_providers_config
from apps.free_llm_proxy.router import Router


def test_freeai_provider_config() -> None:
    cfg = load_providers_config()
    p = cfg["providers"]["freeai"]
    assert p["base_url"] == "https://www.freeai.com/api/v1"
    assert p["env_key"] == "FREEAI_API_KEY"
    assert p["tier"] == 1
    assert p["requires_auth"] is True
    assert p["allowed_model_patterns"] == ["*"]
    assert "auto/coding:free" in p["preferred_patterns"]


def test_freeai_inactive_without_key(monkeypatch) -> None:
    cfg = load_providers_config()
    assert "freeai" in cfg["providers"]

    monkeypatch.delenv("FREEAI_API_KEY", raising=False)
    router = Router()

    assert "freeai" not in router.get_active_providers()
    assert "freeai" not in [p[0] for p in router.get_candidate_chain("auto-go")]


def test_freeai_in_auto_go_and_free_aliases(monkeypatch) -> None:
    monkeypatch.setenv("FREEAI_API_KEY", "fai_test_key")
    router = Router()

    for alias in ("auto-go", "free-auto", "free-fast"):
        chain = [p[0] for p in router.get_candidate_chain(alias)]
        assert "freeai" in chain, alias

    # With the paid Go key configured, freeai still rides ahead of the last resort.
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "go_test_key")
    chain = [p[0] for p in router.get_candidate_chain("auto-go")]
    assert chain.index("freeai") < chain.index("opencode-go")
    assert chain[-1] == "opencode-go"


def test_freeai_resolves_concrete_auto_route(monkeypatch) -> None:
    monkeypatch.setenv("FREEAI_API_KEY", "fai_test_key")
    router = Router()
    assert "freeai" in router.get_active_providers()

    cfg = load_providers_config()
    assert "freeai" in cfg["providers"]

    catalog = [
        "auto/chat:free",
        "auto/coding:free",
        "auto/reasoning:free",
        "cheaperinference/nemotron-3.5-lightning-free",
    ]

    assert (
        router.resolve_model_for_provider("freeai", "freeai/auto/coding:free", catalog)
        == "auto/coding:free"
    )
    assert (
        router.resolve_model_for_provider(
            "freeai",
            "freeai/cheaperinference/nemotron-3.5-lightning-free",
            catalog,
        )
        == "cheaperinference/nemotron-3.5-lightning-free"
    )
