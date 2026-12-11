"""Reproduction and regression tests verifying DeepSeek Flash usage across subsystems."""

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


@pytest.mark.asyncio
async def test_calendar_ingestion_uses_flash():
    """Verify that CalendarPipeline uses auto-go."""
    from core.config import AUTO_GO_MODEL
    from core.models import DecisionsResponse
    from ingest.calendar import CalendarPipeline

    with (
        patch("ingest.calendar.get_auto_go_client") as mock_get_client,
        patch("ingest.calendar.get_db_client"),
    ):
        mock_client = MagicMock()
        mock_completions = MagicMock()
        mock_completions.create = AsyncMock(return_value=DecisionsResponse(macro_events=[], reasoning="Test"))
        mock_client.chat.completions = mock_completions
        mock_get_client.return_value = mock_client

        pipeline = CalendarPipeline()
        with (
            patch.object(pipeline, "fetch_html", return_value="<table></table>"),
            patch.object(
                pipeline,
                "parse_events",
                return_value=[
                    {
                        "date": "2026-04-01",
                        "time": "10:00",
                        "country": "USA",
                        "event": "CPI",
                        "forecast": "3.0%",
                        "previous": "3.1%",
                    }
                ],
            ),
            patch("ingest.calendar.add_memory"),
        ):
            await pipeline.run()

        assert mock_completions.create.call_args is not None
        assert mock_completions.create.call_args.kwargs.get("model") == AUTO_GO_MODEL


@pytest.mark.asyncio
async def test_audit_analyzer_uses_flash():
    """Verify that analyze_log_blob uses auto-go."""
    from core.audit.analyzer import analyze_log_blob, configure
    from core.config import AUTO_GO_MODEL

    configure("test-proxy-key")

    with patch("core.audit.analyzer.get_auto_go_raw_client") as mock_openai:
        mock_instance = AsyncMock()
        mock_instance.chat.completions.create = AsyncMock(
            return_value=AsyncMock(choices=[AsyncMock(message=AsyncMock(content=json.dumps([])))])
        )
        mock_openai.return_value = mock_instance

        await analyze_log_blob("Sample test log output")

        assert mock_instance.chat.completions.create.call_args is not None
        assert mock_instance.chat.completions.create.call_args.kwargs.get("model") == AUTO_GO_MODEL


@pytest.mark.asyncio
async def test_memory_consolidation_uses_flash():
    """Verify that consolidate_overlapping_memories uses auto-go."""
    from core.config import AUTO_GO_MODEL
    from memory.store import consolidate_overlapping_memories

    mock_memories = [
        {
            "id": "mem-1",
            "content": "Fed hints at rate cut in July",
            "embedding": [0.1, 0.2],
            "importance_score": 8,
            "memory_type": "MARKET_EVENT",
        },
        {
            "id": "mem-2",
            "content": "Powell mentions July rate cut possibility",
            "embedding": [0.1, 0.2],
            "importance_score": 8,
            "memory_type": "MARKET_EVENT",
        },
    ]

    mock_resp = MagicMock(
        headline="Consolidated Headline",
        summary="Consolidated Summary",
        importance_score=8,
        memory_type="MARKET_EVENT",
    )

    with (
        patch("memory.store.get_db_client") as mock_sb,
        patch("core.llm.get_auto_go_client") as mock_get_ds,
        patch("analysis.consensus.cosine_similarity", return_value=0.95),
        patch("memory.store.add_memory", return_value="new-mem-id"),
    ):
        mock_sb_client = MagicMock()
        mock_sb_client.table.return_value.select.return_value.eq.return_value.order.return_value.limit.return_value.execute.return_value.data = mock_memories
        mock_sb.return_value = mock_sb_client

        mock_ds_client = MagicMock()
        mock_ds_client.chat.completions.create = AsyncMock(return_value=mock_resp)
        mock_get_ds.return_value = mock_ds_client

        await consolidate_overlapping_memories()

        assert mock_ds_client.chat.completions.create.call_args is not None
        assert mock_ds_client.chat.completions.create.call_args.kwargs.get("model") == AUTO_GO_MODEL


def test_autoresearch_track_models_flash():
    """Verify that AUTORESEARCH_TRACK_MODELS track_default uses DEEPSEEK_FLASH_MODEL."""
    from core import config

    assert config.AUTORESEARCH_TRACK_MODELS.get("track_default") == config.DEEPSEEK_FLASH_MODEL
