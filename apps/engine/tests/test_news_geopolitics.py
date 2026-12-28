"""Hermetic tests for newsletter cap, geopolitics RSS feeds, and weekly tail risks."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


@pytest.mark.asyncio
async def test_pre_filter_cap_allows_chars_past_3000_but_stops_at_12000():
    from analysis.pre_filter import NewsletterTriageItem, summarize_newsletters

    captured = {}
    content = "A" * 3500 + "EARLY_MARKER" + "B" * 8600 + "LATE_MARKER" + "C" * 500

    async def fake_create(**kwargs):
        captured["messages"] = kwargs["messages"]
        return MagicMock(summaries=[NewsletterTriageItem(source_id="s1", summary="Cuba risk noted")])

    fake_client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=fake_create)))
    with (
        patch("analysis.pre_filter.clients.get_auto_go_client", return_value=fake_client),
        patch("analysis.pre_filter.clients.close_client", new_callable=AsyncMock),
    ):
        result = await summarize_newsletters(
            [{"source_id": "s1", "sender": "Morning Brew", "subject": "Test", "content": content}]
        )

    assert result == {"s1": "Cuba risk noted"}
    user_prompt = captured["messages"][1]["content"]
    assert "EARLY_MARKER" in user_prompt
    assert "LATE_MARKER" not in user_prompt


@pytest.mark.asyncio
async def test_pre_filter_splits_batches_by_char_budget():
    from analysis.pre_filter import NewsletterTriageItem, summarize_newsletters

    calls: list[str] = []

    async def fake_create(**kwargs):
        user_prompt = kwargs["messages"][1]["content"]
        calls.append(user_prompt)
        items = []
        if "Source ID: s1" in user_prompt:
            items.append(NewsletterTriageItem(source_id="s1", summary="one"))
        if "Source ID: s2" in user_prompt:
            items.append(NewsletterTriageItem(source_id="s2", summary="two"))
        return MagicMock(summaries=items)

    fake_client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=fake_create)))
    chunks = [
        {"source_id": "s1", "sender": "A", "subject": "S1", "content": "M1" + "A" * 11998},
        {"source_id": "s2", "sender": "B", "subject": "S2", "content": "M2" + "B" * 11998},
    ]
    with (
        patch("analysis.pre_filter.clients.get_auto_go_client", return_value=fake_client),
        patch("analysis.pre_filter.clients.close_client", new_callable=AsyncMock),
    ):
        result = await summarize_newsletters(chunks, max_batch_chars=24000)

    assert len(calls) == 2
    assert result == {"s1": "one", "s2": "two"}


@pytest.mark.asyncio
async def test_pre_filter_keeps_prior_summaries_when_later_batch_fails():
    from analysis.pre_filter import NewsletterTriageItem, summarize_newsletters

    calls = 0

    async def fake_create(**kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            return MagicMock(summaries=[NewsletterTriageItem(source_id="s1", summary="one")])
        raise RuntimeError("second batch failed")

    fake_client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=fake_create)))
    chunks = [
        {"source_id": "s1", "sender": "A", "subject": "S1", "content": "M1" + "A" * 11998},
        {"source_id": "s2", "sender": "B", "subject": "S2", "content": "M2" + "B" * 11998},
    ]
    with (
        patch("analysis.pre_filter.clients.get_auto_go_client", return_value=fake_client),
        patch("analysis.pre_filter.clients.close_client", new_callable=AsyncMock),
    ):
        result = await summarize_newsletters(chunks, max_batch_chars=24000)

    assert calls == 2
    assert result == {"s1": "one"}


@pytest.mark.asyncio
async def test_pre_filter_truncates_single_chunk_to_custom_batch_budget():
    from analysis.pre_filter import NewsletterTriageItem, summarize_newsletters

    captured: list[str] = []

    async def fake_create(**kwargs):
        captured.append(kwargs["messages"][1]["content"])
        return MagicMock(summaries=[NewsletterTriageItem(source_id="s", summary="ok")])

    fake_client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=fake_create)))
    with (
        patch("analysis.pre_filter.clients.get_auto_go_client", return_value=fake_client),
        patch("analysis.pre_filter.clients.close_client", new_callable=AsyncMock),
    ):
        result = await summarize_newsletters(
            [{"source_id": "s", "sender": "a", "subject": "b", "content": "X" * 12000}],
            max_batch_chars=1000,
        )

    assert result == {"s": "ok"}
    assert len(captured[0]) <= 1000


def test_meta_dict_parses_json_string_and_budget_caps_single_item():
    from tasks.tail_risk_task import _meta_dict, build_newsletter_context, build_wire_context

    assert _meta_dict('{"week_of": "2026-12-27"}') == {"week_of": "2026-12-27"}
    assert _meta_dict("not-json") == {}
    assert _meta_dict(None) == {}

    text, _ = build_newsletter_context(
        [{"date": "2026-12-27T00:00:00+00:00", "content": "X" * 2000}],
        char_cap=12000,
        max_context_chars=1000,
    )
    assert len(text) == 1000
    wire_text, wire_stats = build_wire_context([{"headline": "H" * 500}], max_chars=100)
    assert len(wire_text) == 100
    assert wire_stats["wire_items"] == 1


def test_build_newsletter_context_enforces_total_budget_and_max_issues():
    from tasks.tail_risk_task import build_newsletter_context

    rows = [
        {
            "date": f"2026-12-{day:02d}T10:00:00+00:00",
            "sender": "S",
            "subject": "Sub",
            "content": f"ISSUE_{day} " + "X" * 900,
        }
        for day in range(1, 8)
    ]
    text, stats = build_newsletter_context(rows, max_newsletters=60, char_cap=12000, max_context_chars=1500)
    assert stats["newsletters_dropped_for_budget"] > 0
    assert len(text) <= 1500
    assert "ISSUE_7" in text
    assert "ISSUE_1" not in text

    many = [
        {
            "date": (datetime(2026, 12, 27, 0, 0, tzinfo=UTC) + timedelta(minutes=idx)).isoformat(),
            "sender": "S",
            "subject": "Sub",
            "content": f"ROW_{idx}",
        }
        for idx in range(65)
    ]
    text2, stats2 = build_newsletter_context(many)
    assert stats2["newsletters_considered"] == 65
    assert stats2["newsletters_selected"] == 60
    assert "ROW_0" not in text2
    assert "ROW_64" in text2


def test_build_wire_context_caps_headline_and_summary():
    from tasks.tail_risk_task import build_wire_context

    text, stats = build_wire_context(
        [
            {
                "event_timestamp": "2026-12-27T10:00:00+00:00",
                "source": "wire",
                "headline": "H" * 500,
                "summary": "S" * 500,
                "tickers": ["SPY"],
            }
        ]
    )

    assert "H" * 200 in text
    assert "H" * 201 not in text
    assert "S" * 301 not in text
    assert stats["wire_items"] == 1
    text_json, _ = build_wire_context([{"headline": "JSON tickers", "tickers": '["SPY", "XOM"]'}])
    assert "tickers=SPY,XOM" in text_json


def test_agent_reach_targets_include_geopolitics_feeds():
    from ingest.agent_reach_ingest import DEFAULT_TARGETS

    queries = {target.query: target.label for target in DEFAULT_TARGETS}
    assert "https://www.federalreserve.gov/feeds/press_all.xml" in queries
    assert "https://www.sec.gov/news/pressreleases.rss" in queries
    expected = {
        "https://feeds.bbci.co.uk/news/world/rss.xml",
        "https://rss.nytimes.com/services/xml/rss/nyt/World.xml",
        "https://www.cnbc.com/id/100727362/device/rss/rss.html",
    }
    assert expected.issubset(queries)
    for url in expected:
        assert "geopolit" in queries[url].lower()


def test_build_newsletter_context_keeps_week_issues_and_caps_chars():
    from tasks.tail_risk_task import build_newsletter_context

    rows = [
        {"date": "2026-12-23T10:00:00+00:00", "sender": "Morning Brew", "subject": "Old", "content": "OLD_ISSUE"},
        {
            "date": "2026-12-27T10:00:00+00:00",
            "sender": "Morning Brew",
            "subject": "New",
            "content": "A" * 11990 + "KEEP_ME" + "B" * 100 + "DROP_ME",
        },
        {"date": "2026-12-26T10:00:00+00:00", "sender": "Other", "subject": "Other", "content": "OTHER_BODY"},
    ]
    text, stats = build_newsletter_context(rows, max_newsletters=8, char_cap=12000)

    assert "OLD_ISSUE" in text
    assert "KEEP_ME" in text
    assert "DROP_ME" not in text
    assert "OTHER_BODY" in text
    assert stats["newsletters_selected"] == 3
