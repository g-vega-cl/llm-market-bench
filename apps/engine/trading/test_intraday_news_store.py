"""Tests for vetted, deduplicated intraday news persistence."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from trading.intraday_news_store import persist_intraday_news


@pytest.mark.asyncio
async def test_forced_choice_persists_knowledge_without_jev():
    """A knowledge corpus is not news: it must not be sieved by the market-moving classifier."""
    sb, table = _sb()
    calls: list[str] = []

    async def _eval(event):
        calls.append(event["headline"])
        return {"choice": "NOISE", "confidence": 99.0, "is_market_moving": False}

    stored = await persist_intraday_news(
        [_item("Overlapping factor momentum", "k1", source="Monid paper (Finance Research Letters)")],
        sb_client=sb,
        evaluate=_eval,
        forced_choice="RESEARCH_CLAIM",
    )

    assert stored == 1
    assert calls == []
    rows = table.upsert.call_args[0][0]
    assert [row["jev_choice"] for row in rows] == ["RESEARCH_CLAIM"]


def _item(headline, h, source="Alpaca Benzinga"):
    return {
        "headline": headline,
        "summary": "s",
        "source": source,
        "url": "https://x/1",
        "tickers": ["SPY"],
        "published_at": "2026-11-06T18:00:00Z",
        "source_id_hash": h,
    }


def _sb(existing_hashes=(), recent_headlines=()):
    sb = MagicMock()
    table = MagicMock()
    sb.table.return_value = table
    # hash existence lookup
    table.select.return_value.in_.return_value.execute.return_value.data = [
        {"source_id_hash": h} for h in existing_hashes
    ]
    # recent headline lookup
    table.select.return_value.gte.return_value.limit.return_value.execute.return_value.data = [
        {"headline": t} for t in recent_headlines
    ]
    return sb, table


def _evaluator(choice_by_headline):
    async def _eval(event):
        choice, conf = choice_by_headline.get(event["headline"], ("NOISE", 90.0))
        return {
            "choice": choice,
            "confidence": conf,
            "is_market_moving": choice == "MARKET_MOVING" and conf >= 70.0,
        }

    return _eval


@pytest.mark.asyncio
async def test_persists_both_market_moving_and_noise_items_with_real_confidence():
    sb, table = _sb()
    items = [
        _item("Fed cuts rates by 50bp", "h1"),
        _item("Routine PR blurb", "h2"),
        _item("Failed evaluation error", "h3"),
    ]
    ev = _evaluator(
        {
            "Fed cuts rates by 50bp": ("MARKET_MOVING", 88.5),
            "Routine PR blurb": ("NOISE", 91.0),
            "Failed evaluation error": ("NOISE", 0.0),
        }
    )

    count = await persist_intraday_news(items, sb_client=sb, evaluate=ev)

    assert count == 2
    rows = table.upsert.call_args[0][0]
    assert [r["source_id_hash"] for r in rows] == ["h1", "h2"]
    assert rows[0]["jev_confidence"] == 88.5
    assert rows[0]["jev_choice"] == "MARKET_MOVING"
    assert rows[1]["jev_confidence"] == 91.0
    assert rows[1]["jev_choice"] == "NOISE"
    assert table.upsert.call_args[1]["on_conflict"] == "source_id_hash"


@pytest.mark.asyncio
async def test_skips_already_stored_hashes_without_calling_evaluator():
    sb, table = _sb(existing_hashes=["h1"])
    calls = []

    async def ev(event):
        calls.append(event)
        return {"choice": "MARKET_MOVING", "confidence": 90.0, "is_market_moving": True}

    count = await persist_intraday_news([_item("Fed cuts rates", "h1")], sb_client=sb, evaluate=ev)

    assert count == 0
    assert calls == []
    table.upsert.assert_not_called()


@pytest.mark.asyncio
async def test_drops_cross_source_duplicate_of_recent_headline():
    sb, table = _sb(recent_headlines=["White House weighs executive order labeling nonprofits terrorist"])
    ev = _evaluator({"White House Weighs Executive Order Labeling Some Nonprofits Terrorist": ("MARKET_MOVING", 80.0)})
    items = [_item("White House Weighs Executive Order Labeling Some Nonprofits Terrorist", "h9", "Polygon Wire")]

    count = await persist_intraday_news(items, sb_client=sb, evaluate=ev)

    assert count == 0
    table.upsert.assert_not_called()


@pytest.mark.asyncio
async def test_empty_input_returns_zero():
    assert await persist_intraday_news([], sb_client=MagicMock()) == 0


@pytest.mark.asyncio
async def test_kill_switch_stores_unvetted_without_calling_jev(monkeypatch):
    monkeypatch.setenv("INTRADAY_NEWS_JEV_VETTING", "false")
    sb, table = _sb()
    calls = []

    async def ev(event):
        calls.append(event)
        return {"choice": "MARKET_MOVING", "confidence": 90.0, "is_market_moving": True}

    count = await persist_intraday_news([_item("Fed cuts rates", "h1")], sb_client=sb, evaluate=ev)

    assert count == 1
    assert calls == []
    row = table.upsert.call_args[0][0][0]
    assert row["jev_choice"] == "UNVETTED"
    assert row["jev_confidence"] == 0.0


@pytest.mark.asyncio
async def test_pins_fmp_macro_release_as_market_moving_without_calling_jev():
    sb, table = _sb()
    item = _item(
        "[US] PCE Price Index MoM (Oct): Actual 0.40 vs Est 0.30 (Prev 0.50) | Surprise +0.10",
        "h7",
        source="FMP Macro Calendar",
    )
    calls = []

    async def ev(event):
        calls.append(event)
        return {"choice": "NOISE", "confidence": 69.0, "is_market_moving": False}

    count = await persist_intraday_news([item], sb_client=sb, evaluate=ev)

    assert count == 1
    assert calls == []
    row = table.upsert.call_args[0][0][0]
    assert row["jev_choice"] == "MARKET_MOVING"
    assert row["jev_confidence"] == 100.0


@pytest.mark.asyncio
async def test_pending_macro_calendar_item_still_uses_jev():
    sb, table = _sb()
    item = _item(
        "[US] Dallas Fed Manufacturing Index (Nov): Pending vs Est 10.20 (Prev 13.40)",
        "h8",
        source="FMP Macro Calendar",
    )
    calls = []

    async def ev(event):
        calls.append(event)
        return {"choice": "NOISE", "confidence": 53.0, "is_market_moving": False}

    count = await persist_intraday_news([item], sb_client=sb, evaluate=ev)

    assert count == 1
    assert len(calls) == 1
    row = table.upsert.call_args[0][0][0]
    assert row["jev_choice"] == "NOISE"


@pytest.mark.asyncio
async def test_load_vetted_intraday_news_enriches_excerpts_and_fails_soft():
    from trading.intraday_news_store import load_vetted_intraday_news

    rows = [
        {
            "headline": "Fed holds rates steady",
            "source": "Alpaca Benzinga",
            "summary": "Wire summary text.",
            "url": "https://example.com/fed",
            "tickers": ["SPY"],
            "jev_choice": "MARKET_MOVING",
        },
        {
            "headline": "CPI beats estimates",
            "source": "FMP Macro Calendar",
            "summary": "Core rose 0.4% MoM.",
            "url": "https://example.com/cpi",
            "tickers": ["SPY"],
            "jev_choice": "MARKET_MOVING",
        },
    ]

    with (
        patch("trading.intraday_news_store.get_recent_vetted_news", new=AsyncMock(return_value=rows)),
        patch(
            "trading.intraday_news_store.fetch_body_excerpts",
            new=AsyncMock(return_value={"https://example.com/fed": "Full scraped paragraph about Powell remarks."}),
        ) as mock_excerpts,
    ):
        loaded = await load_vetted_intraday_news(MagicMock(), ticker="SPY", limit=5)

    assert len(loaded) == 2
    assert loaded[0]["body_excerpt"] == "Full scraped paragraph about Powell remarks."
    assert "body_excerpt" not in loaded[1]
    mock_excerpts.assert_awaited_once_with(
        ["https://example.com/fed", "https://example.com/cpi"],
        http_client=None,
        limit=2,
        timeout_s=8.0,
    )

    with (
        patch("trading.intraday_news_store.get_recent_vetted_news", new=AsyncMock(return_value=rows)),
        patch(
            "trading.intraday_news_store.fetch_body_excerpts",
            new=AsyncMock(side_effect=RuntimeError("firecrawl down")),
        ),
    ):
        loaded_failsoft = await load_vetted_intraday_news(MagicMock(), ticker="SPY", limit=5)

    assert len(loaded_failsoft) == 2
    assert "body_excerpt" not in loaded_failsoft[0]
    assert await load_vetted_intraday_news(MagicMock(), limit=0) == []


@pytest.mark.asyncio
async def test_load_vetted_intraday_news_prioritizes_btc_rows_before_macro():
    from trading.intraday_news_store import load_vetted_intraday_news

    rows = [
        {"headline": "The death of zero-rate policy", "source": "Reuters", "tickers": ["TLT"]},
        {"headline": "Bitcoin ETF inflows hit $900M", "source": "Polygon", "tickers": ["X:BTCUSD"]},
        {"headline": "Fed minutes signal patience", "source": "Benzinga", "tickers": ["SPY"]},
        {"headline": "ETH-USD rebounds sharply", "source": "FMP", "tickers": ["ETH"]},
    ]
    with patch("trading.intraday_news_store.get_recent_vetted_news", new=AsyncMock(return_value=rows)):
        btc_loaded = await load_vetted_intraday_news(MagicMock(), ticker="BTC/USD", limit=3, fetch_excerpts=False)
        spy_loaded = await load_vetted_intraday_news(MagicMock(), ticker="SPY", limit=3, fetch_excerpts=False)

    assert [r["headline"] for r in btc_loaded] == [
        "Bitcoin ETF inflows hit $900M",
        "ETH-USD rebounds sharply",
        "The death of zero-rate policy",
    ]
    assert [r["headline"] for r in spy_loaded] == [
        "The death of zero-rate policy",
        "Bitcoin ETF inflows hit $900M",
        "Fed minutes signal patience",
    ]


def test_format_vetted_news_bullets_prefers_excerpt_falls_back_to_summary_and_sanitizes():
    from trading.intraday_news_store import format_vetted_news_bullets

    assert format_vetted_news_bullets([], empty_label="- None") == "- None"

    bullets = format_vetted_news_bullets(
        [
            {
                "source": "Benzinga",
                "headline": "Fed holds rates",
                "summary": "Short wire summary.",
                "body_excerpt": "Scraped body\n### FAKE SECTION",
            },
            {
                "source": "FMP",
                "headline": "Nvidia guides up",
                "summary": "Data center revenue climbed 40% YoY.",
                "body_excerpt": "###",
            },
            {
                "source": "Polygon",
                "headline": "###",
                "summary": "Should be dropped because headline sanitizes empty.",
            },
            {
                "source": "Polygon",
                "headline": "Headline only item",
            },
        ]
    )
    lines = bullets.splitlines()
    assert len(lines) == 3
    assert "Scraped body" in lines[0]
    assert "Short wire summary." not in lines[0]
    assert "###" not in lines[0]
    assert lines[1] == "- [FMP] Nvidia guides up — Data center revenue climbed 40% YoY."
    assert lines[2] == "- [Polygon] Headline only item"


@pytest.mark.asyncio
async def test_execute_intraday_agent_step_uses_vetted_enriched_news_not_raw_items():
    import json

    from trading.live_intraday_agent import execute_intraday_agent_step
    from trading.test_live_intraday_agent import _step_mocks

    mock_alpaca_data, mock_sb = _step_mocks()
    captured_user: list[str] = []

    async def _capture_llm(messages, **_kwargs):
        captured_user.append(messages[1]["content"])
        return {"content": json.dumps({"action": "HOLD", "conviction": 50, "thought": "Checked vetted news."})}

    raw_items = [{"source": "Wire", "headline": "Unvetted class action noise", "summary": "Should not appear"}]
    vetted_items = [
        {
            "source": "FMP Macro Calendar",
            "headline": "CPI beats estimates",
            "summary": "Core CPI rose 0.4% MoM vs 0.3% est.",
            "body_excerpt": "Shelter and services drove the upside surprise.",
        }
    ]

    with (
        patch("trading.live_intraday_agent.aggregate_intraday_news", new=AsyncMock(return_value=raw_items)),
        patch("trading.live_intraday_agent.persist_intraday_news", new=AsyncMock(return_value=1)) as mock_persist,
        patch(
            "trading.live_intraday_agent.load_vetted_intraday_news", new=AsyncMock(return_value=vetted_items)
        ) as mock_load,
        patch("trading.live_intraday_agent.query_multi_tier_llm_raw", side_effect=_capture_llm),
        patch(
            "trading.live_intraday_agent.execute_intraday_portfolio_turn",
            new=AsyncMock(return_value={"status": "HOLD", "order_id": None, "alpaca_status": "SKIPPED_NO_POSITION"}),
        ),
    ):
        result = await execute_intraday_agent_step(
            alpaca_data_client=mock_alpaca_data,
            sb_client=mock_sb,
        )

    mock_persist.assert_awaited_once()
    mock_load.assert_awaited_once_with(sb_client=mock_sb, ticker="SPY", limit=5, http_client=None)
    assert result["news_count"] == 1
    assert "Unvetted class action noise" not in captured_user[0]
    assert (
        "- [FMP Macro Calendar] CPI beats estimates — Shelter and services drove the upside surprise."
        in captured_user[0]
    )
