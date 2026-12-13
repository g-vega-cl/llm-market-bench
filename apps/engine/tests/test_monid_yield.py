"""Monid lane yield recovery: URL shape, failure isolation, breaker and health.

Split out of test_monid_ingest.py when the file crossed the 800-LOC fitness ceiling; the
fakes and the shared helpers stay there and are imported from the package.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import Any

import httpx
import pytest

from ingest import monid_news
from tests.test_monid_ingest import (
    NOW,
    FakeBroadcaster,
    FakeSb,
    _lane_zero,
    _news_row,
    _run_body,
    _transport,
    json_body,
)

# --------------------------------------------------- prefilter (specs/monid-yield)


REJECTED_URLS = {
    "https://ecb.europa.eu/press/calendars/mgcgc/html/index.en.html": "segment:calendars",
    "https://boj.or.jp/en/mopo/mpmsche_minu/index.htm": "segment:mpmsche_minu",
    "https://www.bankofengland.co.uk/monetary-policy/upcoming-mpc-dates": "path:/monetary-policy/upcoming-mpc-dates",
    "https://www.rbi.org.in/Scripts/BS_PressReleaseDisplay.aspx": "path:/scripts/bs_pressreleasedisplay.aspx",
    "https://traderinput.com/terminal/central-banks": "listing",
    "https://macroindex.org/banks": "listing",
    "https://www.instagram.com/p/DgqCHvPjb40/": "host:instagram.com",
    "https://www.facebook.com/tom.tevis.5/videos/cpi": "host:facebook.com",
    "https://au.investing.com/economic-calendar/interestrate-decision-168": "segment:economic-calendar",
    "https://www.moomoo.com/quote/us?chain_id=x": "segment:quote",
    "https://finance.yahoo.com/": "root",
    "https://www.forbes.com/advisor/investing/treasury-rates": "segment:advisor",
    "https://www.pbc.gov.cn/en/3688110/index.html": "pbc-index",
}

KEPT_URLS = (
    "https://tickernews.co/u-s-federal-reserve-to-decide-on-interest-rates-amid-global-impact",
    "https://que.com/the-feds-hardest-call-of-2026-a-rate-hike-into-a-shrinking-job-market",
    "https://elfolio.es/la-fed-prepara-otra-subida-de-tipos-en-diciembre",
    "https://swikblog.com/next-fed-interest-rate-decision-december-2026",
    "https://econotimes.com/U-S-Financial-Conditions-Tighten-About-80-Basis-Points-as-Fed-Decision-Nears",
    "https://investopedia.com/federal-reserve-fed-interest-rates-fomc-december-2026-meeting-preview-12352967",
    "https://tokenpost.com/news/investing/70815",
    "https://mtimes.net/article/1848",
    "https://www.bis.org/publ/qtrpdf/r_qt2612a.htm",
    "https://www.nber.org/papers/w33501",
    "https://www.federalreserve.gov/newsevents/pressreleases/monetary20261209a.htm",
    "https://www.reuters.com/markets/us/fed-holds-rates-2026-12-08/",
    "https://www.bankofengland.co.uk/-/media/boe/files/markets/cmo.pdf",
    "https://example.com/advisor/rates",
    "https://notfacebook.com/markets/fed",
    "https://www.rbi.org.in/Scripts/BS_PressReleaseDisplay.aspx?prid=56038",
    "https://www.pbc.gov.cn/en/3688110/3689172/4157443/2026120112345678.html",
)


def test_denylisted_urls_are_rejected_with_a_reason() -> None:
    """AC3: calendar, listing, quote and host-shape pages never cost a fetch."""
    for url, reason in REJECTED_URLS.items():
        assert monid_news.url_junk_reason(url) == reason, url


def test_single_segment_slugs_survive_the_prefilter() -> None:
    """AC2: 7 of the 36 stored rows are single-segment; a depth rule would reject 19%."""
    for url in KEPT_URLS:
        assert monid_news.url_junk_reason(url) is None, url


@pytest.mark.asyncio
async def test_denylisted_urls_are_not_reserved(monkeypatch: pytest.MonkeyPatch) -> None:
    """AC1: the filter runs before the reserve, so junk never consumes quota."""
    monkeypatch.setattr(monid_news, "MONID_API_KEY", "monid_live_test")
    good = ["https://e.com/story-one", "https://e.com/story-two"]
    results = [
        {"url": "https://au.investing.com/economic-calendar/x", "title": "Junk", "date": "2026-12-07T17:00:00Z"},
        {"url": good[0], "title": "Story one", "date": "2026-12-07T17:00:00Z"},
        {"url": "https://finance.yahoo.com/", "title": "Root", "date": "2026-12-07T17:00:00Z"},
        {"url": good[1], "title": "Story two", "date": "2026-12-07T17:00:00Z"},
    ]

    async def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_run_body(price=0, results=results))

    sb = FakeSb(reserved_by_lane={"news": [monid_news.canonical_url(url) for url in good]})
    async with _transport(handler) as client:
        counters = await monid_news.ingest_lane(client, sb, monid_news.LANE_NEWS, ("q",), "news", NOW)

    assert set(sb.rpc_params["p_urls"]) == {monid_news.canonical_url(url) for url in good}
    assert counters["filtered_shape"] == 2
    assert counters["dropped_candidate"] == 0
    assert counters["unseen"] == 2


@pytest.mark.asyncio
async def test_prefilter_counter_is_not_interchangeable(monkeypatch: pytest.MonkeyPatch) -> None:
    """AC1: a shape reject and a stale-date reject land in different counters."""
    monkeypatch.setattr(monid_news, "MONID_API_KEY", "monid_live_test")
    results = [
        {"url": "https://finance.yahoo.com/", "title": "Root", "date": "2026-12-07T17:00:00Z"},
        {"url": "https://e.com/stale", "title": "Stale", "date": "2026-12-01T00:00:00Z"},
    ]

    async def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_run_body(price=0, results=results))

    async with _transport(handler) as client:
        counters = await monid_news.ingest_lane(client, FakeSb(), monid_news.LANE_NEWS, ("q",), "news", NOW)

    assert counters["filtered_shape"] == 1
    assert counters["dropped_candidate"] == 1


@pytest.mark.asyncio
async def test_one_failing_query_does_not_abort_the_cycle(monkeypatch: pytest.MonkeyPatch) -> None:
    """AC3: a 500 on one theme costs that theme, not the cycle."""
    monkeypatch.setattr(monid_news, "MONID_API_KEY", "monid_live_test")
    url = "https://e.com/story"

    async def handler(request: httpx.Request) -> httpx.Response:
        payload = json_body(request)
        query = (payload.get("input") or {}).get("queryParams", {}).get("query")
        if payload.get("endpoint") == "/free/search":
            if query == "two":
                return httpx.Response(500, json={"message": "gateway boom"})
            return httpx.Response(
                200,
                json=_run_body(price=0, results=[{"url": url, "title": "T", "date": "2026-12-07T17:00:00Z"}]),
            )
        return httpx.Response(200, json=_run_body(price=0, results=[{"url": url, "text": "body"}]))

    async def fake_persist(_items, **_kwargs: Any) -> int:
        return 1

    monkeypatch.setattr(monid_news, "persist_intraday_news", fake_persist)
    sb = FakeSb(reserved_by_lane={"news": [monid_news.canonical_url(url)]})
    async with _transport(handler) as client:
        counters = await monid_news.ingest_lane(client, sb, monid_news.LANE_NEWS, ("one", "two", "three"), "news", NOW)

    assert counters["searched"] == 2
    assert counters["searches_failed"] == 1
    assert counters["fetched"] == 1


@pytest.mark.asyncio
async def test_cost_violation_in_a_lane_names_that_lane(monkeypatch: pytest.MonkeyPatch) -> None:
    """AC4/D16: a non-zero price halts the set, and the reason says which lane."""
    monkeypatch.setattr(monid_news, "MONID_API_KEY", "monid_live_test")
    monkeypatch.setattr(monid_news, "PAPERS_AFTER_HOUR_UTC", 99)
    seen: list[str] = []

    async def fake_lane(_client, _sb, lane, _queries, _kind, _now):
        seen.append(lane)
        if lane == monid_news.LANE_REDDIT:
            raise monid_news.MonidCostViolation("sft/free/reddit/search reported price=0.0033")
        return _lane_zero()

    monkeypatch.setattr(monid_news, "ingest_lane", fake_lane)
    sb = FakeSb()
    with pytest.raises(monid_news.MonidCostViolation):
        await monid_news.ingest_monid_news(sb_client=sb, http_client=httpx.AsyncClient(), now=NOW)

    assert seen == [monid_news.LANE_NEWS, monid_news.LANE_REDDIT]
    assert str(sb.state["news"]["halt_reason"]).startswith("reddit:")


@pytest.mark.asyncio
async def test_non_json_gateway_body_raises_lane_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """AC5: an HTML error page is a lane error naming the status — from both call sites."""
    monkeypatch.setattr(monid_news, "MONID_API_KEY", "monid_live_test")
    monkeypatch.setattr(monid_news, "POLL_INTERVAL_S", 0)

    async def html(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(502, text="<html>bad gateway</html>", headers={"content-type": "text/html"})

    async with _transport(html) as client:
        with pytest.raises(monid_news.MonidLaneError) as post_exc:
            await monid_news.run_endpoint(client, "tinyfish", "/free/search", {"queryParams": {"query": "x"}})
        assert type(post_exc.value) is monid_news.MonidLaneError
        assert "502" in str(post_exc.value)
        assert "bad gateway" in str(post_exc.value)

        with pytest.raises(monid_news.MonidLaneError) as poll_exc:
            await monid_news._poll(client, "01TEST")
        assert type(poll_exc.value) is monid_news.MonidLaneError
        assert "502" in str(poll_exc.value)


@pytest.mark.asyncio
async def test_dead_lane_pauses_and_escalates(monkeypatch: pytest.MonkeyPatch) -> None:
    """AC7: 6h without a store pauses for 1h, and each further fire doubles to 16h."""
    monkeypatch.setattr(monid_news, "MONID_API_KEY", "monid_live_test")
    monkeypatch.setattr(monid_news, "PAPERS_AFTER_HOUR_UTC", 99)

    async def fake_lane(_client, _sb, _lane, _queries, _kind, _now):
        return _lane_zero()

    monkeypatch.setattr(monid_news, "ingest_lane", fake_lane)

    state = {
        "lane": "news",
        "last_store_at": (NOW - timedelta(hours=6, minutes=1)).isoformat(),
        "pause_streak": 0,
    }
    sb = FakeSb(lane_rows=[state], news_rows=[_news_row("Monid (example.com)", NOW - timedelta(hours=7))])

    # 5h59m is not enough.
    assert monid_news._is_paused({}, NOW) is False
    close = (NOW - timedelta(hours=5, minutes=59)).isoformat()
    sb.state["news"]["last_store_at"] = close
    await monid_news.ingest_monid_news(sb_client=sb, http_client=httpx.AsyncClient(), now=NOW)
    assert sb.state["news"].get("paused_until") in (None, "")

    expected = [1, 2, 4, 8, 16, 16]
    for index, hours in enumerate(expected):
        sb.state["news"]["last_store_at"] = (NOW - timedelta(hours=6, minutes=1)).isoformat()
        sb.state["news"]["paused_until"] = (NOW - timedelta(minutes=1)).isoformat()
        sb.state["news"]["pause_streak"] = index
        await monid_news.ingest_monid_news(sb_client=sb, http_client=httpx.AsyncClient(), now=NOW)
        assert sb.state["news"]["pause_streak"] == index + 1
        assert sb.state["news"]["paused_until"] == (NOW + timedelta(hours=hours)).isoformat()


@pytest.mark.asyncio
async def test_last_store_at_follows_the_database_not_the_return_count(monkeypatch: pytest.MonkeyPatch) -> None:
    """AC6: a hash-dropped item stores nothing but the DB row still resets the clock."""
    monkeypatch.setattr(monid_news, "MONID_API_KEY", "monid_live_test")
    monkeypatch.setattr(monid_news, "PAPERS_AFTER_HOUR_UTC", 99)

    async def fake_lane(_client, _sb, _lane, _queries, _kind, _now):
        return _lane_zero(moving=0)

    monkeypatch.setattr(monid_news, "ingest_lane", fake_lane)
    sb = FakeSb(
        lane_rows=[{"lane": "news", "last_store_at": (NOW - timedelta(hours=7)).isoformat(), "pause_streak": 3}],
        news_rows=[_news_row("Monid (example.com)", NOW), _news_row("Monid (r/spy)", NOW - timedelta(hours=9))],
    )
    await monid_news.ingest_monid_news(sb_client=sb, http_client=httpx.AsyncClient(), now=NOW)

    assert sb.state["news"]["last_store_at"] == NOW.isoformat()
    assert sb.state["news"]["pause_streak"] == 0
    assert sb.state["news"].get("paused_until") is None


@pytest.mark.asyncio
async def test_pause_is_per_lane(monkeypatch: pytest.MonkeyPatch) -> None:
    """AC8: a paused news lane does not stop reddit, and does not advance its attempt clock."""
    monkeypatch.setattr(monid_news, "MONID_API_KEY", "monid_live_test")
    monkeypatch.setattr(monid_news, "PAPERS_AFTER_HOUR_UTC", 99)
    lanes: list[str] = []

    async def fake_lane(_client, _sb, lane, _queries, _kind, _now):
        lanes.append(lane)
        return _lane_zero()

    monkeypatch.setattr(monid_news, "ingest_lane", fake_lane)
    attempt = (NOW - timedelta(hours=2)).isoformat()
    sb = FakeSb(
        lane_rows=[
            {"lane": "news", "paused_until": (NOW + timedelta(hours=1)).isoformat(), "last_attempt_at": attempt},
            {"lane": "reddit"},
        ]
    )
    counters = await monid_news.ingest_monid_news(sb_client=sb, http_client=httpx.AsyncClient(), now=NOW)

    assert lanes == [monid_news.LANE_REDDIT]
    assert counters["paused_lanes"] == [monid_news.LANE_NEWS]
    assert sb.state["news"]["last_attempt_at"] == attempt


@pytest.mark.asyncio
async def test_papers_skip_does_not_write_last_papers_at(monkeypatch: pytest.MonkeyPatch) -> None:
    """AC9: a skipped papers lane must not latch the day as done."""
    monkeypatch.setattr(monid_news, "MONID_API_KEY", "monid_live_test")
    lanes: list[str] = []

    async def fake_lane(_client, _sb, lane, _queries, _kind, _now):
        lanes.append(lane)
        return _lane_zero()

    monkeypatch.setattr(monid_news, "ingest_lane", fake_lane)
    sb = FakeSb(lane_rows=[{"lane": "papers", "paused_until": (NOW + timedelta(hours=1)).isoformat()}])
    await monid_news.ingest_monid_news(sb_client=sb, http_client=httpx.AsyncClient(), now=NOW)

    assert monid_news.LANE_PAPERS not in lanes
    assert not any(payload.get("last_papers_at") for _kind, payload in sb.writes if isinstance(payload, dict))


@pytest.mark.asyncio
async def test_halted_cycle_reports_lane_halted(monkeypatch: pytest.MonkeyPatch) -> None:
    """AC12: the wallet guard firing must not read green."""
    monkeypatch.setattr(monid_news, "MONID_API_KEY", "monid_live_test")

    async def halted(**_kwargs):
        return {"halted": 1, "paused_lanes": [], "provider_down": 0}

    monkeypatch.setattr(monid_news, "ingest_monid_news", halted)
    broadcaster = FakeBroadcaster()
    await monid_news.run_monid_stage(broadcaster, 1800)

    assert broadcaster.errors == [("news_monid", "LaneHalted", 1800)]
    assert broadcaster.ok == []


@pytest.mark.asyncio
async def test_all_queries_failing_reports_provider_down(monkeypatch: pytest.MonkeyPatch) -> None:
    """AC12: nine 500s is an outage, not a yield pause."""
    monkeypatch.setattr(monid_news, "MONID_API_KEY", "monid_live_test")
    monkeypatch.setattr(monid_news, "PAPERS_AFTER_HOUR_UTC", 99)

    async def dead_lane(_client, _sb, _lane, queries, _kind, _now):
        return _lane_zero(searched=0, searches_failed=len(queries))

    monkeypatch.setattr(monid_news, "ingest_lane", dead_lane)
    broadcaster = FakeBroadcaster()
    sb = FakeSb()
    counters = await monid_news.ingest_monid_news(sb_client=sb, http_client=httpx.AsyncClient(), now=NOW)
    assert counters["provider_down"] == 1
    monid_news._report_health(broadcaster, counters, 1800)
    assert broadcaster.errors == [("news_monid", "LaneProviderDown", 1800)]


@pytest.mark.asyncio
async def test_stage_is_bounded_by_wait_for(monkeypatch: pytest.MonkeyPatch) -> None:
    """D15: a wedged stage cannot push the synthesis it precedes."""
    monkeypatch.setattr(monid_news, "MONID_API_KEY", "monid_live_test")
    monkeypatch.setattr(monid_news, "MONID_STAGE_TIMEOUT_S", 0.01)

    async def slow(**_kwargs):
        await asyncio.Event().wait()  # never set: wait_for cancels it
        return {}

    monkeypatch.setattr(monid_news, "ingest_monid_news", slow)
    broadcaster = FakeBroadcaster()
    await monid_news.run_monid_stage(broadcaster, 1800)

    assert broadcaster.ok == []
    assert broadcaster.errors and broadcaster.errors[0][1] == "TimeoutError"


@pytest.mark.asyncio
async def test_every_search_carries_a_purpose(monkeypatch: pytest.MonkeyPatch) -> None:
    """AC10: `purpose` is the endpoint's documented ranking signal and is free."""
    monkeypatch.setattr(monid_news, "MONID_API_KEY", "monid_live_test")
    payloads: list[dict[str, Any]] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        payloads.append(json_body(request))
        return httpx.Response(200, json=_run_body(price=0, results=[]))

    async with _transport(handler) as client:
        await monid_news.search(client, "ECB interest rate decision", monid_news.LANE_NEWS, 720)

    query_params = payloads[0]["input"]["queryParams"]
    assert query_params["purpose"]
    assert query_params["domain_type"] == "news"
    # The year bounds are papers-only, and the endpoint rejects an undeclared key.
    assert set(query_params) == {"query", "domain_type", "purpose", "recency_minutes"}
    assert query_params["recency_minutes"] == 720


@pytest.mark.asyncio
async def test_cycle_totals_are_the_sum_of_lane_dicts(monkeypatch: pytest.MonkeyPatch) -> None:
    """AC14: the logged totals are sums, not whatever the last lane left behind."""
    monkeypatch.setattr(monid_news, "MONID_API_KEY", "monid_live_test")
    monkeypatch.setattr(monid_news, "PAPERS_AFTER_HOUR_UTC", 99)

    async def fake_lane(_client, _sb, lane, _queries, _kind, _now):
        if lane == monid_news.LANE_NEWS:
            return _lane_zero(searched=9, fetched=4, moving=1)
        return _lane_zero(searched=2, fetched=3, moving=0)

    monkeypatch.setattr(monid_news, "ingest_lane", fake_lane)
    counters = await monid_news.ingest_monid_news(sb_client=FakeSb(), http_client=httpx.AsyncClient(), now=NOW)

    assert counters["searched"] == 11
    assert counters["fetched"] == 7
    assert counters["moving"] == 1
    assert counters["cycle_seconds"] >= 0


@pytest.mark.asyncio
async def test_unconfigured_lane_never_touches_the_database(monkeypatch: pytest.MonkeyPatch) -> None:
    """AC13: the key check must precede the DB client, not follow it."""
    monkeypatch.setattr(monid_news, "MONID_API_KEY", "")

    class _Exploding:
        def table(self, _name: str) -> Any:
            raise AssertionError("the lane opened the database without a key")

        def rpc(self, _name: str, _params: dict[str, Any]) -> Any:
            raise AssertionError("the lane opened the database without a key")

    counters = await monid_news.ingest_monid_news(sb_client=_Exploding(), now=NOW)

    assert counters["fetched"] == 0
    assert counters["paused_lanes"] == []


# --------------------------------------------------- cost guard at every call site


@pytest.mark.asyncio
async def test_cost_violation_in_search_halts_and_skips_siblings(monkeypatch: pytest.MonkeyPatch) -> None:
    """A priced search must stop the lane, not become one more `searches_failed`."""
    monkeypatch.setattr(monid_news, "MONID_API_KEY", "monid_live_test")
    issued: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        payload = json_body(request)
        query = str((payload.get("input") or {}).get("queryParams", {}).get("query") or "")
        issued.append(query)
        if query == "two":
            return httpx.Response(200, json=_run_body(price=0.0033))
        return httpx.Response(200, json=_run_body(price=0, results=[]))

    async with _transport(handler) as client:
        with pytest.raises(monid_news.MonidCostViolation):
            await monid_news.ingest_lane(client, FakeSb(), monid_news.LANE_NEWS, ("one", "two", "three"), "news", NOW)

    assert issued == ["one", "two"]


@pytest.mark.asyncio
async def test_cost_violation_in_fetch_halts(monkeypatch: pytest.MonkeyPatch) -> None:
    """A priced fetch must halt before the ledger is marked spent."""
    monkeypatch.setattr(monid_news, "MONID_API_KEY", "monid_live_test")
    url = "https://e.com/a"

    async def handler(request: httpx.Request) -> httpx.Response:
        payload = json_body(request)
        if payload.get("endpoint") == "/free/search":
            return httpx.Response(
                200,
                json=_run_body(price=0, results=[{"url": url, "title": "T", "date": "2026-12-07T17:00:00Z"}]),
            )
        return httpx.Response(200, json=_run_body(price=0.0033))

    sb = FakeSb(reserved_by_lane={"news": [monid_news.canonical_url(url)]})
    async with _transport(handler) as client:
        with pytest.raises(monid_news.MonidCostViolation):
            await monid_news.ingest_lane(client, sb, monid_news.LANE_NEWS, ("q",), "news", NOW)

    assert not any(kind == "update" and payload.get("state") == "spent" for kind, payload in sb.writes)


@pytest.mark.asyncio
async def test_cost_violation_in_papers_halts(monkeypatch: pytest.MonkeyPatch) -> None:
    """The papers lane used to bypass the wrapper and never latch a halt."""
    monkeypatch.setattr(monid_news, "MONID_API_KEY", "monid_live_test")

    async def fake_lane(_client, _sb, lane, _queries, _kind, _now):
        if lane == monid_news.LANE_PAPERS:
            raise monid_news.MonidCostViolation("tinyfish/free/search reported price=0.0033")
        return _lane_zero()

    monkeypatch.setattr(monid_news, "ingest_lane", fake_lane)
    sb = FakeSb()
    with pytest.raises(monid_news.MonidCostViolation):
        await monid_news.ingest_monid_news(sb_client=sb, http_client=httpx.AsyncClient(), now=NOW)

    assert str(sb.state["news"]["halt_reason"]).startswith("papers:")


@pytest.mark.asyncio
async def test_papers_run_writes_last_papers_at(monkeypatch: pytest.MonkeyPatch) -> None:
    """AC9's other half: a papers run with zero stores must still latch the day."""
    monkeypatch.setattr(monid_news, "MONID_API_KEY", "monid_live_test")

    async def fake_lane(_client, _sb, _lane, _queries, _kind, _now):
        return _lane_zero(moving=0)

    monkeypatch.setattr(monid_news, "ingest_lane", fake_lane)
    sb = FakeSb()
    await monid_news.ingest_monid_news(sb_client=sb, http_client=httpx.AsyncClient(), now=NOW)

    assert any(
        isinstance(payload, dict) and payload.get("last_papers_at") == NOW.isoformat() for _kind, payload in sb.writes
    )


def test_report_health_names_the_paused_lane() -> None:
    """AC12: a paused lane must not report ok, and the entry names which lane."""
    broadcaster = FakeBroadcaster()
    monid_news._report_health(broadcaster, {"paused_lanes": ["papers", "news"], "paused": 1}, 1800)

    assert broadcaster.errors == [("news_monid", "LanePaused:news,papers", 1800)]
    assert broadcaster.ok == []


def test_store_clock_ignores_reddit_rows_for_news() -> None:
    """The news clock must not be kept alive by a reddit store in the same table."""
    sb = FakeSb(
        news_rows=[
            _news_row("Monid (r/spy)", NOW),
            _news_row("Monid (example.com)", NOW - timedelta(hours=2)),
        ]
    )

    assert monid_news.lane_store_clock(sb, "news") == NOW - timedelta(hours=2)
    assert monid_news.lane_store_clock(sb, "reddit") == NOW


def test_query_set_and_lane_quotas_are_pinned() -> None:
    """D2/D4: nine themes and the 750/50/200 split are the decision, not an accident."""
    assert len(monid_news.NEWS_QUERIES) == 9
    assert monid_news.LANE_QUOTAS == {
        monid_news.LANE_NEWS: 750,
        monid_news.LANE_REDDIT: 50,
        monid_news.LANE_PAPERS: 200,
    }

    sb = FakeSb()
    for lane in (monid_news.LANE_NEWS, monid_news.LANE_REDDIT, monid_news.LANE_PAPERS):
        monid_news.reserve(sb, lane, ["https://e.com/a"])

    assert [(params["p_lane"], params["p_quota"]) for _name, params in sb.rpc_calls] == [
        (monid_news.LANE_NEWS, 675),
        (monid_news.LANE_REDDIT, 45),
        (monid_news.LANE_PAPERS, 180),
    ]
