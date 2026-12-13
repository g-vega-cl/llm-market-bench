"""Tests for vetted, deduplicated intraday news persistence."""

from unittest.mock import MagicMock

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
