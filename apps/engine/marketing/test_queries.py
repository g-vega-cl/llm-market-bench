"""Hermetic tests for marketing.queries (zero sockets, MockTransport only)."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from marketing.queries import MarketingStore


def _make_store(handler: Any) -> MarketingStore:
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return MarketingStore("https://archive.example.test", "service-key-test", client=client)


def test_fetch_premarket_filters_spy_and_tlt_with_explicit_columns() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            json=[
                {
                    "ticker": "SPY",
                    "target_date": "2026-12-10",
                    "model_name": "deepseek-flash",
                    "predicted_direction": "UP",
                    "confidence": 72.5,
                    "expected_return_pct": 0.45,
                    "open_price": None,
                    "close_price": None,
                    "actual_direction": None,
                    "is_correct": None,
                    "status": "pending",
                    "postmortem_category": None,
                    "postmortem_lesson": None,
                },
                {
                    "ticker": "TLT",
                    "target_date": "2026-12-10",
                    "model_name": "gpt-6-luna",
                    "predicted_direction": "DOWN",
                    "confidence": 64.0,
                    "expected_return_pct": -0.3,
                    "open_price": None,
                    "close_price": None,
                    "actual_direction": None,
                    "is_correct": None,
                    "status": "pending",
                    "postmortem_category": None,
                    "postmortem_lesson": None,
                },
            ],
        )

    store = _make_store(handler)
    snap = store.fetch_premarket("2026-12-10")

    assert snap.target_date == "2026-12-10"
    assert len(snap.rows) == 2
    assert snap.rows[0].ticker == "SPY"
    assert snap.rows[0].predicted_direction == "UP"
    assert snap.rows[1].ticker == "TLT"
    assert len(seen) == 1
    assert "select=" in str(seen[0].url)
    assert "select=*" not in str(seen[0].url)
    assert "target_date=eq.2026-12-10" in str(seen[0].url)


def test_fetch_postclose_requests_evaluated_rows_and_postmortem_fields() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            json=[
                {
                    "ticker": "SPY",
                    "target_date": "2026-12-10",
                    "model_name": "deepseek-flash",
                    "predicted_direction": "UP",
                    "confidence": 78.0,
                    "expected_return_pct": 0.6,
                    "open_price": 600.0,
                    "close_price": 597.0,
                    "actual_direction": "DOWN",
                    "is_correct": False,
                    "status": "evaluated",
                    "postmortem_category": "CATALYST_INVERSION",
                    "postmortem_lesson": "CPI core surprise reversed pre-market futures.",
                }
            ],
        )

    store = _make_store(handler)
    snap = store.fetch_postclose("2026-12-10")

    assert len(snap.rows) == 1
    assert snap.rows[0].is_correct is False
    assert snap.rows[0].postmortem_category == "CATALYST_INVERSION"
    assert "status=eq.evaluated" in str(seen[0].url)


def test_fetch_weekly_reads_llm_leaderboard_spy_price_history_and_live_experiment() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        query = str(request.url)
        calls.append(path)
        if path.endswith("/rpc/get_leaderboard_page"):
            body = json.loads(request.content.decode())
            assert body["p_time_window_days"] == 30
            assert body["p_category"] == "llm"
            assert body["p_limit"] == 50
            return httpx.Response(
                200,
                json=[
                    {
                        "model_name": "gpt-6-luna",
                        "display_name": "GPT-6 Luna",
                        "entity_type": "llm",
                        "return_pct": 4.25,
                        "win_rate": 62.5,
                        "total_trades": 16,
                        "is_active": True,
                        "rank": 1,
                    },
                    {
                        "model_name": "idle-bot",
                        "display_name": "Idle Bot",
                        "entity_type": "llm",
                        "return_pct": 0.0,
                        "win_rate": 0.0,
                        "total_trades": 0,
                        "is_active": False,
                        "rank": None,
                    },
                    {
                        "model_name": "sys-daily-spy-deepseek",
                        "display_name": "Daily SPY Bot",
                        "entity_type": "llm",
                        "return_pct": 9.5,
                        "win_rate": 60.0,
                        "total_trades": 10,
                        "is_active": True,
                        "rank": 2,
                    },
                ],
            )
        if path.endswith("/rest/v1/price_history"):
            assert "ticker=eq.SPY" in query
            if "order=fetched_at.asc" in query:
                return httpx.Response(200, json=[{"price": 500.0, "fetched_at": "2026-11-11T14:30:00Z"}])
            if "order=fetched_at.desc" in query:
                return httpx.Response(200, json=[{"price": 505.5, "fetched_at": "2026-12-10T21:00:00Z"}])
        if path.endswith("/rest/v1/prompt_experiments"):
            assert "is_backtest=eq.false" in query
            return httpx.Response(
                200,
                json=[
                    {
                        "variant_tag": "v2026-w50-inc",
                        "prompt_name": "CORE_ANALYSIS_SYSTEM_PROMPT",
                        "status": "kept",
                        "change_description": "Tightened IV/HV ratio threshold before earnings.",
                        "week_start": "2026-12-01",
                        "week_end": "2026-12-07",
                        "metrics": {"score_delta": 0.42},
                    }
                ],
            )
        return httpx.Response(404)

    store = _make_store(handler)
    snap = store.fetch_weekly("2026-12-10", window_days=30)

    assert snap.window_days == 30
    assert [row.model_name for row in snap.leaderboard] == ["gpt-6-luna", "sys-daily-spy-deepseek"]
    assert snap.spy_return_pct == pytest.approx(1.1)
    assert snap.latest_experiment is not None
    assert snap.latest_experiment.variant_tag == "v2026-w50-inc"
    assert snap.latest_experiment.status == "kept"
    assert len(calls) == 4
