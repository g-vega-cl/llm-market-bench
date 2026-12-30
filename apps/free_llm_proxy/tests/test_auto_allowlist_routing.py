import json
from pathlib import Path

from apps.free_llm_proxy.request_helpers import apply_thinking_params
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


def test_auto_uses_first_allowlisted_model_per_provider():
    router = Router()
    entry = next(e for e in router._auto_entries if e["provider"] == "kilo")
    resolved = router.resolve_model_for_provider(
        "kilo", "auto", [entry["model"], "unlisted:free"]
    )
    assert resolved == entry["model"]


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
    assert applied == "high"
    assert payload["reasoning_effort"] == "high"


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
    assert applied == "high"
    assert payload["reasoning_effort"] == "high"


def test_auto_adds_no_thinking_to_kilo_config():
    router = Router()
    entry = next(e for e in router._auto_entries if e["provider"] == "kilo")
    cfg = PROVIDERS["kilo"]
    assert "thinking_params" not in cfg or cfg["thinking_params"] is None
    payload: dict = {}
    applied = apply_thinking_params(payload, cfg, entry["model"], allowlist_entry=entry)
    assert applied is None
    assert payload == {}
