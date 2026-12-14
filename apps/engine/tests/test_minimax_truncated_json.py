"""Truncated-response recovery for the MiniMax JSON client.

The model writes an unbounded ``reasoning`` string; when the completion ceiling
cuts the response mid-string the whole prediction used to be discarded. These
tests pin the salvage path, its schema gate, and the refusals that keep a partial
object from being persisted as a complete prediction.
"""

import os
import sys
from unittest.mock import AsyncMock

import pytest

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../")))
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "../")))

from core.llm.minimax import (  # noqa: E402
    MiniMaxClient,
    _closing_suffix,
    _last_comma_outside_string,
    _salvage_truncated_json_object,
)

REQUIRED = {
    "predicted_sector": str,
    "predicted_worst_sector": str,
    "predicted_pair": list,
    "confidence": float,
}

# Cut inside the reasoning string: every earlier member is complete.
TRUNCATED_REASONING = """{
  "predicted_sector": "XLK",
  "predicted_worst_sector": "XLE",
  "predicted_pair": ["XLK", "XLE"],
  "confidence": 72.0,
  "worst_confidence": 76.0,
  "reasoning": "Horizon: December 14-20, 2026. Best sector: XLK, with a target of outperforming"""


def test_closing_suffix_closes_unterminated_string_and_containers():
    assert _closing_suffix('{"a": 1') == "}"
    assert _closing_suffix('{"a": "partial') == '"}'
    assert _closing_suffix('{"a": 1}') == ""
    assert _closing_suffix('{"a": ["x", ') == "]}"


def test_last_comma_ignores_commas_inside_strings():
    text = '{"a": "x, y", "b": 1'
    cut = _last_comma_outside_string(text)
    assert text[cut] == ","
    assert text[cut + 1 :].strip().startswith('"b"')


def test_salvage_drops_the_member_the_cut_landed_in():
    parsed = _salvage_truncated_json_object(TRUNCATED_REASONING, REQUIRED)

    assert parsed is not None
    assert parsed["predicted_sector"] == "XLK"
    assert parsed["predicted_worst_sector"] == "XLE"
    assert parsed["predicted_pair"] == ["XLK", "XLE"]
    assert parsed["confidence"] == 72.0
    assert parsed["worst_confidence"] == 76.0
    assert "reasoning" not in parsed


def test_salvage_refuses_a_number_cut_mid_digits():
    truncated = (
        '{"predicted_sector": "XLK", "predicted_worst_sector": "XLE", "predicted_pair": ["XLK", "XLE"], "confidence": 7'
    )
    assert _salvage_truncated_json_object(truncated, REQUIRED) is None


def test_salvage_refuses_a_ticker_cut_mid_string():
    truncated = '{"predicted_sector": "XLK", "predicted_worst_sector": "XLE", "predicted_pair": ["XLK", "XL'
    assert _salvage_truncated_json_object(truncated, REQUIRED) is None


def test_salvage_ignores_balanced_content():
    assert _salvage_truncated_json_object('{"predicted_sector": "XLK"}', REQUIRED) is None
    assert _salvage_truncated_json_object("not json at all", REQUIRED) is None


def test_salvage_refuses_when_required_keys_are_absent():
    truncated = '{"reasoning": "a long explanation that gets cut here'
    assert _salvage_truncated_json_object(truncated, REQUIRED) is None


def test_salvage_refuses_when_a_required_type_is_wrong():
    truncated = TRUNCATED_REASONING.replace('"confidence": 72.0', '"confidence": "high"')
    assert _salvage_truncated_json_object(truncated, REQUIRED) is None


def test_salvage_accepts_an_integer_confidence():
    truncated = (
        '{"predicted_sector": "XLK", "predicted_worst_sector": "XLE", '
        '"predicted_pair": ["XLK", "XLE"], "confidence": 72, "reasoning": "cut here'
    )
    parsed = _salvage_truncated_json_object(truncated, REQUIRED)
    assert parsed is not None
    assert parsed["confidence"] == 72


def test_salvage_rejects_a_boolean_confidence():
    truncated = (
        '{"predicted_sector": "XLK", "predicted_worst_sector": "XLE", '
        '"predicted_pair": ["XLK", "XLE"], "confidence": true, "reasoning": "cut here'
    )
    assert _salvage_truncated_json_object(truncated, REQUIRED) is None


@pytest.mark.asyncio
async def test_yaml_fallback_cannot_bypass_a_supplied_schema():
    client = MiniMaxClient(api_key="test-key")
    client.chat = AsyncMock(
        return_value={
            "content": '{"predicted_sector": "XLK", "predicted_worst_sector": "XLE", "predicted_pair": ["XLK"],}',
            "finish_reason": "stop",
            "usage": {"input_tokens": 1200, "output_tokens": 900},
            "reasoning_chars": 100,
        }
    )

    with pytest.raises(ValueError, match="Invalid JSON response"):
        await client.chat_with_json_response([{"role": "user", "content": "hi"}], required_keys=REQUIRED)


@pytest.mark.asyncio
async def test_truncated_payload_is_salvaged_only_for_length_finish():
    client = MiniMaxClient(api_key="test-key")
    client.chat = AsyncMock(
        return_value={
            "content": TRUNCATED_REASONING,
            "finish_reason": "length",
            "usage": {"input_tokens": 1200, "output_tokens": 8192},
            "reasoning_chars": 17947,
        }
    )

    parsed = await client.chat_with_json_response([{"role": "user", "content": "hi"}], required_keys=REQUIRED)

    assert parsed["predicted_sector"] == "XLK"
    assert parsed["confidence"] == 72.0
    assert "reasoning" not in parsed


@pytest.mark.asyncio
async def test_malformed_response_with_stop_finish_is_not_salvaged():
    client = MiniMaxClient(api_key="test-key")
    client.chat = AsyncMock(
        return_value={
            "content": TRUNCATED_REASONING,
            "finish_reason": "stop",
            "usage": {"input_tokens": 1200, "output_tokens": 900},
            "reasoning_chars": 100,
        }
    )

    with pytest.raises(ValueError, match="Invalid JSON response"):
        await client.chat_with_json_response([{"role": "user", "content": "hi"}], required_keys=REQUIRED)


@pytest.mark.asyncio
async def test_callers_without_a_schema_keep_the_strict_behaviour():
    client = MiniMaxClient(api_key="test-key")
    client.chat = AsyncMock(
        return_value={
            "content": TRUNCATED_REASONING,
            "finish_reason": "length",
            "usage": {"input_tokens": 1200, "output_tokens": 8192},
            "reasoning_chars": 17947,
        }
    )

    with pytest.raises(ValueError, match="Invalid JSON response"):
        await client.chat_with_json_response([{"role": "user", "content": "hi"}])


@pytest.mark.asyncio
async def test_chat_with_json_response_forwards_thinking_controls():
    client = MiniMaxClient(api_key="test-key")
    client.chat = AsyncMock(
        return_value={
            "content": '{"predicted_sector": "XLK", "confidence": 70}',
            "finish_reason": "stop",
            "usage": {"input_tokens": 10, "output_tokens": 20},
            "reasoning_chars": 0,
        }
    )

    await client.chat_with_json_response(
        [{"role": "user", "content": "hi"}],
        max_completion_tokens=8192,
        reasoning_effort="low",
        required_keys=REQUIRED,
    )

    kwargs = client.chat.await_args.kwargs
    assert kwargs["reasoning_effort"] == "low"
    assert kwargs["max_completion_tokens"] == 8192


@pytest.mark.asyncio
async def test_empty_content_error_names_the_thinking_budget():
    client = MiniMaxClient(api_key="test-key")
    client.chat = AsyncMock(
        return_value={
            "content": "",
            "finish_reason": "length",
            "usage": {"input_tokens": 1200, "output_tokens": 8192},
            "reasoning_chars": 17947,
        }
    )

    with pytest.raises(ValueError, match=r"finish_reason=length.*reasoning_chars=17947"):
        await client.chat_with_json_response([{"role": "user", "content": "hi"}], required_keys=REQUIRED)
