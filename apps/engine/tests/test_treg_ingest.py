"""Tests for the treg free-tier X catalyst lane (specs/treg-lane/SPEC.md)."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from ingest import treg_news
from tests.test_monid_ingest import FakeBroadcaster, FakeSb, _transport

NOW = datetime(2026, 12, 28, 18, 0, tzinfo=UTC)


def _post(**overrides):
    post = {
        "id": "2137622929164697631",
        "author": "MacroWire",
        "author_name": "Macro Wire",
        "created": "2026-12-28T17:30:00Z",
        "is_quote": False,
        "is_reply": False,
        "is_repost": False,
        "language": "en",
        "likes": "12",
        "media": [],
        "quotes": "0",
        "replies": "3",
        "reposts": "4",
        "text": "Fed officials signal no hurry to cut rates as inflation cools slowly",
        "url": "https://x.com/MacroWire/status/2137622929164697631",
        "views": "1000",
    }
    post.update(overrides)
    return post


def _body(posts=None, charged=0):
    return {
        "output": {"posts": list(posts or []), "next_cursor": "cursor-1"},
        "raw": {},
        "_treg": {
            "served_by": "crawl4ai.x.search.posts",
            "outcome": "hit",
            "charged_micro": charged,
            "tried": [],
        },
    }


def _resp(posts=None, *, charged=0, header_cost="0", status=200):
    headers = {"x-treg-call-id": "sf1_test"}
    if header_cost is not None:
        headers["x-treg-cost-micro"] = header_cost
    return httpx.Response(status, json=_body(posts, charged=charged), headers=headers)


# ------------------------------------------------------------------- spend guard


@pytest.mark.asyncio
async def test_paid_job_id_is_refused_before_http(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(treg_news, "TREG_TOKEN", "treg_live_test")
    calls: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return _resp()

    async with _transport(handler) as client:
        with pytest.raises(treg_news.TregEndpointNotAllowed):
            await treg_news.call_x_search(client, "treg.x.search.posts", "Fed")

    assert calls == []


@pytest.mark.asyncio
async def test_free_call_uses_literal_job_token_and_zero_cost_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(treg_news, "TREG_TOKEN", "treg_live_test")
    seen: dict[str, object] = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["token"] = request.headers.get("x-treg-token")
        seen["cap"] = request.headers.get("x-treg-route-max-cost")
        seen["body"] = json.loads(request.content.decode() or "{}")
        return _resp([_post()])

    async with _transport(handler) as client:
        output = await treg_news.call_x_search(client, "treg.x.search.posts:free", "Fed")

    assert seen["url"] == "https://treg.to/call/treg.x.search.posts:free"
    assert seen["token"] == "treg_live_test"
    assert seen["cap"] == "0"
    assert seen["body"] == {"q": "Fed"}
    assert output["posts"][0]["url"] == "https://x.com/MacroWire/status/2137622929164697631"


@pytest.mark.asyncio
async def test_missing_cost_header_is_a_cost_violation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(treg_news, "TREG_TOKEN", "treg_live_test")

    async def handler(_request: httpx.Request) -> httpx.Response:
        return _resp([], header_cost=None)

    async with _transport(handler) as client:
        with pytest.raises(treg_news.TregCostViolation):
            await treg_news.call_x_search(client, "treg.x.search.posts:free", "Fed")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("header_cost", "charged"),
    [("5", 0), ("0", 5), ("-1", 0)],
)
async def test_nonzero_charge_is_a_cost_violation(
    monkeypatch: pytest.MonkeyPatch, header_cost: str, charged: int
) -> None:
    monkeypatch.setattr(treg_news, "TREG_TOKEN", "treg_live_test")

    async def handler(_request: httpx.Request) -> httpx.Response:
        return _resp([], charged=charged, header_cost=header_cost)

    async with _transport(handler) as client:
        with pytest.raises(treg_news.TregCostViolation):
            await treg_news.call_x_search(client, "treg.x.search.posts:free", "Fed")


@pytest.mark.asyncio
async def test_other_2xx_with_nonzero_charge_is_a_cost_violation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(treg_news, "TREG_TOKEN", "treg_live_test")

    async def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(202, json=_body([], charged=5), headers={"x-treg-call-id": "sf1_pending"})

    async with _transport(handler) as client:
        with pytest.raises(treg_news.TregCostViolation):
            await treg_news.call_x_search(client, "treg.x.search.posts:free", "Fed")


@pytest.mark.asyncio
async def test_other_2xx_cost_violation_halts_lane_and_stores_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(treg_news, "TREG_TOKEN", "treg_live_test")
    persisted: list[object] = []

    async def fake_persist(items, **_kwargs):
        persisted.append(items)
        return len(items)

    monkeypatch.setattr(treg_news, "persist_intraday_news", fake_persist)

    async def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(202, json=_body([_post()], charged=5), headers={"x-treg-cost-micro": "0"})

    sb = FakeSb()
    async with _transport(handler) as client:
        with pytest.raises(treg_news.TregCostViolation):
            await treg_news.ingest_treg_news(sb_client=sb, http_client=client, now=NOW)

    assert sb.state["treg"]["halted_at"]
    assert persisted == []


@pytest.mark.asyncio
async def test_http_error_is_a_lane_error_not_a_cost_violation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(treg_news, "TREG_TOKEN", "treg_live_test")

    async def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            429,
            json={"error": {"code": "free_exhausted", "message": "daily free used"}},
            headers={"x-treg-cost-micro": "0"},
        )

    async with _transport(handler) as client:
        with pytest.raises(treg_news.TregLaneError) as exc:
            await treg_news.call_x_search(client, "treg.x.search.posts:free", "Fed")

    assert not isinstance(exc.value, treg_news.TregCostViolation)
    assert "429" in str(exc.value)


# ----------------------------------------------------------------------- parsing


def test_candidate_filters_shape() -> None:
    window_start = NOW - timedelta(hours=12)
    for post in (
        _post(is_reply=True),
        _post(is_repost=True),
        _post(url="", id=""),
        _post(text="   "),
        _post(url="https://example.com/MacroWire/status/1"),
    ):
        item, reason = treg_news._candidate(post, NOW, window_start, 0)
        assert item is None
        assert reason == "shape"


def test_candidate_filters_dates() -> None:
    window_start = NOW - timedelta(hours=12)
    old = (NOW - timedelta(hours=13)).isoformat()
    future = (NOW + timedelta(minutes=10)).isoformat()
    for post in (_post(created=old), _post(created=future), _post(created="sometime")):
        item, reason = treg_news._candidate(post, NOW, window_start, 0)
        assert item is None
        assert reason == "date"


def test_candidate_maps_post_and_truncates() -> None:
    window_start = NOW - timedelta(hours=12)
    post = _post(text="x" * 5000)

    item, reason = treg_news._candidate(post, NOW, window_start, 0)

    assert reason == ""
    assert item is not None
    assert item["source"] == "Treg X (@MacroWire)"
    assert item["url"] == "https://x.com/MacroWire/status/2137622929164697631"
    assert item["published_at"] == "2026-12-28T17:30:00+00:00"
    assert len(item["headline"]) == treg_news.HEADLINE_CHARS
    assert len(item["summary"]) == treg_news.SUMMARY_CHARS


def test_candidate_accepts_tikhub_shape() -> None:
    window_start = NOW - timedelta(hours=12)
    post = {
        "type": "tweet",
        "tweet_id": "2137602262918635661",
        "screen_name": "BennettAlx",
        "created_at": "Mon Dec 28 17:31:08 +0000 2026",
        "text": "Wall Street is chasing AI stocks as Treasury yields climb",
        "conversation_id": "2137602262918635661",
        "author": {"rest_id": "1668387157", "screen_name": "BennettAlx"},
        "lang": "en",
    }

    item, reason = treg_news._candidate(post, NOW, window_start, 0)

    assert reason == ""
    assert item is not None
    assert item["source"] == "Treg X (@BennettAlx)"
    assert item["url"] == "https://x.com/BennettAlx/status/2137602262918635661"
    assert item["published_at"] == "2026-12-28T17:31:08+00:00"


def test_candidate_drops_tikhub_reply_and_retweet() -> None:
    window_start = NOW - timedelta(hours=12)
    base = {
        "type": "tweet",
        "tweet_id": "2137602262918635661",
        "screen_name": "BennettAlx",
        "created_at": "Mon Dec 28 17:31:08 +0000 2026",
        "text": "Wall Street is chasing AI stocks as Treasury yields climb",
    }
    reply = {**base, "conversation_id": "2100000000000000000"}
    retweet = {**base, "conversation_id": base["tweet_id"], "type": "retweet"}
    for post in (reply, retweet, {**base, "text": "RT @someone: same headline"}):
        item, reason = treg_news._candidate(post, NOW, window_start, 0)
        assert item is None
        assert reason == "shape"


def test_candidate_accepts_anyapi_shape() -> None:
    window_start = NOW - timedelta(hours=12)
    epoch = int(datetime(2026, 12, 28, 17, 30, tzinfo=UTC).timestamp())
    post = {
        "id": "2137622929164697631",
        "authorUsername": "MacroWire",
        "authorName": "Macro Wire",
        "createdUtc": epoch,
        "isReply": False,
        "text": "Fed officials signal no hurry to cut rates as inflation cools slowly",
    }

    item, reason = treg_news._candidate(post, NOW, window_start, 0)

    assert reason == ""
    assert item is not None
    assert item["source"] == "Treg X (@MacroWire)"
    assert item["url"] == "https://x.com/MacroWire/status/2137622929164697631"
    assert item["published_at"] == "2026-12-28T17:30:00+00:00"

    item, reason = treg_news._candidate({**post, "isReply": True}, NOW, window_start, 0)
    assert item is None
    assert reason == "shape"


# ------------------------------------------------------------------------- cycle


@pytest.mark.asyncio
async def test_lane_persists_only_market_moving(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(treg_news, "TREG_TOKEN", "treg_live_test")
    captured: dict[str, object] = {}

    async def fake_persist(items, sb_client=None, only_choices=None, **_kwargs):
        captured["items"] = items
        captured["only_choices"] = only_choices
        return len(items)

    monkeypatch.setattr(treg_news, "persist_intraday_news", fake_persist)
    seen_queries: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        query = json.loads(request.content.decode())["q"]
        seen_queries.append(query)
        n = len(seen_queries)
        return _resp(
            [
                _post(
                    id=str(n),
                    url=f"https://x.com/MacroWire/status/{n}",
                    text=f"Unique market catalyst headline number {n} moves Treasury yields",
                )
            ]
        )

    sb = FakeSb()
    async with _transport(handler) as client:
        counters = await treg_news.ingest_treg_news(sb_client=sb, http_client=client, now=NOW)

    assert len(seen_queries) == len(treg_news.QUERIES) == 3
    assert captured["only_choices"] == ("MARKET_MOVING",)
    items = captured["items"]
    assert counters["stored"] == len(items) == 3
    assert items[0]["source"].startswith("Treg X (@")
    assert counters["failed_queries"] == 0


@pytest.mark.asyncio
async def test_posts_are_capped_per_query_and_deduped_by_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(treg_news, "TREG_TOKEN", "treg_live_test")
    captured: dict[str, object] = {}

    async def fake_persist(items, sb_client=None, only_choices=None, **_kwargs):
        captured["items"] = items
        return len(items)

    monkeypatch.setattr(treg_news, "persist_intraday_news", fake_persist)
    pool = [
        _post(
            id=str(i),
            url=f"https://x.com/MacroWire/status/{i}",
            text=f"Repeated pool post {i}: Fed speakers hint at a slower rate path",
        )
        for i in range(12)
    ]

    async def handler(_request: httpx.Request) -> httpx.Response:
        return _resp(pool)

    async with _transport(handler) as client:
        counters = await treg_news.ingest_treg_news(sb_client=FakeSb(), http_client=client, now=NOW)

    items = captured["items"]
    assert len(items) == counters["stored"] == treg_news.MAX_POSTS_PER_QUERY * len(treg_news.QUERIES)
    assert len({item["url"] for item in items}) == len(items)


@pytest.mark.asyncio
async def test_cost_violation_halts_lane_and_blocks_later_cycles(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(treg_news, "TREG_TOKEN", "treg_live_test")
    calls: list[str] = []
    persisted: list[object] = []

    async def fake_persist(items, **_kwargs):
        persisted.append(items)
        return len(items)

    monkeypatch.setattr(treg_news, "persist_intraday_news", fake_persist)

    async def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return _resp([_post()], header_cost="7")

    sb = FakeSb()
    async with _transport(handler) as client:
        with pytest.raises(treg_news.TregCostViolation):
            await treg_news.ingest_treg_news(sb_client=sb, http_client=client, now=NOW)
        assert sb.state["treg"]["halted_at"]
        assert "x:" in sb.state["treg"]["halt_reason"]
        before = len(calls)
        counters = await treg_news.ingest_treg_news(sb_client=sb, http_client=client, now=NOW)

    assert counters["halted"] == 1
    assert len(calls) == before
    assert persisted == []


@pytest.mark.asyncio
async def test_halted_lane_short_circuits_without_http(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(treg_news, "TREG_TOKEN", "treg_live_test")
    calls: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return _resp([])

    sb = FakeSb(lane_rows=[{"lane": "treg", "halted_at": "2026-12-28T12:00:00Z", "halt_reason": "cost"}])
    async with _transport(handler) as client:
        counters = await treg_news.ingest_treg_news(sb_client=sb, http_client=client, now=NOW)

    assert counters["halted"] == 1
    assert calls == []


@pytest.mark.asyncio
async def test_single_query_failure_is_isolated(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(treg_news, "TREG_TOKEN", "treg_live_test")
    captured: dict[str, object] = {}

    async def fake_persist(items, **_kwargs):
        captured["items"] = items
        return len(items)

    monkeypatch.setattr(treg_news, "persist_intraday_news", fake_persist)
    seen = 0

    async def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal seen
        seen += 1
        if seen == 1:
            return httpx.Response(502, json={"error": {"code": "upstream_failed"}})
        return _resp([_post()])

    async with _transport(handler) as client:
        counters = await treg_news.ingest_treg_news(sb_client=FakeSb(), http_client=client, now=NOW)

    assert counters["failed_queries"] == 1
    assert counters["provider_down"] == 0
    assert counters["stored"] == 1


@pytest.mark.asyncio
async def test_all_queries_failing_sets_provider_down(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(treg_news, "TREG_TOKEN", "treg_live_test")

    async def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": {"code": "unavailable"}})

    async with _transport(handler) as client:
        counters = await treg_news.ingest_treg_news(sb_client=FakeSb(), http_client=client, now=NOW)

    assert counters["failed_queries"] == len(treg_news.QUERIES)
    assert counters["provider_down"] == 1
    assert counters["stored"] == 0


# ---------------------------------------------------------------- health / stage


@pytest.mark.asyncio
async def test_unconfigured_lane_makes_no_calls_and_no_health(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(treg_news, "TREG_TOKEN", "")
    calls: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return _resp([])

    broadcaster = FakeBroadcaster()
    async with _transport(handler) as client:
        counters = await treg_news.ingest_treg_news(sb_client=FakeSb(), http_client=client, now=NOW)
    await treg_news.run_treg_stage(broadcaster, 1800)

    assert counters["ran"] == 0
    assert calls == []
    assert broadcaster.ok == []
    assert broadcaster.errors == []


@pytest.mark.asyncio
async def test_stage_failure_records_error_only(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(treg_news, "TREG_TOKEN", "treg_live_test")

    async def boom(**_kwargs):
        raise RuntimeError("lane exploded")

    monkeypatch.setattr(treg_news, "ingest_treg_news", boom)
    broadcaster = FakeBroadcaster()

    await treg_news.run_treg_stage(broadcaster, 1800)

    assert broadcaster.ok == []
    assert broadcaster.errors == [("news_treg", "RuntimeError", 1800)]


@pytest.mark.asyncio
async def test_stage_reports_halted_and_provider_down_as_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(treg_news, "TREG_TOKEN", "treg_live_test")

    async def halted(**_kwargs):
        return {"halted": 1, "failed_queries": 0, "provider_down": 0, "stored": 0}

    monkeypatch.setattr(treg_news, "ingest_treg_news", halted)
    broadcaster = FakeBroadcaster()
    await treg_news.run_treg_stage(broadcaster, 1800)
    assert broadcaster.errors == [("news_treg", "LaneHalted", 1800)]

    async def down(**_kwargs):
        return {"halted": 0, "failed_queries": 3, "provider_down": 1, "stored": 0}

    monkeypatch.setattr(treg_news, "ingest_treg_news", down)
    broadcaster = FakeBroadcaster()
    await treg_news.run_treg_stage(broadcaster, 1800)
    assert broadcaster.errors == [("news_treg", "LaneProviderDown", 1800)]


@pytest.mark.asyncio
async def test_stage_success_records_ok(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(treg_news, "TREG_TOKEN", "treg_live_test")

    async def ok(**_kwargs):
        return {"halted": 0, "failed_queries": 0, "provider_down": 0, "stored": 2}

    monkeypatch.setattr(treg_news, "ingest_treg_news", ok)
    broadcaster = FakeBroadcaster()
    await treg_news.run_treg_stage(broadcaster, 1800)

    assert broadcaster.ok == [("news_treg", 1800)]
    assert broadcaster.errors == []


@pytest.mark.asyncio
async def test_news_synthesis_loop_runs_treg_after_monid(monkeypatch: pytest.MonkeyPatch) -> None:
    from trading import news_synthesis as ns

    order: list[str] = []

    async def record_monid(_broadcaster, _interval):
        order.append("monid")

    async def record_treg(_broadcaster, _interval):
        order.append("treg")

    async def _hang(**_kwargs):
        await asyncio.Event().wait()

    async def _stop(_seconds):
        raise asyncio.CancelledError

    monkeypatch.setattr(ns, "run_monid_stage", record_monid)
    monkeypatch.setattr(ns, "run_treg_stage", record_treg)
    with pytest.raises(asyncio.CancelledError):
        await ns.run_news_synthesis_worker_loop_impl(
            sb_client=object(),
            broadcaster=None,
            synthesize_fn=_hang,
            sleep_fn=_stop,
            timeout_seconds=0.05,
        )

    assert order == ["monid", "treg"]
