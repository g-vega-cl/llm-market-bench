import json
from pathlib import Path

import pytest

from apps.free_llm_proxy.auto_allowlist import (
    enabled_entries,
    entry_fits_context,
    load_auto_allowlist,
)

ROOT = Path(__file__).resolve().parents[1]
DATA = json.loads((ROOT / "auto_models.json").read_text())

DEFAULTS = DATA["defaults"]
MODELS = DATA["models"]
REVIEW = DATA["review"]
BY_ID = {m["id"]: m for m in MODELS + REVIEW}


def test_defaults_are_explicit():
    assert DEFAULTS["default_max_reasoning_tokens"] == 65536
    assert DEFAULTS["answer_reserve_tokens"] == 1024
    assert DEFAULTS["min_reasoning_floor"] == 2048


def test_enabled_count_and_duplicates():
    assert len(MODELS) == 67
    assert all(m["enabled"] for m in MODELS)
    assert all(not m["warnings"] for m in MODELS)
    assert len(BY_ID) == len(MODELS) + len(REVIEW)
    assert len({m["id"] for m in MODELS}) == len(MODELS)


def test_kilo_lfm_removed_and_openrouter_lfm_flagged():
    assert "kilo/liquid/lfm-3-1.7b:free" not in BY_ID
    lfm = BY_ID["openrouter/liquid/lfm-3-1.7b:free"]
    assert lfm["enabled"] is False
    assert lfm["review_reason"] == "small_output_8192"
    assert lfm["effective_max_reasoning_tokens"] == 8192 - 1024


def test_every_enabled_model_has_explicit_max_reasoning_level():
    allowed = {"max", "xhigh", "high", "thinking"}
    for model in MODELS:
        assert model["max_reasoning_level"] in allowed, model["id"]


def test_enabled_models_are_128k_and_above():
    for model in MODELS:
        assert model["context_window"] >= 128000, model["id"]


def test_effective_reasoning_formula():
    for model in MODELS:
        if model["max_output_tokens"] is None:
            assert (
                model["effective_max_reasoning_tokens"]
                == DEFAULTS["default_max_reasoning_tokens"]
            )
            assert model["output_known"] is False
        else:
            expected = min(
                DEFAULTS["default_max_reasoning_tokens"],
                model["max_output_tokens"] - DEFAULTS["answer_reserve_tokens"],
            )
            assert model["effective_max_reasoning_tokens"] == expected, model["id"]
            assert model["prompt_room_tokens"] == (
                model["context_window"]
                - model["max_output_tokens"]
                - DEFAULTS["answer_reserve_tokens"]
            ), model["id"]


def test_effective_reasoning_floor():
    for model in MODELS:
        assert (
            model["effective_max_reasoning_tokens"] >= DEFAULTS["min_reasoning_floor"]
        ), model["id"]


def test_paid_only_opencode_go():
    for model in MODELS:
        if model["billing"] == "paid":
            assert model["provider"] == "opencode-go", model["id"]


def test_warning_entries_are_moved_to_review():
    flagged = {
        "nvidia/stepfun-ai/step-5-preview",
        "opencode-go/grok-4.7",
        "opencode-go/kimi-k3",
        "opencode-go/kimi-k3.1-pro",
        "opencode-go/kimi-k3.1-pro-fast",
        "opencode-go/kimi-k3.2-flash",
        "opencode-go/subq-savant-1.4",
        "opencode-go/subq-savant-1.5",
        "nvidia/minimaxai/minimax-m3.1-flash",
        "nvidia/moonshotai/kimi-k3.1-pro",
        "nvidia/qwen/qwen4-35b-a3b",
        "nvidia/poolside/laguna-xs-2.1",
        "nvidia/thinkingmachines/inkling-2-mini",
        "nvidia/thinkingmachines/inkling-2-small",
    }
    for model_id in flagged:
        assert model_id not in {m["id"] for m in MODELS}, model_id
        entry = BY_ID[model_id]
        assert entry["enabled"] is False
        assert entry["review_reason"].startswith("warning_")
        assert entry["warnings"]
    assert len(REVIEW) == 34


def test_unknown_outputs_are_not_enabled():
    unknown = {
        "nvidia/minimaxai/minimax-m3.1-flash",
        "nvidia/moonshotai/kimi-k3.1-pro",
        "nvidia/qwen/qwen4-35b-a3b",
        "nvidia/poolside/laguna-xs-2.1",
        "nvidia/thinkingmachines/inkling-2-mini",
        "nvidia/thinkingmachines/inkling-2-small",
    }
    assert not (unknown & {m["id"] for m in MODELS})
    assert unknown <= {r["id"] for r in REVIEW}


def test_review_entries_are_disabled():
    assert len(REVIEW) == 34
    assert all(not r["enabled"] for r in REVIEW)
    assert all(r["review_reason"] for r in REVIEW)


def test_review_paid_entries_are_opencode_go():
    for entry in REVIEW:
        if entry["billing"] == "paid":
            assert entry["provider"] == "opencode-go", entry["id"]


def test_loader_fails_closed_on_malformed_json(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("{not-json")
    with pytest.raises(json.JSONDecodeError):
        load_auto_allowlist(bad)


def test_loader_fails_closed_without_defaults(tmp_path):
    bad = tmp_path / "empty.json"
    bad.write_text(json.dumps({"models": []}))
    with pytest.raises(ValueError, match="missing defaults"):
        load_auto_allowlist(bad)


def test_empty_models_produce_no_auto_entries():
    data = {
        "defaults": {
            "default_max_reasoning_tokens": 65536,
            "answer_reserve_tokens": 1024,
            "min_reasoning_floor": 2048,
        },
        "models": [],
    }
    assert enabled_entries(data) == []


def test_loader_returns_67_usable_entries():
    data = load_auto_allowlist()
    entries = enabled_entries(data)
    assert len(entries) == 67
    assert all(not e["warnings"] for e in entries)
    assert all(e["effective_max_reasoning_tokens"] >= 2048 for e in entries)
    assert all(e["context_window"] >= 128000 for e in entries)


def test_loader_orders_free_before_paid():
    entries = enabled_entries()
    first_paid = next(i for i, e in enumerate(entries) if e["billing"] == "paid")
    assert all(e["billing"] == "free" for e in entries[:first_paid])
    assert all(e["billing"] == "paid" for e in entries[first_paid:])


def test_entry_fits_context_uses_full_output_budget():
    data = load_auto_allowlist()
    entry = enabled_entries(data)[0]
    assert entry_fits_context(entry, 1000, data)
    assert not entry_fits_context(entry, entry["context_window"], data)
    assert entry_fits_context(entry, None, data)


def test_entry_fits_context_uses_max_output_not_effective_reasoning():
    data = load_auto_allowlist()
    entry = enabled_entries(data)[0]
    expanded = {
        **entry,
        "max_output_tokens": 131_072,
        "effective_max_reasoning_tokens": 65_536,
        "context_window": 1_048_576,
    }
    reserve = data["defaults"]["answer_reserve_tokens"]
    max_prompt = 1_048_576 - 131_072 - reserve
    assert not entry_fits_context(expanded, 950_000, data)
    assert entry_fits_context(expanded, max_prompt, data)
    assert not entry_fits_context(expanded, max_prompt + 1, data)


def test_entry_fits_context_boundary():
    data = load_auto_allowlist()
    entry = next(
        e
        for e in enabled_entries(data)
        if e["max_output_tokens"] > e["effective_max_reasoning_tokens"]
    )
    reserve = data["defaults"]["answer_reserve_tokens"]
    max_prompt = entry["context_window"] - entry["max_output_tokens"] - reserve
    assert entry_fits_context(entry, max_prompt, data)
    assert not entry_fits_context(entry, max_prompt + 1, data)


def test_entry_fits_context_rejects_unknown_max_output():
    entry = enabled_entries(DATA)[0]
    entry["max_output_tokens"] = None
    assert not entry_fits_context(entry, 1000, DATA)


def test_enabled_entries_rejects_unknown_max_output():
    data = json.loads(json.dumps(DATA))
    entry = next(m for m in data["models"] if m["enabled"])
    entry["max_output_tokens"] = None
    entry["output_known"] = False
    entry["warnings"] = []
    enabled = enabled_entries(data)
    assert all(e["id"] != entry["id"] for e in enabled)


def test_enabled_entries_empty_dict_does_not_reload():
    with pytest.raises(KeyError):
        enabled_entries({})


def test_enabled_entries_recompute_stale_reasoning_budget():
    data = json.loads(json.dumps(DATA))
    entry = next(e for e in data["models"] if e["enabled"])
    entry["effective_max_reasoning_tokens"] = 999_999
    enabled = enabled_entries(data)
    recomputed = next(e for e in enabled if e["id"] == entry["id"])
    expected = min(
        data["defaults"]["default_max_reasoning_tokens"],
        entry["max_output_tokens"] - data["defaults"]["answer_reserve_tokens"],
    )
    assert recomputed["effective_max_reasoning_tokens"] == expected
