"""Hermetic tests for the COMMUNITY SIGNAL (research claim) lane in the trader prompt."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from trading.live_intraday_agent import (
    _recent_community_claims,
    execute_intraday_agent_step,
    reset_community_claim_cache,
)


def _step_mocks() -> tuple[MagicMock, MagicMock]:
    mock_alpaca_data = MagicMock()
    bar = MagicMock()
    bar.timestamp = MagicMock()
    bar.timestamp.isoformat.return_value = "2026-11-30T20:30:00Z"
    bar.open, bar.high, bar.low, bar.close = 582.0, 582.5, 581.8, 582.3
    bar.volume = 5000.0
    mock_alpaca_data.get_stock_bars.return_value = MagicMock(data={"SPY": [bar] * 25})

    mock_sb = MagicMock()
    table = MagicMock()
    table.select.return_value.order.return_value.limit.return_value.execute.return_value = MagicMock(data=[])
    table.insert.return_value.execute.return_value = MagicMock(data=[{"id": "mf-001"}])
    mock_sb.table.return_value = table
    mock_sb.rpc.return_value.execute.return_value = MagicMock(data={})
    return mock_alpaca_data, mock_sb


def _llm_capture() -> tuple[AsyncMock, dict]:
    """HTTP double that records the prompt the trader sent and returns a HOLD."""
    captured: dict = {}
    mock_http = AsyncMock()
    resp = MagicMock()
    resp.status_code = 200
    resp.json.return_value = {
        "choices": [
            {
                "message": {
                    "content": json.dumps(
                        {"action": "HOLD", "conviction": 50, "thought": "Waiting.", "memories_consulted": []}
                    )
                }
            }
        ]
    }

    def _post(_url, **kwargs):
        captured["body"] = kwargs.get("json", {})
        return resp

    mock_http.post.side_effect = _post
    return mock_http, captured


def _hold_portfolio() -> AsyncMock:
    return AsyncMock(return_value={"status": "HOLD", "order_id": None, "alpaca_status": "SKIPPED_NO_POSITION"})


@pytest.mark.asyncio
async def test_trader_prompt_carries_community_signal_when_claims_exist():
    mock_alpaca_data, mock_sb = _step_mocks()
    mock_http, captured = _llm_capture()

    with (
        patch("trading.live_intraday_agent.aggregate_intraday_news", new=AsyncMock(return_value=[])),
        patch("trading.live_intraday_agent.execute_intraday_portfolio_turn", new=_hold_portfolio()),
    ):
        result = await execute_intraday_agent_step(
            alpaca_data_client=mock_alpaca_data,
            sb_client=mock_sb,
            http_client=mock_http,
            community_claims=[
                {
                    "headline": "Retail flow pinned long 590 into opex",
                    "source": "r/options",
                    "event_timestamp": "2026-11-30T20:00:00Z",
                }
            ],
        )

    prompt = captured["body"]["messages"][1]["content"]
    assert "COMMUNITY SIGNAL (unverified retail opinion" in prompt
    assert "[r/options] Retail flow pinned long 590 into opex" in prompt
    assert result["community_claims"] == 1
    assert "community_ms" in result["stage_timings_ms"]


@pytest.mark.asyncio
async def test_trader_prompt_omits_community_signal_without_claims():
    mock_alpaca_data, mock_sb = _step_mocks()
    mock_http, captured = _llm_capture()

    with (
        patch("trading.live_intraday_agent.aggregate_intraday_news", new=AsyncMock(return_value=[])),
        patch("trading.live_intraday_agent.execute_intraday_portfolio_turn", new=_hold_portfolio()),
    ):
        result = await execute_intraday_agent_step(
            alpaca_data_client=mock_alpaca_data,
            sb_client=mock_sb,
            http_client=mock_http,
            community_claims=[],
        )

    assert "COMMUNITY SIGNAL" not in captured["body"]["messages"][1]["content"]
    assert result["community_claims"] == 0


@pytest.mark.asyncio
async def test_community_claim_cache_queries_once_per_ttl():
    reset_community_claim_cache()
    fetch = AsyncMock(return_value=[{"headline": "gamma flip at 585"}])
    with patch("trading.live_intraday_agent.get_recent_community_claims", new=fetch):
        first = await _recent_community_claims(MagicMock())
        second = await _recent_community_claims(MagicMock())

    assert first == second == [{"headline": "gamma flip at 585"}]
    assert fetch.await_count == 1
    reset_community_claim_cache()
