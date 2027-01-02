"""Focused unit tests for apps.free_llm_proxy.request_helpers."""

from types import SimpleNamespace

from apps.free_llm_proxy.request_helpers import (
    apply_output_ceiling,
    apply_request_tags,
    apply_thinking_params,
    extract_prompt_preview,
    failure_priority,
    is_explicit_paid_request,
    normalize_non_streaming_choices,
    resolve_candidate_model,
)


def test_failure_priority_orders_rate_limit_above_4xx_5xx_and_other():
    assert (
        failure_priority(429)
        > failure_priority(403)
        > failure_priority(503)
        > failure_priority(200)
    )


def test_apply_thinking_params_ignores_whitespace_effort_and_bool_budget():
    p_cfg = {
        "thinking_params": ["reasoning_effort"],
        "default_reasoning_effort": "high",
        "default_reasoning_models": ["auto/reasoning:free"],
    }
    payload = {
        "model": "auto/reasoning:free",
        "reasoning_effort": "   ",
        "reasoning_budget_tokens": False,
    }
    applied = apply_thinking_params(payload, p_cfg, "freeai/auto/reasoning:free")
    assert applied == "high"
    assert payload["reasoning_effort"] == "high"
    assert "reasoning_budget_tokens" not in payload


def test_apply_thinking_params_maps_thinking_allowlist_level_to_max():
    p_cfg = {"thinking_params": ["reasoning"]}
    payload = {"model": "m", "reasoning_effort": "low"}
    applied = apply_thinking_params(
        payload,
        p_cfg,
        "provider/m",
        allowlist_entry={"max_reasoning_level": "thinking"},
    )
    assert applied == "max"
    assert payload["reasoning"] == {"effort": "max"}
    assert "reasoning_effort" not in payload


def test_apply_request_tags_preserves_caller_user_tag_and_drops_malformed():
    p_cfg = {"request_tags": ["user=benchify"]}
    payload_malformed = {"tags": "not-a-list"}
    apply_request_tags(payload_malformed, p_cfg)
    assert payload_malformed["tags"] == ["user=benchify"]

    payload_custom = {"tags": ["user=custom", "  ", 42]}
    apply_request_tags(payload_custom, p_cfg)
    assert payload_custom["tags"] == ["user=custom"]


def test_apply_output_ceiling_clamps_int_and_ignores_bool():
    p_cfg = {"max_output_tokens": 4096}
    payload = {"max_tokens": 9000, "max_completion_tokens": True}
    apply_output_ceiling(payload, p_cfg)
    assert payload["max_tokens"] == 4096
    assert payload["max_completion_tokens"] is True


def test_resolve_candidate_model_refuses_paid_or_free_only_without_catalog():
    class UnusedRouter:
        pass

    target, skip, err = resolve_candidate_model(
        UnusedRouter(),  # type: ignore[arg-type]
        "opencode-go",
        {},
        "auto",
        [],
        is_paid=True,
    )
    assert target is None
    assert "paid dispatch refused" in (skip or "")
    assert err is not None

    target2, skip2, err2 = resolve_candidate_model(
        UnusedRouter(),  # type: ignore[arg-type]
        "kilo",
        {"allowed_model_patterns": ["*:free"]},
        "auto",
        [],
        is_paid=False,
    )
    assert target2 is None
    assert "free-only dispatch refused" in (skip2 or "")
    assert err2 is not None


def test_extract_prompt_preview_handles_multimodal_and_truncates():
    messages = [
        SimpleNamespace(
            role="user",
            content=[
                {
                    "type": "image_url",
                    "image_url": {"url": "https://example.com/a.png"},
                },
                {"type": "text", "text": "Analyze   SPY   macro   regime   today"},
            ],
        )
    ]
    assert extract_prompt_preview(messages, max_length=15) == "Analyze SPY mac..."
    assert is_explicit_paid_request("Opencode-Go/model-x", "opencode-go") is True
    assert is_explicit_paid_request("auto", "opencode-go") is False


def test_normalize_non_streaming_choices_backfills_missing_or_null_content():
    body = {
        "choices": [
            {"message": {"role": "assistant", "content": None}},
            {"message": {"role": "assistant"}},
            {"message": {"role": "assistant", "content": "ok"}},
        ]
    }
    normalize_non_streaming_choices(body)
    assert [c["message"]["content"] for c in body["choices"]] == ["", "", "ok"]
