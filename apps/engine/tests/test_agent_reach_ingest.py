"""Hermetic TDD tests for Agent-Reach CLI wrapper and research corpus ingestion."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from unittest.mock import MagicMock, patch


def test_run_agent_reach_parses_json_envelope():
    from ingest.agent_reach_ingest import run_agent_reach_command

    sample = {
        "channel": "rss",
        "command": "feed",
        "query": "https://www.federalreserve.gov/feeds/press_all.xml",
        "fetched_at": "2026-12-09T18:00:00+00:00",
        "items": [
            {
                "source": "rss",
                "url": "https://www.federalreserve.gov/newsevents/pressreleases/monetary20261209a.htm",
                "title": "FOMC Statement",
                "author": "Federal Reserve",
                "published_at": "2026-12-09T14:00:00Z",
                "text": "The Committee decided to maintain the target range.",
            }
        ],
    }
    proc = MagicMock(returncode=0, stdout=json.dumps(sample), stderr="")
    with patch("ingest.agent_reach_ingest.subprocess.run", return_value=proc) as mock_run:
        res = run_agent_reach_command("rss.feed", "https://www.federalreserve.gov/feeds/press_all.xml", limit=5)

    assert res["ok"] is True
    assert len(res["items"]) == 1
    assert res["items"][0]["title"] == "FOMC Statement"
    cmd = mock_run.call_args[0][0]
    assert "--json" in cmd


def test_run_agent_reach_missing_binary_fails_soft():
    from ingest.agent_reach_ingest import run_agent_reach_command

    with patch("ingest.agent_reach_ingest.subprocess.run", side_effect=FileNotFoundError("agent-reach")):
        res = run_agent_reach_command("rss.feed", "https://example.com/feed.xml")

    assert res["ok"] is False
    assert res["error"] == "binary_not_found"
    assert res["items"] == []


def test_run_agent_reach_nonzero_exit_fails_soft():
    from ingest.agent_reach_ingest import run_agent_reach_command

    proc = MagicMock(returncode=1, stdout="", stderr="network timeout")
    with patch("ingest.agent_reach_ingest.subprocess.run", return_value=proc):
        res = run_agent_reach_command("youtube.transcript", "https://www.youtube.com/watch?v=abc")

    assert res["ok"] is False
    assert "exit_1" in res["error"]
    assert res["items"] == []


def test_ingest_agent_reach_builds_research_payload_and_persists():
    from ingest.agent_reach_ingest import SourceTarget, ingest_agent_reach_sources

    now = datetime(2026, 12, 9, 18, 0, 0, tzinfo=UTC)
    targets = [
        SourceTarget(channel="rss.feed", query="https://www.federalreserve.gov/feeds/press_all.xml", label="Fed RSS"),
        SourceTarget(
            channel="youtube.transcript", query="https://www.youtube.com/watch?v=fomc123", label="FOMC Presser"
        ),
    ]

    def fake_runner(target: str, query: str, limit: int = 5, max_tokens: int = 1200):
        if target == "rss.feed":
            return {
                "ok": True,
                "error": None,
                "items": [
                    {
                        "source": "rss",
                        "url": "https://www.federalreserve.gov/newsevents/pressreleases/monetary20261209a.htm",
                        "title": "Federal Reserve issues FOMC statement on SPY and rates",
                        "author": "Fed",
                        "published_at": "2026-12-09T14:00:00Z",
                        "text": "The Federal Reserve held rates steady at 4.25%-4.50% and noted balanced risks.",
                    }
                ],
            }
        return {"ok": False, "error": "exit_1:no captions", "items": []}

    captured = {}

    def fake_ingest(payload, sb_client=None):
        captured["payload"] = payload
        return {
            "status": "ok",
            "claims_stored": len(payload["claims"]),
            "duplicates": 0,
            "raw_stored": len(payload["items"]),
        }

    with (
        patch("ingest.agent_reach_ingest.run_agent_reach_command", side_effect=fake_runner),
        patch("ingest.agent_reach_ingest.ingest_research_payload", side_effect=fake_ingest),
    ):
        result = ingest_agent_reach_sources(targets=targets, dry_run=False, now=now)

    assert result["status"] == "ok"
    assert result["claims_stored"] == 1
    assert result["raw_stored"] == 1
    payload = captured["payload"]
    assert payload["source_status"] == {"rss.feed": "ok", "youtube.transcript": "error"}
    assert len(payload["items"]) == 1
    assert len(payload["claims"]) == 1
    assert payload["claims"][0]["support_urls"] == [
        "https://www.federalreserve.gov/newsevents/pressreleases/monetary20261209a.htm"
    ]


def test_ingest_agent_reach_dry_run_skips_db_write():
    from ingest.agent_reach_ingest import SourceTarget, ingest_agent_reach_sources

    targets = [SourceTarget(channel="rss.feed", query="https://example.com/feed.xml", label="Test Feed")]
    fake_res = {
        "ok": True,
        "error": None,
        "items": [
            {
                "source": "rss",
                "url": "https://example.com/item1",
                "title": "Treasury Yields Jump 8 bps",
                "author": "",
                "published_at": "2026-12-09T15:00:00Z",
                "text": "10Y Treasury yields climbed after strong auction demand.",
            }
        ],
    }

    with (
        patch("ingest.agent_reach_ingest.run_agent_reach_command", return_value=fake_res),
        patch("ingest.agent_reach_ingest.ingest_research_payload") as mock_ingest,
    ):
        result = ingest_agent_reach_sources(targets=targets, dry_run=True)

    mock_ingest.assert_not_called()
    assert result["status"] == "dry-run"
    assert result["items_count"] == 1
    assert result["claims_count"] == 1


def test_agent_reach_enriches_rss_items_with_firecrawl_scrape():
    from unittest.mock import AsyncMock

    from ingest.agent_reach_ingest import SourceTarget, ingest_agent_reach_sources

    now = datetime(2026, 12, 9, 18, 0, 0, tzinfo=UTC)
    targets = [
        SourceTarget(channel="rss.feed", query="https://www.federalreserve.gov/feeds/press_all.xml", label="Fed RSS")
    ]
    fake_res = {
        "ok": True,
        "error": None,
        "items": [
            {
                "source": "rss",
                "url": "https://www.federalreserve.gov/newsevents/pressreleases/monetary20261209a.htm",
                "title": "FOMC Statement",
                "author": "Fed",
                "published_at": "2026-12-09T14:00:00Z",
                "text": "Short RSS blurb.",
            }
        ],
    }
    full_doc = {
        "url": "https://www.federalreserve.gov/newsevents/pressreleases/monetary20261209a.htm",
        "title": "FOMC Statement",
        "markdown": "Complete Federal Reserve press release body with full policy details.",
        "published_at": "2026-12-09T14:00:00Z",
    }
    captured = {}

    def fake_ingest(payload, sb_client=None):
        captured["payload"] = payload
        return {"status": "ok", "claims_stored": 1, "duplicates": 0, "raw_stored": 1}

    with (
        patch("ingest.agent_reach_ingest.FIRECRAWL_BASE_URL", "http://localhost:3002"),
        patch("ingest.agent_reach_ingest.run_agent_reach_command", return_value=fake_res),
        patch(
            "ingest.agent_reach_ingest.firecrawl_scrape", new_callable=AsyncMock, return_value=full_doc
        ) as mock_scrape,
        patch("ingest.agent_reach_ingest.ingest_research_payload", side_effect=fake_ingest),
    ):
        ingest_agent_reach_sources(targets=targets, dry_run=False, now=now)

    mock_scrape.assert_awaited_once()
    assert "Complete Federal Reserve press release body" in captured["payload"]["items"][0]["body"]
