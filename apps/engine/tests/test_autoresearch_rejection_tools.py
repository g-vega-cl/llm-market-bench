"""Unit tests for the autoresearch rejection-inspection tools and the track_claude tool loop.

The second-step LLM verifier was removed in December 2026; these tools now surface the
deterministic guardrails and the REJECTED_* decisions those guardrails produce.
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from autoresearch import researcher
from core.llm import tools
from core.llm.handlers import base


def _chain(rows):
    chain = MagicMock()
    for method in ("select", "eq", "in_", "like", "order", "limit"):
        getattr(chain, method).return_value = chain
    chain.execute = AsyncMock(return_value=MagicMock(data=rows))
    return chain


@pytest.mark.asyncio
async def test_inspect_trade_rejections_rejects_unknown_track():
    """An unknown track returns an error instead of querying any portfolio."""
    res = await tools.execute_inspect_trade_rejections_tool(track_id="track_nope")

    assert "unknown autoresearch track" in res.lower()
    assert "REJECTED_" not in res


@pytest.mark.asyncio
async def test_inspect_trade_rejections_payload():
    """The tool returns the guardrail list, recent rejections, and a strategic nudge."""
    rows = [
        {
            "id": "dec-1",
            "ticker": "NVDA",
            "signal": "BUY",
            "status": "REJECTED_POSITION_CAP",
            "reasoning": "Strong hyperscaler demand and datacenter growth momentum.",
            "model_name": "claude-haiku-5-5",
            "metadata": {"reason": "Position would exceed MAX_POSITION_WEIGHT_PCT (22%) of equity."},
            "created_at": "2026-09-01T10:00:00Z",
        },
        {
            "id": "dec-2",
            "ticker": "TSLA",
            "signal": "BUY",
            "status": "REJECTED_STALE_QUOTE",
            "reasoning": "Breakout above 50-day moving average on robotaxi sentiment.",
            "model_name": "deepseek-flash",
            "metadata": {"reason": "Price drifted 2.4% between analysis and execution."},
            "created_at": "2026-09-02T11:00:00Z",
        },
    ]
    chain = _chain(rows)
    mock_sb = MagicMock()
    mock_sb.table.return_value = chain

    with patch("tools.compliance.get_async_db_client", new_callable=AsyncMock, return_value=mock_sb):
        output = await tools.execute_inspect_trade_rejections_tool(track_id="track_claude", limit=5)

    # 1. Guardrails, not a verifier SOP
    assert "DETERMINISTIC EXECUTION GUARDRAILS" in output
    assert "MAX_POSITION_WEIGHT_PCT" in output
    assert "verifier" not in output.lower()

    # 2. Rejection details
    assert "NVDA" in output
    assert "TSLA" in output
    assert "REJECTED_POSITION_CAP" in output
    assert "REJECTED_STALE_QUOTE" in output
    assert "Position would exceed MAX_POSITION_WEIGHT_PCT" in output
    assert "Price drifted 2.4%" in output

    # 3. Strategic nudge pointing at the deterministic checks
    assert "STRATEGIC NUDGE" in output
    assert "nothing downstream rescues" in output

    # 4. The query is scoped to REJECTED_* rows for the track's models
    chain.like.assert_called_once_with("status", "REJECTED_%")
    chain.in_.assert_called_once()
    assert set(chain.in_.call_args.args[1]) == set(
        __import__("core.config", fromlist=["AUTORESEARCH_TRACKS"]).AUTORESEARCH_TRACKS["track_claude"]
    )


@pytest.mark.asyncio
async def test_inspect_trade_rejections_zero_rejections():
    """An empty result still returns the guardrails plus an explicit notice."""
    chain = _chain([])
    mock_sb = MagicMock()
    mock_sb.table.return_value = chain

    with patch("tools.compliance.get_async_db_client", new_callable=AsyncMock, return_value=mock_sb):
        output = await tools.execute_inspect_trade_rejections_tool(track_id="track_claude", limit=5)

    assert "DETERMINISTIC EXECUTION GUARDRAILS" in output
    assert "No REJECTED_* decisions recorded" in output
    assert "track_claude" in output


@pytest.mark.asyncio
async def test_base_execute_tool_dispatches_inspect_trade_rejections():
    """The handler base routes the new tool name to the tool implementation."""
    with patch("core.llm.tools.execute_inspect_trade_rejections_tool", new_callable=AsyncMock) as mock_exec:
        mock_exec.return_value = "Mocked Rejection Tool Output"
        res = await base.execute_tool(
            "inspect_trade_rejections",
            {"limit": 3, "ticker": "MSFT"},
            model_name="deepseek-flash",
            track_id="track_claude",
        )

        assert res == "Mocked Rejection Tool Output"
        mock_exec.assert_called_once_with(limit=3, ticker="MSFT", track_id="track_claude")


@pytest.mark.asyncio
async def test_get_trade_rejections_tool_reads_rejected_rows():
    """The agent-facing rejection tool keeps only REJECTED_* rows and reports their reasons."""
    rows = [
        {"id": "1", "ticker": "AAPL", "signal": "BUY", "status": "VALIDATED", "reasoning": "ok", "metadata": {}},
        {
            "id": "2",
            "ticker": "AAPL",
            "signal": "BUY",
            "status": "REJECTED_MARGIN",
            "reasoning": "Breakout thesis",
            "model_name": "gpt-6-luna",
            "metadata": {"reason": "Insufficient buying power."},
        },
    ]
    chain = _chain(rows)
    mock_sb = MagicMock()
    mock_sb.table.return_value = chain

    with patch("tools.compliance.get_async_db_client", new_callable=AsyncMock, return_value=mock_sb):
        output = await tools.execute_get_trade_rejections_tool(ticker="AAPL", limit=5, model_name="gpt-6-luna")

    assert "REJECTED_MARGIN" in output
    assert "Insufficient buying power." in output
    assert "VALIDATED" not in output


@pytest.mark.asyncio
async def test_autoresearcher_tool_loop_offers_rejection_tool_for_track_claude():
    """run_research passes the rejection tool only to the track_claude tool loop."""
    mock_client = MagicMock()
    mock_client.client = MagicMock()

    mock_result = researcher.PromptResearchResult(
        new_prompt_text="New Prompt",
        selected_tools=["get_stock_quote"],
        selected_prompt_blocks=[],
        change_description="Test change",
        experiment_type="incremental",
        research_reasoning="Reasoning",
        confidence=90,
    )
    mock_client.chat.completions.create = AsyncMock(return_value=mock_result)

    with (
        patch("autoresearch.researcher._get_client_and_provider_for_model", return_value=(mock_client, "deepseek")),
        patch("autoresearch.tools.query_trade_postmortems", new_callable=AsyncMock, return_value=""),
        patch("core.llm.handlers.deepseek.run_tool_loop", new_callable=AsyncMock) as mock_deepseek_tool_loop,
    ):
        await researcher.run_research(report="Report", track_id="track_claude")
        assert mock_deepseek_tool_loop.call_count == 1
        override_tools = mock_deepseek_tool_loop.call_args.kwargs.get("override_tools") or []
        tool_names = [t.get("function", {}).get("name") for t in override_tools]
        assert "inspect_trade_rejections" in tool_names

        mock_deepseek_tool_loop.reset_mock()
        await researcher.run_research(report="Report", track_id="track_default")
        if mock_deepseek_tool_loop.call_count > 0:
            override_tools = mock_deepseek_tool_loop.call_args.kwargs.get("override_tools") or []
            tool_names = [t.get("function", {}).get("name") for t in override_tools]
            assert "inspect_trade_rejections" not in tool_names
