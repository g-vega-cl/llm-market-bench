"""Hermetic tests for the auto-go OpenAI-compatible tool loop handler."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from core.llm.handlers import auto_go


def _make_tool_call(call_id: str, name: str, arguments: str):
    return SimpleNamespace(id=call_id, function=SimpleNamespace(name=name, arguments=arguments))


def _make_response(content: str = "", tool_calls=None):
    msg = SimpleNamespace(
        content=content,
        tool_calls=tool_calls,
        model_dump=lambda exclude_none=True: {
            "role": "assistant",
            "content": content,
            **(
                {
                    "tool_calls": [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {"name": tc.function.name, "arguments": tc.function.arguments},
                        }
                        for tc in tool_calls
                    ]
                }
                if tool_calls
                else {}
            ),
        },
    )
    return SimpleNamespace(choices=[SimpleNamespace(message=msg)])


@pytest.mark.asyncio
async def test_auto_go_tool_loop_routes_portfolio_owner_id_and_tracks_stats():
    raw_client = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(
                create=AsyncMock(
                    side_effect=[
                        _make_response(
                            tool_calls=[
                                _make_tool_call(
                                    "tc_1", "calculate_buy_quantity", '{"ticker": "NVDA", "percentage": 15}'
                                )
                            ]
                        ),
                        _make_response(content="Ready to emit JSON."),
                    ]
                )
            )
        )
    )
    messages = [{"role": "system", "content": "sys"}, {"role": "user", "content": "user"}]
    stats: dict[str, int] = {}

    with patch("core.llm.handlers.base.execute_tool", new=AsyncMock(return_value="Buy 10 shares")) as mock_exec:
        out = await auto_go.run_tool_loop(
            raw_client,
            model_name="auto-go",
            messages=messages,
            owner_id="swarm-exp-momentum",
            tool_stats=stats,
        )

    mock_exec.assert_awaited_once_with(
        "calculate_buy_quantity",
        {"ticker": "NVDA", "percentage": 15},
        "swarm-exp-momentum",
    )
    assert out == {"tool_calls": 1, "tool_failures": 0}
    assert any(m.get("role") == "tool" and m.get("content") == "Buy 10 shares" for m in messages)


@pytest.mark.asyncio
async def test_auto_go_tool_loop_handles_invalid_json_without_crashing():
    raw_client = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(
                create=AsyncMock(
                    side_effect=[
                        _make_response(tool_calls=[_make_tool_call("tc_bad", "get_stock_quote", "{not-json")]),
                        _make_response(content="Done"),
                    ]
                )
            )
        )
    )
    messages = [{"role": "user", "content": "hi"}]
    stats = await auto_go.run_tool_loop(raw_client, "auto-go", messages, owner_id="swarm-exp-momentum")

    assert stats["tool_calls"] == 1
    assert stats["tool_failures"] == 1
    assert any(m.get("role") == "tool" and "Invalid JSON" in m.get("content", "") for m in messages)


@pytest.mark.asyncio
async def test_auto_go_tool_loop_counts_request_error_and_stops():
    raw_client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=AsyncMock(side_effect=RuntimeError("502 upstream"))))
    )
    messages = [{"role": "user", "content": "hi"}]
    stats = await auto_go.run_tool_loop(raw_client, "auto-go", messages, owner_id="swarm-exp-momentum")

    assert stats == {"tool_calls": 0, "tool_failures": 1}


def test_prepare_messages_for_provider_flattens_tool_calls_for_auto_go():
    from core.llm.analysis_pipeline.prompt_assembly import prepare_messages_for_provider

    messages = [
        {"role": "system", "content": "You are a trader."},
        {"role": "user", "content": "Analyze NVDA."},
        {
            "role": "assistant",
            "content": "Checking position sizing first.",
            "tool_calls": [
                {
                    "id": "tc_1",
                    "type": "function",
                    "function": {"name": "calculate_buy_quantity", "arguments": '{"ticker": "NVDA"}'},
                }
            ],
        },
        {"role": "tool", "tool_call_id": "tc_1", "content": "Buy 10 shares"},
    ]

    prepared = prepare_messages_for_provider(messages, provider="auto_go", model_name="auto-go")
    assert all(m.get("role") != "tool" for m in prepared)
    assert all("tool_calls" not in m for m in prepared)
    assert all("reasoning_content" not in m for m in prepared)
    assert any("Buy 10 shares" in str(m.get("content", "")) for m in prepared)


@pytest.mark.asyncio
async def test_prompt_factory_build_analysis_messages_with_system_prompt_override():
    from core.llm.prompt_factory import PromptFactory

    messages = await PromptFactory.build_analysis_messages(
        provider="auto_go",
        owner_id="swarm-exp-momentum",
        system_prompt_override="CUSTOM SWARM CHARTER PROMPT",
        portfolio_context="Cash Balance: $10,000.00",
        context="No historical memories.",
        news_content="NVDA leads rally.",
        min_trade_value=1000.0,
        current_day_info="Monday, Dec 27, 2026",
        calendar_knowledge="",
        macro_context="Neutral macro.",
        held_tickers_list="None",
        market_data_block="NVDA $150.00",
        consensus_context="No consensus events.",
    )
    assert len(messages) == 2
    assert messages[0]["role"] == "system"
    assert messages[0]["content"] == "CUSTOM SWARM CHARTER PROMPT"
    assert "Cash Balance: $10,000.00" in messages[1]["content"]
    assert "NVDA $150.00" in messages[1]["content"]
