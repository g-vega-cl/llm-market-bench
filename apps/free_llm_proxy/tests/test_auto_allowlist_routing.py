import json
from pathlib import Path

from apps.free_llm_proxy.request_helpers import (
    apply_thinking_params,
    resolve_candidate_model,
)
from apps.free_llm_proxy.router import Router

ROOT = Path(__file__).resolve().parents[1]
DATA = json.loads((ROOT / "auto_models.json").read_text())
PROVIDERS = json.loads((ROOT / "providers.json").read_text())["providers"]


def test_auto_chain_is_free_first_and_paid_last(monkeypatch):
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "test_go_key")
    router = Router()
    chain = router.get_candidate_chain("auto")
    assert chain
    assert all(p_id != "strata" for p_id, _ in chain)
    paid_indexes = [
        i for i, (_, p_cfg) in enumerate(chain) if p_cfg.get("billing") == "paid"
    ]
    assert paid_indexes
    assert paid_indexes == list(range(paid_indexes[0], len(chain)))
    assert chain[-1][0] == "opencode-go"


def test_auto_without_paid_key_still_uses_free_entries_only(monkeypatch):
    monkeypatch.delenv("OPENCODE_GO_API_KEY", raising=False)
    router = Router()
    chain = router.get_candidate_chain("auto")
    assert chain
    assert all(p_cfg.get("billing") != "paid" for _, p_cfg in chain)


def test_auto_chain_excludes_freeai_review_entries():
    router = Router()
    chain = router.get_candidate_chain("auto")
    assert "freeai" not in {p_id for p_id, _ in chain}


def test_auto_fails_closed_when_allowlist_empty():
    router = Router()
    router._auto_entries = []
    assert router.get_candidate_chain("auto") == []


def test_auto_drops_entries_that_cannot_fit_prompt_plus_budget():
    router = Router()
    assert router.get_candidate_chain("auto", prompt_tokens=1_048_576) == []


def test_auto_uses_later_allowlisted_model_per_provider_when_first_does_not_fit():
    router = Router()
    prompt = 300_000
    chain = router.get_candidate_chain("auto", prompt_tokens=prompt)
    providers = {p_id for p_id, _ in chain}
    assert "kilo" in providers
    assert "nvidia" in providers
    first_kilo = next(e for e in router._auto_entries if e["provider"] == "kilo")
    first_nvidia = next(e for e in router._auto_entries if e["provider"] == "nvidia")
    assert (
        router.resolve_model_for_provider("kilo", "auto", None, prompt_tokens=prompt)
        != first_kilo["model"]
    )
    assert (
        router.resolve_model_for_provider("nvidia", "auto", None, prompt_tokens=prompt)
        != first_nvidia["model"]
    )


def test_auto_drops_provider_when_no_later_entry_fits():
    router = Router()
    prompt = 950_000
    chain = router.get_candidate_chain("auto", prompt_tokens=prompt)
    providers = {p_id for p_id, _ in chain}
    assert "kilo" not in providers
    assert (
        router.resolve_model_for_provider("kilo", "auto", None, prompt_tokens=prompt)
        == ""
    )
    assert (
        router.resolve_model_for_provider("nvidia", "auto", None, prompt_tokens=prompt)
        != ""
    )


def test_auto_returns_empty_when_no_allowlisted_entry_available():
    router = Router()
    assert (
        router.resolve_model_for_provider(
            "kilo", "auto", ["kilo/not-allowlisted"], prompt_tokens=1000
        )
        == ""
    )


def test_auto_uses_allowlisted_model_that_is_in_live_catalog():
    router = Router()
    resolved = router.resolve_model_for_provider(
        "kilo",
        "auto",
        ["kilo/upstage/solar-mini-4-5-free"],
        prompt_tokens=1000,
    )
    expected = next(
        entry
        for entry in router._auto_entries
        if entry["provider"] == "kilo"
        and entry["model"] == "upstage/solar-mini-4-5-free"
    )
    assert resolved == expected["model"]


def test_auto_picks_allowlisted_gemini_entry_when_first_gemini_is_not_available():
    router = Router()
    resolved = router.resolve_model_for_provider(
        "gemini", "auto", ["gemini/gemini-3.8-flash"], prompt_tokens=1000
    )
    assert resolved == "gemini-3.8-flash"


def test_auto_picks_modern_gemini_in_mixed_catalog():
    router = Router()
    resolved = router.resolve_model_for_provider(
        "gemini",
        "auto",
        [
            "gemini/gemini-2.5-computer-use-preview-10-2025",
            "gemini/gemini-3.8-flash",
        ],
        prompt_tokens=1000,
    )
    assert resolved == "gemini-3.8-flash"


def test_auto_does_not_fallback_to_non_allowlisted_gemini_for_large_prompt():
    router = Router()
    resolved = router.resolve_model_for_provider(
        "gemini",
        "auto",
        ["gemini/gemini-4-argon"],
        prompt_tokens=990_000,
    )
    assert resolved == "gemini-4-argon"
    assert resolved != "gemini-flash-latest"


def test_resolve_candidate_model_uses_prompt_tokens_for_auto():
    captured = {}

    class FakeRouter:
        def resolve_model_for_provider(
            self,
            provider_id,
            requested_model,
            available_models=None,
            prompt_tokens=None,
        ):
            captured["prompt_tokens"] = prompt_tokens
            return "kilo/particle-ai/particle-1:free"

        def auto_entry_for(self, provider_id, model_id, requested_model):
            if requested_model.strip().lower() == "auto":
                return {"provider": provider_id, "model": model_id}
            return None

    cfg = {"allowed_model_patterns": None, "dynamic_fallback_model": None}
    target, skip, err = resolve_candidate_model(
        FakeRouter(),
        "kilo",
        cfg,
        "auto",
        [],
        is_paid=False,
        prompt_tokens=123,
    )
    assert target == "kilo/particle-ai/particle-1:free"
    assert skip is None and err is None
    assert captured["prompt_tokens"] == 123


def test_auto_entry_for_is_null_for_non_auto_requests():
    router = Router()
    entry = router._auto_entries[0]
    assert router.auto_entry_for(entry["provider"], entry["model"], "auto") == entry
    assert router.auto_entry_for(entry["provider"], entry["model"], "free-auto") is None
    assert router.auto_entry_for(entry["provider"], entry["model"], "auto-go") is None


def test_warning_entries_are_not_auto_entries():
    router = Router()
    usable_ids = {e["id"] for e in router._auto_entries}
    warning_ids = {m["id"] for m in DATA["models"] + DATA["review"] if m["warnings"]}
    assert warning_ids
    assert not (warning_ids & usable_ids)


def test_auto_forces_max_reasoning_on_effort_providers():
    payload: dict = {}
    cfg = {"thinking_params": ["reasoning_effort"]}
    applied = apply_thinking_params(
        payload,
        cfg,
        "some-model",
        allowlist_entry={"max_reasoning_level": "max"},
    )
    assert applied == "max"
    assert payload["reasoning_effort"] == "max"


def test_auto_forces_max_reasoning_on_reasoning_providers():
    payload: dict = {}
    cfg = {"thinking_params": ["reasoning"]}
    applied = apply_thinking_params(
        payload,
        cfg,
        "some-model",
        allowlist_entry={"max_reasoning_level": "xhigh"},
    )
    assert applied == "xhigh"
    assert payload["reasoning"] == {"effort": "xhigh"}


def test_auto_forced_reasoning_uses_level_for_reasoning_effort():
    cfg = {"thinking_params": ["reasoning_effort"]}
    for level in ("max", "xhigh"):
        payload = {}
        applied = apply_thinking_params(
            payload,
            cfg,
            "some-model",
            allowlist_entry={"max_reasoning_level": level},
        )
        assert applied == level
        assert payload["reasoning_effort"] == level


def test_auto_forced_reasoning_overrides_caller_reasoning_object():
    payload = {"reasoning": {"effort": "low", "summary": "auto"}}
    cfg = {"thinking_params": ["reasoning"]}
    applied = apply_thinking_params(
        payload,
        cfg,
        "some-model",
        allowlist_entry={"max_reasoning_level": "xhigh"},
    )
    assert applied == "xhigh"
    assert payload["reasoning"]["effort"] == "xhigh"
    assert payload["reasoning"]["summary"] == "auto"


def test_auto_thinking_level_maps_to_max_for_reasoning_providers():
    payload: dict = {}
    cfg = {"thinking_params": ["reasoning"]}
    apply_thinking_params(
        payload,
        cfg,
        "some-model",
        allowlist_entry={"max_reasoning_level": "thinking"},
    )
    assert payload["reasoning"] == {"effort": "max"}


def test_auto_does_not_add_reasoning_to_providers_without_declared_support():
    payload: dict = {}
    cfg = {"thinking_params": None}
    applied = apply_thinking_params(
        payload,
        cfg,
        "some-model",
        allowlist_entry={"max_reasoning_level": "max"},
    )
    assert applied is None
    assert payload == {}


def test_auto_uses_real_gemini_thinking_config_for_allowlisted_entry():
    router = Router()
    entry = next(e for e in router._auto_entries if e["provider"] == "gemini")
    cfg = PROVIDERS["gemini"]
    assert cfg["thinking_params"] == ["reasoning_effort"]
    payload: dict = {}
    applied = apply_thinking_params(payload, cfg, entry["model"], allowlist_entry=entry)
    assert applied == "max"
    assert payload["reasoning_effort"] == "max"


def test_auto_adds_no_thinking_to_kilo_config():
    router = Router()
    entry = next(e for e in router._auto_entries if e["provider"] == "kilo")
    cfg = PROVIDERS["kilo"]
    assert "thinking_params" not in cfg or cfg["thinking_params"] is None
    payload: dict = {}
    applied = apply_thinking_params(payload, cfg, entry["model"], allowlist_entry=entry)
    assert applied is None
    assert payload == {}
