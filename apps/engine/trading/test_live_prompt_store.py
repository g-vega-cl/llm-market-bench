"""Hermetic unit tests for runtime live-trader prompt store and caching."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from trading.intraday_tape import STALE_TAPE_SYSTEM_RULE
from trading.live_prompt_store import (
    JEV_BTC_DEFAULT_CRITERIA,
    LIVE_BTC_DEFAULT_MUTABLE,
    LIVE_BTC_HEADER,
    LIVE_BTC_JEV_PROMPT_NAME,
    LIVE_BTC_JEV_TRACK_ID,
    LIVE_BTC_PROMPT_NAME,
    LIVE_BTC_TRACK_ID,
    LIVE_SPY_DEFAULT_MUTABLE,
    LIVE_SPY_HEADER,
    LIVE_SPY_PROMPT_NAME,
    LIVE_SPY_TRACK_ID,
    LIVE_TRADER_JSON_FOOTER,
    build_live_trader_system_prompt,
    clear_live_prompt_cache,
    format_jev_btc_criteria,
    get_live_btc_jev_criteria,
    get_live_btc_jev_criteria_with_tag,
    get_live_btc_system_prompt,
    get_live_btc_system_prompt_with_tag,
    get_live_spy_system_prompt,
    get_live_spy_system_prompt_with_tag,
    parse_jev_btc_criteria,
    split_live_trader_prompt,
)


def _mock_sb_prompt_experiments(rows=None, error: Exception | None = None) -> MagicMock:
    sb = MagicMock()
    query = sb.table.return_value.select.return_value
    query.eq.return_value = query
    query.order.return_value = query
    query.limit.return_value = query
    if error is not None:
        query.execute.side_effect = error
    else:
        query.execute.return_value = MagicMock(data=rows if rows is not None else [])
    return sb


@pytest.fixture(autouse=True)
def _reset_cache():
    clear_live_prompt_cache()
    yield
    clear_live_prompt_cache()


def test_default_spy_prompt_matches_exact_legacy_text():
    prompt_live = build_live_trader_system_prompt(LIVE_SPY_HEADER, LIVE_SPY_DEFAULT_MUTABLE, include_stale_rule=False)
    assert prompt_live == (
        "You are an autonomous intraday quantitative trader managing a paper portfolio in SPY.\n"
        "Analyze the technical tape, news catalysts, past memories, and read-only market data to form your stance.\n"
        "Respond ONLY with valid JSON strictly matching this schema:\n"
        "{\n"
        '  "action": "BUY" | "SELL" | "SHORT" | "COVER" | "HOLD",\n'
        '  "conviction": 0-100,\n'
        '  "thought": "2-3 concise sentences detailing your quantitative rationale.",\n'
        '  "allocation_pct": integer 0-25,\n'
        '  "memories_consulted": ["mem_id_1"]\n'
        "}"
    )

    prompt_stale = build_live_trader_system_prompt(LIVE_SPY_HEADER, LIVE_SPY_DEFAULT_MUTABLE, include_stale_rule=True)
    assert STALE_TAPE_SYSTEM_RULE in prompt_stale
    assert prompt_stale.endswith(LIVE_TRADER_JSON_FOOTER)


def test_split_live_trader_prompt_isolates_mutable_section_and_strips_schema():
    full = build_live_trader_system_prompt(
        LIVE_BTC_HEADER,
        "Prefer trend continuation only when volume confirms VWAP reclaim.",
        include_stale_rule=True,
    )
    header, mutable, footer = split_live_trader_prompt(
        full, header=LIVE_BTC_HEADER, default_mutable=LIVE_BTC_DEFAULT_MUTABLE
    )
    assert header == LIVE_BTC_HEADER
    assert mutable == "Prefer trend continuation only when volume confirms VWAP reclaim."
    assert footer == LIVE_TRADER_JSON_FOOTER
    assert STALE_TAPE_SYSTEM_RULE not in mutable
    assert "Respond ONLY with valid JSON" not in mutable

    # Empty input falls back to default mutable text
    _, fallback_mutable, _ = split_live_trader_prompt(
        "", header=LIVE_SPY_HEADER, default_mutable=LIVE_SPY_DEFAULT_MUTABLE
    )
    assert fallback_mutable == LIVE_SPY_DEFAULT_MUTABLE


def test_jev_btc_criteria_roundtrip_and_invalid_json_fallback():
    custom = {
        "BUY": "Reclaim VWAP with RSI below 65 and positive ETF flow headline.",
        "SELL": "Break below EMA-20 on expanding volume while holding BTC.",
        "SHORT": "Decisive breakdown below VWAP and EMA-20 on heavy sell flow.",
        "COVER": "Reclaim EMA-20 or hit profit target while short BTC.",
        "HOLD": "Sideways range within 0.3% of VWAP.",
    }
    encoded = format_jev_btc_criteria(custom)
    assert json.loads(encoded) == custom
    assert parse_jev_btc_criteria(encoded) == custom

    # Partial or corrupt JSON falls back cleanly to defaults per missing key (including legacy 3-key rows)
    assert parse_jev_btc_criteria("not json") == JEV_BTC_DEFAULT_CRITERIA
    partial = parse_jev_btc_criteria(json.dumps({"BUY": "Custom buy"}))
    assert partial["BUY"] == "Custom buy"
    assert partial["SELL"] == JEV_BTC_DEFAULT_CRITERIA["SELL"]
    assert partial["SHORT"] == JEV_BTC_DEFAULT_CRITERIA["SHORT"]
    assert partial["COVER"] == JEV_BTC_DEFAULT_CRITERIA["COVER"]
    assert partial["HOLD"] == JEV_BTC_DEFAULT_CRITERIA["HOLD"]


def test_get_live_spy_prompt_loads_active_variant_and_uses_ttl_cache():
    mutated = build_live_trader_system_prompt(
        LIVE_SPY_HEADER,
        "Require VWAP + EMA-20 alignment before buying SPY dips.",
    )
    sb = _mock_sb_prompt_experiments(rows=[{"prompt_content": mutated}])

    first = get_live_spy_system_prompt(sb, include_stale_rule=True)
    second = get_live_spy_system_prompt(sb, include_stale_rule=False)

    assert "Require VWAP + EMA-20 alignment" in first
    assert STALE_TAPE_SYSTEM_RULE in first
    assert "Require VWAP + EMA-20 alignment" in second
    assert STALE_TAPE_SYSTEM_RULE not in second
    assert second.endswith(LIVE_TRADER_JSON_FOOTER)
    # Cached on second read
    assert sb.table.call_count == 1
    assert sb.table.call_args[0][0] == "prompt_experiments"
    eq_calls = [c.args for c in sb.table.return_value.select.return_value.eq.call_args_list]
    assert eq_calls == [
        ("status", "active"),
        ("prompt_name", LIVE_SPY_PROMPT_NAME),
        ("track_id", LIVE_SPY_TRACK_ID),
        ("is_backtest", False),
    ]

    # Clearing cache forces a fresh DB read
    clear_live_prompt_cache()
    get_live_spy_system_prompt(sb)
    assert sb.table.call_count == 2


def test_get_live_btc_prompts_fail_soft_on_missing_rows_or_db_error():
    sb_empty = _mock_sb_prompt_experiments(rows=[])
    assert get_live_btc_system_prompt(sb_empty) == build_live_trader_system_prompt(
        LIVE_BTC_HEADER, LIVE_BTC_DEFAULT_MUTABLE
    )
    assert get_live_btc_jev_criteria(sb_empty) == JEV_BTC_DEFAULT_CRITERIA

    clear_live_prompt_cache()
    sb_err = _mock_sb_prompt_experiments(error=RuntimeError("db down"))
    assert get_live_btc_system_prompt(sb_err) == build_live_trader_system_prompt(
        LIVE_BTC_HEADER, LIVE_BTC_DEFAULT_MUTABLE
    )
    assert get_live_btc_jev_criteria(sb_err) == JEV_BTC_DEFAULT_CRITERIA
    # Error must not poison cache for the next turn
    sb_ok = _mock_sb_prompt_experiments(
        rows=[
            {
                "prompt_content": format_jev_btc_criteria(
                    {"BUY": "B", "SELL": "S", "SHORT": "SH", "COVER": "CV", "HOLD": "H"}
                )
            }
        ]
    )
    assert get_live_btc_jev_criteria(sb_ok) == {"BUY": "B", "SELL": "S", "SHORT": "SH", "COVER": "CV", "HOLD": "H"}


def test_track_constants_are_distinct():
    assert len({LIVE_SPY_PROMPT_NAME, LIVE_BTC_PROMPT_NAME, LIVE_BTC_JEV_PROMPT_NAME}) == 3
    assert len({LIVE_SPY_TRACK_ID, LIVE_BTC_TRACK_ID, LIVE_BTC_JEV_TRACK_ID}) == 3


def test_atomic_prompt_with_tag_returns_both_in_single_query_and_none_on_fallback():
    mutated = build_live_trader_system_prompt(LIVE_SPY_HEADER, "Trade VWAP breakouts with volume.")
    sb = _mock_sb_prompt_experiments(rows=[{"prompt_content": mutated, "variant_tag": "live-spy-20261227-abc123"}])

    prompt, tag = get_live_spy_system_prompt_with_tag(sb)
    assert "Trade VWAP breakouts with volume." in prompt
    assert tag == "live-spy-20261227-abc123"
    assert sb.table.call_count == 1
    assert sb.table.return_value.select.call_args[0][0] == "prompt_content, variant_tag"

    # Second read hits cache and returns both atomically with no extra query
    prompt2, tag2 = get_live_spy_system_prompt_with_tag(sb, include_stale_rule=True)
    assert STALE_TAPE_SYSTEM_RULE in prompt2
    assert tag2 == "live-spy-20261227-abc123"
    assert sb.table.call_count == 1

    clear_live_prompt_cache()
    sb_empty = _mock_sb_prompt_experiments(rows=[])
    btc_prompt, btc_tag = get_live_btc_system_prompt_with_tag(sb_empty)
    assert btc_prompt == build_live_trader_system_prompt(LIVE_BTC_HEADER, LIVE_BTC_DEFAULT_MUTABLE)
    assert btc_tag is None
    jev_criteria, jev_tag = get_live_btc_jev_criteria_with_tag(sb_empty)
    assert jev_criteria == JEV_BTC_DEFAULT_CRITERIA
    assert jev_tag is None

    # Corrupt or non-dict JSON falls back to defaults AND clears variant_tag to None
    for bad_json in ("not json", "[]", "{}"):
        clear_live_prompt_cache()
        sb_bad = _mock_sb_prompt_experiments(
            rows=[{"prompt_content": bad_json, "variant_tag": "live-btc-jev-20261227-bad"}]
        )
        bad_criteria, bad_tag = get_live_btc_jev_criteria_with_tag(sb_bad)
        assert bad_criteria == JEV_BTC_DEFAULT_CRITERIA
        assert bad_tag is None


@pytest.mark.asyncio
async def test_execute_intraday_agent_step_stamps_prompt_variant_tag_end_to_end():
    from trading.live_intraday_agent import execute_intraday_agent_step
    from trading.test_live_intraday_agent import _step_mocks

    mock_alpaca_data, mock_sb = _step_mocks()
    inserted_rows: list[dict] = []
    captured_sys: list[str] = []
    active_prompt = build_live_trader_system_prompt(LIVE_SPY_HEADER, "End-to-end cached SPY rule.")

    def _table_router(name: str):
        tbl = MagicMock()
        if name == "prompt_experiments":
            q = tbl.select.return_value
            q.eq.return_value = q
            q.order.return_value = q
            q.limit.return_value = q
            q.execute.return_value = MagicMock(
                data=[{"prompt_content": active_prompt, "variant_tag": "live-spy-20261227-e2e"}]
            )
            return tbl
        if name == "market_feeling":

            def _capture_insert(row: dict):
                inserted_rows.append(row)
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
        return {"content": json.dumps({"action": "HOLD", "conviction": 55, "thought": "Hold."})}

    with (
        patch("trading.live_intraday_agent.aggregate_intraday_news", new=AsyncMock(return_value=[])),
        patch("trading.live_intraday_agent.query_multi_tier_llm_raw", side_effect=_capture_llm),
        patch(
            "trading.live_intraday_agent.execute_intraday_portfolio_turn",
            new=AsyncMock(return_value={"status": "HOLD", "order_id": None, "alpaca_status": "SKIPPED_NO_POSITION"}),
        ),
    ):
        result = await execute_intraday_agent_step(
            alpaca_data_client=mock_alpaca_data,
            sb_client=mock_sb,
            is_market_open=False,
        )

    assert "End-to-end cached SPY rule." in captured_sys[0]
    assert result["prompt_variant_tag"] == "live-spy-20261227-e2e"
    assert inserted_rows
    assert inserted_rows[-1]["trades_summary"]["prompt_variant_tag"] == "live-spy-20261227-e2e"
