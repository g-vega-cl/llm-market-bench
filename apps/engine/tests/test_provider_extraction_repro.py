"""TDD reproduction tests for the Anthropic 400 prefill fix, DeepSeek tool-result extraction, and track-scoped experiment tools."""

from unittest.mock import AsyncMock, patch

import pytest

from core.llm.analysis_pipeline import prompt_assembly
from core.llm.handlers import deepseek
from core.models import DecisionsResponse


def test_anthropic_extraction_ends_with_user_when_system_present():
    """Verify build_provider_extraction_args preserves the trailing user message when messages[0] is system.

    Without the fix, line 331 resets final_args['messages'] = messages[1:], wiping out the appended user extraction prompt
    and causing Anthropic to fail with HTTP 400 invalid_request_error (assistant message prefill).
    """
    messages = [
        {"role": "system", "content": "You are a professional trading analyst."},
        {"role": "user", "content": "Analyze AAPL with market data."},
        {"role": "assistant", "content": "I have completed my evaluation."},
    ]

    args = prompt_assembly.build_provider_extraction_args(
        provider="anthropic",
        model_name="claude-haiku-5-5",
        messages=messages,
        response_model=DecisionsResponse,
    )

    # Must extract system message into top-level system parameter
    assert "system" in args
    assert isinstance(args["system"], list)
    assert args["system"][0]["text"] == "You are a professional trading analyst."

    # Messages MUST NOT end with assistant or model role, otherwise Anthropic 400 occurs
    assert len(args["messages"]) >= 2
    assert args["messages"][-1]["role"] == "user", (
        f"Expected last message role to be 'user', but got '{args['messages'][-1]['role']}'. "
        "Anthropic rejects conversations ending with assistant role."
    )


def test_deepseek_has_valid_content_tool_call_only():
    """Verify has_valid_content returns False when assistant message only contains synthetic [Tool Call: ...] markers.

    Without the fix, flattened tool calls count as valid content, causing the pipeline to skip
    requesting structured decisions and resulting in 0-decision outputs.
    """
    messages = [
        {"role": "user", "content": "Analyze trading candidates."},
        {"role": "assistant", "content": "\n[Tool Call: get_portfolio_ledger({})]"},
        {"role": "user", "content": "[Tool Result: {'cash': 10000.0}]"},
    ]

    assert deepseek.has_valid_content(messages) is False, (
        "Expected has_valid_content to be False when assistant message only contains [Tool Call: ...], "
        "but it returned True."
    )


@pytest.mark.asyncio
async def test_resolve_experiment_tools_respects_track_id():
    """Verify resolve_experiment_tools queries get_active_variant with the model's assigned track_id."""
    with (
        patch("core.config.AUTORESEARCH_EXPERIMENT_OWNER_IDS", ["claude-haiku-5-5"]),
        patch("core.config.AUTORESEARCH_TRACKS", {"track_claude": ["claude-haiku-5-5"]}),
        patch("autoresearch.prompt_store.get_active_variant", new_callable=AsyncMock) as mock_get_variant,
    ):
        mock_get_variant.return_value = {
            "research_output": {"selected_tools": ["get_portfolio_ledger", "get_todays_news_menu"]}
        }

        await prompt_assembly.resolve_experiment_tools(
            model_name="claude-haiku-5-5",
            prompt_type="trading",
        )

        assert mock_get_variant.called
        kwargs = mock_get_variant.call_args.kwargs
        assert kwargs.get("track_id") == "track_claude", (
            f"Expected get_active_variant to be called with track_id='track_claude', got {kwargs.get('track_id')}"
        )
