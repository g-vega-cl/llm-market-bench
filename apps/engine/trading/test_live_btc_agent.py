"""Hermetic unit tests for 24/7 dual BTC live trader (auto + Jev) and BTC SSE channel."""

from __future__ import annotations

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from trading.live_btc_agent import (
    BTC_TICKER,
    classify_btc_with_jev,
    execute_live_btc_step,
)
from trading.tape_stream import TapeBroadcaster, start_tape_server


@pytest.mark.asyncio
async def test_classify_btc_with_jev_parses_choice_and_probabilities():
    mock_resp = MagicMock(status_code=200)
    mock_resp.json.return_value = {
        "answers": {
            "action": {
                "choice": "BUY",
                "confidence": 0.76,
                "probabilities": {"BUY": 0.76, "HOLD": 0.18, "SELL": 0.06},
            }
        }
    }

    with patch("trading.live_btc_agent.post_decisions", new_callable=AsyncMock, return_value=mock_resp):
        result = await classify_btc_with_jev(
            state={"ticker": BTC_TICKER, "price": 49500.0},
            api_key="test-or-key",
        )

    assert result["action"] == "BUY"
    assert result["conviction"] == 76
    assert result["probabilities"]["BUY"] == pytest.approx(0.76)
    assert "76% BUY" in result["thought"]


@pytest.mark.asyncio
async def test_classify_btc_with_jev_accepts_short_and_cover_actions():
    for action_name in ("SHORT", "COVER"):
        mock_resp = MagicMock(status_code=200)
        mock_resp.json.return_value = {
            "answers": {
                "action": {
                    "choice": action_name,
                    "confidence": 0.81,
                    "probabilities": {action_name: 0.81, "HOLD": 0.19},
                }
            }
        }
        with patch("trading.live_btc_agent.post_decisions", new_callable=AsyncMock, return_value=mock_resp):
            result = await classify_btc_with_jev(
                state={"ticker": BTC_TICKER, "price": 95000.0},
                api_key="test-or-key",
            )
        assert result["action"] == action_name
        assert result["conviction"] == 81
        assert f"81% {action_name}" in result["thought"]


@pytest.mark.asyncio
async def test_classify_btc_with_jev_defaults_to_hold_without_api_key():
    with patch("trading.live_btc_agent.OPENROUTER_API_KEY", ""):
        result = await classify_btc_with_jev(state={"ticker": BTC_TICKER}, api_key="")

    assert result["action"] == "HOLD"
    assert result["conviction"] == 50


@pytest.mark.asyncio
async def test_execute_live_btc_step_runs_auto_go_and_jev_dual_portfolios():
    bars = [
        {
            "time": f"2026-12-26T03:{m:02d}:00+00:00",
            "open": 49400.0 + m,
            "high": 49450.0 + m,
            "low": 49390.0 + m,
            "close": 49420.0 + m,
            "volume": 0.5,
        }
        for m in range(20)
    ]
    feeling_inserts: list[dict] = []

    mock_sb = MagicMock()

    def _table_router(name: str):
        tbl = MagicMock()
        if name == "market_feeling":

            def _capture(row: dict):
                feeling_inserts.append(row)
                res = MagicMock()
                res.execute.return_value = MagicMock(data=[row])
                return res

            tbl.insert.side_effect = _capture
        return tbl

    mock_sb.table.side_effect = _table_router

    portfolio_calls: list[dict] = []

    async def _fake_exec_turn(**kwargs):
        portfolio_calls.append(kwargs)
        return {
            "status": "EXECUTED" if kwargs["action"] != "HOLD" else "NO_OP",
            "owner_id": kwargs["owner_id"],
            "signal": kwargs["action"],
            "shares": 0.04 if kwargs["action"] == "BUY" else 0.0,
            "price": kwargs["current_price"],
            "cash_balance": 8000.0,
            "total_equity": 10000.0,
            "position_shares": 0.04 if kwargs["action"] == "BUY" else 0.0,
            "position_cost_basis": kwargs["current_price"],
            "position_market_value": 2000.0,
            "unrealized_pnl": 0.0,
            "realized_pnl": 0.0,
            "order_id": f"ord-{kwargs['owner_id']}",
            "alpaca_status": "SUBMITTED",
            "trade_id": f"trd-{kwargs['owner_id']}",
        }

    with (
        patch("trading.live_btc_agent.fetch_crypto_intraday_bars", new_callable=AsyncMock, return_value=bars),
        patch("trading.live_btc_agent.aggregate_crypto_news", new_callable=AsyncMock, return_value=[]),
        patch("trading.live_btc_agent.persist_intraday_news", new_callable=AsyncMock),
        patch("trading.live_btc_agent.recent_community_claims", new_callable=AsyncMock, return_value=[]),
        patch("trading.live_btc_agent.retrieve_read_only_market_data", new_callable=AsyncMock, return_value={}),
        patch("trading.live_btc_agent.format_read_only_grounding", return_value=""),
        patch(
            "trading.live_btc_agent.get_or_create_live_trader_portfolio",
            side_effect=lambda _sb, owner_id: {"id": f"pid-{owner_id}", "owner_id": owner_id, "cash_balance": 10000.0},
        ),
        patch(
            "trading.live_btc_agent.get_live_trader_position",
            return_value={"quantity": 0.0, "average_cost_basis": 0.0},
        ),
        patch(
            "trading.live_btc_agent.query_multi_tier_llm_raw",
            new_callable=AsyncMock,
            return_value={
                "content": json.dumps(
                    {
                        "action": "BUY",
                        "conviction": 78,
                        "thought": "BTC reclaiming VWAP on steady bid.",
                        "allocation_pct": 20,
                        "memories_consulted": [],
                    }
                ),
                "reasoning": "Tape rising cleanly.",
                "reasoning_tokens": 42,
            },
        ) as llm_mock,
        patch(
            "trading.live_btc_agent.classify_btc_with_jev",
            new_callable=AsyncMock,
            return_value={
                "action": "HOLD",
                "conviction": 61,
                "probabilities": {"BUY": 0.31, "HOLD": 0.61, "SELL": 0.08},
                "thought": "Jev BTC/USD classification: HOLD (61% HOLD / 31% BUY / 8% SELL).",
            },
        ),
        patch("trading.live_btc_agent.execute_intraday_portfolio_turn", side_effect=_fake_exec_turn),
    ):
        result = await execute_live_btc_step(
            alpaca_crypto_client=MagicMock(),
            alpaca_broker=MagicMock(),
            sb_client=mock_sb,
        )

    assert result["ticker"] == BTC_TICKER
    assert result["action"] == "BUY"
    assert result["jev_stance"]["action"] == "HOLD"
    assert {c["owner_id"] for c in portfolio_calls} == {"live-btc-trader", "live-btc-jev"}
    assert all(c["is_market_open"] is True and c["fractional"] is True for c in portfolio_calls)
    assert len(feeling_inserts) == 2
    assert {row["owner_id"] for row in feeling_inserts} == {"live-btc-trader", "live-btc-jev"}
    assert all(row["ticker"] == BTC_TICKER for row in feeling_inserts)
    llm_mock.assert_awaited_once()
    assert llm_mock.await_args.kwargs["model"] == "auto"
    auto_feeling = next(row for row in feeling_inserts if row["owner_id"] == "live-btc-trader")
    assert auto_feeling["model_used"] == "auto"


@pytest.mark.asyncio
async def test_sse_stream_isolates_btc_and_spy_channels():
    broadcaster = TapeBroadcaster()
    broadcaster.publish_bars(
        [{"time": "2026-12-26T03:00:00Z", "open": 580.0, "high": 581.0, "low": 579.0, "close": 580.5, "volume": 100.0}],
        ticker="SPY",
    )
    broadcaster.publish_bars(
        [
            {
                "time": "2026-12-26T03:00:00Z",
                "open": 49500.0,
                "high": 49550.0,
                "low": 49480.0,
                "close": 49520.0,
                "volume": 0.4,
            }
        ],
        ticker="BTC/USD",
    )

    server, port = await start_tape_server(broadcaster, host="127.0.0.1", port=0)
    try:
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(b"GET /api/tape/stream?ticker=BTC/USD HTTP/1.1\r\nHost: localhost\r\n\r\n")
        await writer.drain()
        raw = await asyncio.wait_for(reader.read(4096), timeout=2.0)
        text = raw.decode("utf-8", errors="replace")
        assert "event: snapshot" in text
        assert "49520.0" in text
        assert "580.5" not in text
        writer.close()
        await writer.wait_closed()
    finally:
        server.close()
        await server.wait_closed()


@pytest.mark.asyncio
async def test_execute_live_btc_step_loads_active_prompt_and_jev_criteria():
    bars = [
        {
            "time": f"2026-12-26T03:{m:02d}:00+00:00",
            "open": 49400.0 + m,
            "high": 49450.0 + m,
            "low": 49390.0 + m,
            "close": 49420.0 + m,
            "volume": 0.5,
        }
        for m in range(20)
    ]
    mock_sb = MagicMock()
    mock_sb.table.return_value.insert.return_value.execute.return_value = MagicMock(data=[{"id": "1"}])
    captured_sys: list[str] = []
    captured_criteria: list[dict | None] = []
    custom_criteria = {"BUY": "CUSTOM_BUY", "SELL": "CUSTOM_SELL", "HOLD": "CUSTOM_HOLD"}

    async def _capture_llm(messages, **kwargs):
        captured_sys.append(messages[0]["content"])
        return {"content": json.dumps({"action": "HOLD", "conviction": 50, "thought": "Checked."})}

    async def _capture_jev(state, **kwargs):
        captured_criteria.append(kwargs.get("criteria"))
        return {"action": "HOLD", "conviction": 60, "probabilities": {"HOLD": 0.6}, "thought": "Hold."}

    with (
        patch("trading.live_btc_agent.fetch_crypto_intraday_bars", new_callable=AsyncMock, return_value=bars),
        patch("trading.live_btc_agent.aggregate_crypto_news", new_callable=AsyncMock, return_value=[]),
        patch("trading.live_btc_agent.recent_community_claims", new_callable=AsyncMock, return_value=[]),
        patch("trading.live_btc_agent.retrieve_read_only_market_data", new_callable=AsyncMock, return_value={}),
        patch(
            "trading.live_btc_agent.get_live_btc_system_prompt_with_tag",
            return_value=("ACTIVE_BTC_MUTATION_MARKER", "btc-mut-marker"),
        ),
        patch(
            "trading.live_btc_agent.get_live_btc_jev_criteria_with_tag",
            return_value=(custom_criteria, "jev-mut-marker"),
        ),
        patch("trading.live_btc_agent.query_multi_tier_llm_raw", side_effect=_capture_llm),
        patch("trading.live_btc_agent.classify_btc_with_jev", side_effect=_capture_jev),
        patch(
            "trading.live_btc_agent.execute_intraday_portfolio_turn",
            new_callable=AsyncMock,
            return_value={"status": "NO_OP", "order_id": None, "alpaca_status": None},
        ),
    ):
        await execute_live_btc_step(alpaca_crypto_client=MagicMock(), alpaca_broker=MagicMock(), sb_client=mock_sb)

    assert captured_sys == ["ACTIVE_BTC_MUTATION_MARKER"]
    assert captured_criteria == [custom_criteria]


@pytest.mark.asyncio
async def test_execute_live_btc_step_stamps_prompt_variant_tags():
    from trading.live_prompt_store import (
        LIVE_BTC_HEADER,
        LIVE_BTC_PROMPT_NAME,
        build_live_trader_system_prompt,
        clear_live_prompt_cache,
        format_jev_btc_criteria,
    )

    clear_live_prompt_cache()
    bars = [
        {
            "time": f"2026-12-26T03:{m:02d}:00+00:00",
            "open": 49400.0 + m,
            "high": 49450.0 + m,
            "low": 49390.0 + m,
            "close": 49420.0 + m,
            "volume": 0.5,
        }
        for m in range(20)
    ]
    inserted: list[dict] = []
    captured_sys: list[str] = []
    captured_criteria: list[dict | None] = []
    btc_prompt_row = {
        "prompt_content": build_live_trader_system_prompt(LIVE_BTC_HEADER, "End-to-end BTC strategy."),
        "variant_tag": "btc-tag-e2e",
    }
    jev_criteria_row = {
        "prompt_content": format_jev_btc_criteria(
            {"BUY": "E2E BUY", "SELL": "E2E SELL", "SHORT": "E2E SHORT", "COVER": "E2E COVER", "HOLD": "E2E HOLD"}
        ),
        "variant_tag": "jev-tag-e2e",
    }
    mock_sb = MagicMock()

    def _table_router(name: str):
        tbl = MagicMock()
        if name == "prompt_experiments":
            filters: dict[str, object] = {}
            q = MagicMock()

            def _eq(col, val):
                filters[col] = val
                return q

            q.eq.side_effect = _eq
            q.order.return_value = q
            q.limit.return_value = q
            q.execute.side_effect = lambda: MagicMock(
                data=[btc_prompt_row if filters.get("prompt_name") == LIVE_BTC_PROMPT_NAME else jev_criteria_row]
            )
            tbl.select.return_value = q
            return tbl
        if name == "market_feeling":

            def _capture_insert(row: dict):
                inserted.append(row)
                exec_mock = MagicMock()
                exec_mock.execute.return_value = MagicMock(data=[row])
                return exec_mock

            tbl.insert.side_effect = _capture_insert
            return tbl
        tbl.select.return_value.eq.return_value.execute.return_value = MagicMock(data=[])
        return tbl

    mock_sb.table.side_effect = _table_router

    async def _capture_llm(messages, **_kwargs):
        captured_sys.append(messages[0]["content"])
        return {"content": json.dumps({"action": "HOLD", "conviction": 55, "thought": "Steady."})}

    async def _capture_jev(_state, **kwargs):
        captured_criteria.append(kwargs.get("criteria"))
        return {"action": "HOLD", "conviction": 60, "probabilities": {"HOLD": 0.6}, "thought": "Hold."}

    with (
        patch("trading.live_btc_agent.fetch_crypto_intraday_bars", new_callable=AsyncMock, return_value=bars),
        patch("trading.live_btc_agent.aggregate_crypto_news", new_callable=AsyncMock, return_value=[]),
        patch("trading.live_btc_agent.recent_community_claims", new_callable=AsyncMock, return_value=[]),
        patch("trading.live_btc_agent.retrieve_read_only_market_data", new_callable=AsyncMock, return_value={}),
        patch("trading.live_btc_agent.query_multi_tier_llm_raw", side_effect=_capture_llm),
        patch("trading.live_btc_agent.classify_btc_with_jev", side_effect=_capture_jev),
        patch(
            "trading.live_btc_agent.execute_intraday_portfolio_turn",
            new_callable=AsyncMock,
            return_value={"status": "NO_OP", "order_id": None, "alpaca_status": None},
        ),
    ):
        res = await execute_live_btc_step(
            alpaca_crypto_client=MagicMock(), alpaca_broker=MagicMock(), sb_client=mock_sb
        )

    clear_live_prompt_cache()
    assert "End-to-end BTC strategy." in captured_sys[0]
    assert captured_criteria == [
        {"BUY": "E2E BUY", "SELL": "E2E SELL", "SHORT": "E2E SHORT", "COVER": "E2E COVER", "HOLD": "E2E HOLD"}
    ]
    assert res["prompt_variant_tag"] == "btc-tag-e2e"
    by_owner = {r["owner_id"]: r for r in inserted}
    assert by_owner["live-btc-trader"]["trades_summary"]["prompt_variant_tag"] == "btc-tag-e2e"
    assert by_owner["live-btc-trader"]["trades_summary"]["jev_stance"]["prompt_variant_tag"] == "jev-tag-e2e"
    assert by_owner["live-btc-jev"]["trades_summary"]["prompt_variant_tag"] == "jev-tag-e2e"


@pytest.mark.asyncio
async def test_execute_live_btc_step_passes_vetted_enriched_news_to_auto_and_jev():
    bars = [
        {
            "time": f"2026-12-26T03:{m:02d}:00+00:00",
            "open": 49400.0 + m,
            "high": 49450.0 + m,
            "low": 49390.0 + m,
            "close": 49420.0 + m,
            "volume": 0.5,
        }
        for m in range(20)
    ]
    mock_sb = MagicMock()
    mock_sb.table.return_value.insert.return_value.execute.return_value = MagicMock(data=[{"id": "1"}])
    captured_user: list[str] = []
    captured_jev_states: list[dict] = []

    raw_items = [{"source": "Wire", "headline": "Unvetted BTC spam", "summary": "Should not appear"}]
    vetted_items = [
        {
            "source": "Polygon",
            "headline": "Spot BTC ETF sees $800M inflow",
            "summary": "BlackRock led net creations on Thursday.",
        }
    ]

    async def _capture_llm(messages, **_kwargs):
        captured_user.append(messages[1]["content"])
        return {"content": json.dumps({"action": "HOLD", "conviction": 55, "thought": "Checked news."})}

    async def _capture_jev(state, **_kwargs):
        captured_jev_states.append(state)
        return {"action": "HOLD", "conviction": 60, "probabilities": {"HOLD": 0.6}, "thought": "Hold."}

    with (
        patch("trading.live_btc_agent.fetch_crypto_intraday_bars", new_callable=AsyncMock, return_value=bars),
        patch("trading.live_btc_agent.aggregate_crypto_news", new_callable=AsyncMock, return_value=raw_items),
        patch("trading.live_btc_agent.persist_intraday_news", new_callable=AsyncMock, return_value=1),
        patch(
            "trading.live_btc_agent.load_vetted_intraday_news", new=AsyncMock(return_value=vetted_items)
        ) as mock_load,
        patch("trading.live_btc_agent.recent_community_claims", new_callable=AsyncMock, return_value=[]),
        patch("trading.live_btc_agent.retrieve_read_only_market_data", new_callable=AsyncMock, return_value={}),
        patch("trading.live_btc_agent.query_multi_tier_llm_raw", side_effect=_capture_llm),
        patch("trading.live_btc_agent.classify_btc_with_jev", side_effect=_capture_jev),
        patch(
            "trading.live_btc_agent.execute_intraday_portfolio_turn",
            new_callable=AsyncMock,
            return_value={"status": "NO_OP", "order_id": None, "alpaca_status": None},
        ),
    ):
        await execute_live_btc_step(alpaca_crypto_client=MagicMock(), alpaca_broker=MagicMock(), sb_client=mock_sb)

    mock_load.assert_awaited_once_with(sb_client=mock_sb, ticker=BTC_TICKER, limit=5, http_client=None)

    expected_line = "[Polygon] Spot BTC ETF sees $800M inflow — BlackRock led net creations on Thursday."
    assert "Unvetted BTC spam" not in captured_user[0]
    assert f"- {expected_line}" in captured_user[0]
    assert captured_jev_states[0]["headlines"] == [expected_line]
