"""Tests for the Monid free-tier ingestion lane.

Red tests named in specs/monid-ingest/SPEC.md (v4):
    test_paid_endpoint_is_refused, test_zero_cost_required_when_field_absent,
    test_relative_and_absent_dates_normalise, test_reserve_is_atomic_under_concurrency,
    test_unvetted_rows_are_not_persisted_by_the_lane, test_malformed_date_is_rejected_before_batch_write,
    test_halt_survives_the_retention_prune, test_monid_stage_failure_does_not_mark_synthesis_healthy.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from ingest import monid_news
from trading.intraday_news_store import persist_intraday_news

NOW = datetime(2026, 12, 7, 18, 0, tzinfo=UTC)


# --------------------------------------------------------------------------- fakes


class _Query:
    """Chainable PostgREST builder that actually applies the filters the lane uses.

    The previous fake ignored `eq`/`limit`, so a per-lane assertion could not be written:
    every lane read returned the same rows and the test proved the opposite of the fix.
    """

    def __init__(self, rows: Any = None, sb: Any = None, name: str = "") -> None:
        self._rows = list(rows or [])
        self._sb = sb
        self._name = name
        self._filters: list[tuple[str, str, Any]] = []
        self._order: tuple[str, bool] | None = None
        self._limit: int | None = None

    def select(self, *_a: Any, **_k: Any) -> _Query:
        return self

    def eq(self, column: str, value: Any) -> _Query:
        self._filters.append(("eq", column, value))
        return self

    def like(self, column: str, pattern: Any) -> _Query:
        self._filters.append(("like", column, pattern))
        return self

    def in_(self, column: str, values: Any) -> _Query:
        self._filters.append(("in", column, list(values)))
        return self

    def lt(self, column: str, value: Any) -> _Query:
        self._filters.append(("lt", column, value))
        return self

    def order(self, column: str, desc: bool = False) -> _Query:
        self._order = (column, bool(desc))
        return self

    def limit(self, count: int) -> _Query:
        self._limit = int(count)
        return self

    def update(self, payload: dict[str, Any], **_k: Any) -> _Query:
        if self._sb is not None:
            self._sb.writes.append(("update", dict(payload)))
        return self

    def delete(self, **_k: Any) -> _Query:
        if self._sb is not None:
            self._sb.writes.append(("delete", None))
        return self

    def upsert(self, payload: dict[str, Any], **_k: Any) -> _Query:
        if self._sb is not None:
            self._sb.writes.append(("upsert", dict(payload)))
            if payload.get("lane"):
                self._sb.merge_state(payload)
        return self

    def _rows_now(self) -> list[dict[str, Any]]:
        rows = list(self._rows)
        for op, column, value in self._filters:
            if op == "eq":
                rows = [row for row in rows if str(row.get(column)) == str(value)]
            elif op == "in":
                rows = [row for row in rows if row.get(column) in value]
            elif op == "lt":
                rows = [row for row in rows if row.get(column) is not None and str(row.get(column)) < str(value)]
            elif op == "like":
                pattern = "".join(".*" if char in "*%" else re.escape(char) for char in str(value))
                matcher = re.compile("^" + pattern + "$")
                rows = [row for row in rows if matcher.match(str(row.get(column) or ""))]
        if self._order is not None:
            column, desc = self._order
            rows = sorted(rows, key=lambda row: str(row.get(column) or ""), reverse=desc)
        if self._limit is not None:
            rows = rows[: self._limit]
        return rows

    def execute(self) -> SimpleNamespace:
        return SimpleNamespace(data=self._rows_now())


class FakeSb:
    """Lane-keyed state, a controllable intraday_news table, and recorded rpc calls."""

    def __init__(
        self,
        lane_rows: list[dict[str, Any]] | None = None,
        reserved: list[str] | None = None,
        reserved_by_lane: dict[str, list[str]] | None = None,
        news_rows: list[dict[str, Any]] | None = None,
    ) -> None:
        self.state: dict[str, dict[str, Any]] = {}
        for row in lane_rows or []:
            if row.get("lane"):
                self.state[str(row["lane"])] = dict(row)
        self.news_rows = list(news_rows or [])
        self._reserved = list(reserved or [])
        self._reserved_by_lane = dict(reserved_by_lane or {})
        self.writes: list[tuple[str, Any]] = []
        self.rpc_name: str | None = None
        self.rpc_params: dict[str, Any] = {}
        self.rpc_calls: list[tuple[str, dict[str, Any]]] = []

    def merge_state(self, payload: dict[str, Any]) -> None:
        lane = str(payload.get("lane") or "")
        if lane:
            self.state.setdefault(lane, {}).update(payload)

    def table(self, name: str) -> _Query:
        if name == "monid_lane_state":
            return _Query(list(self.state.values()), self, name)
        if name == "intraday_market_news":
            return _Query(self.news_rows, self, name)
        return _Query([], self, name)

    def rpc(self, name: str, params: dict[str, Any]) -> _Query:
        self.rpc_name = name
        self.rpc_params = params
        self.rpc_calls.append((name, dict(params)))
        lane = str(params.get("p_lane") or "")
        return _Query(self._reserved_by_lane.get(lane, self._reserved), self, "rpc")


class FakeBroadcaster:
    def __init__(self) -> None:
        self.ok: list[tuple[str, int | None]] = []
        self.errors: list[tuple[str, str, int | None]] = []

    def record_loop_ok(self, lane: str, interval_seconds: int | None = None) -> None:
        self.ok.append((lane, interval_seconds))

    def record_loop_error(self, lane: str, error_type: str, interval_seconds: int | None = None) -> None:
        self.errors.append((lane, error_type, interval_seconds))


def _transport(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler), timeout=5.0)


def _run_body(price: Any = 0, *, results: list[dict[str, Any]] | None = None, cost: Any = "absent") -> dict:
    body: dict[str, Any] = {
        "runId": "01TEST",
        "status": "COMPLETED",
        "providerResponse": {"httpStatus": 200},
        "output": {"results": results or []},
    }
    if price is not None:
        body["price"] = {"type": "PER_CALL", "amount": {"value": price, "currency": "USD"}}
    if cost != "absent":
        body["cost"] = {"value": cost, "currency": "USD"}
    return body


# ------------------------------------------------------------------- spend guard


@pytest.mark.asyncio
async def test_paid_endpoint_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    """AC5: a pair outside the $0 allowlist raises before any request is made."""
    monkeypatch.setattr(monid_news, "MONID_API_KEY", "monid_live_test")
    calls: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(200, json=_run_body())

    async with _transport(handler) as client:
        with pytest.raises(monid_news.MonidEndpointNotAllowed):
            await monid_news.run_endpoint(client, "apify", "/apidojo/tweet-scraper", {"body": {}})

    assert calls == []


@pytest.mark.asyncio
async def test_zero_cost_required_when_field_absent(monkeypatch: pytest.MonkeyPatch) -> None:
    """AC4: a missing price is a violation, not an assumption of free."""
    monkeypatch.setattr(monid_news, "MONID_API_KEY", "monid_live_test")

    async def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_run_body(price=None))

    async with _transport(handler) as client:
        with pytest.raises(monid_news.MonidCostViolation):
            await monid_news.run_endpoint(client, "tinyfish", "/free/search", {"queryParams": {"query": "x"}})


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "body",
    [
        _run_body(price=0.0033),
        _run_body(price=0, cost=0.0033),
        {**_run_body(price=0), "billing": {"actualCost": {"value": 3300, "unit": "MICRO_DOLLAR"}}},
    ],
)
async def test_nonzero_spend_raises(monkeypatch: pytest.MonkeyPatch, body: dict) -> None:
    monkeypatch.setattr(monid_news, "MONID_API_KEY", "monid_live_test")

    async def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=body)

    async with _transport(handler) as client:
        with pytest.raises(monid_news.MonidCostViolation):
            await monid_news.run_endpoint(client, "tinyfish", "/free/search", {"queryParams": {"query": "x"}})


@pytest.mark.asyncio
async def test_free_run_returns_output_and_accepts_absent_cost(monkeypatch: pytest.MonkeyPatch) -> None:
    """The real sync response carries no `cost` key at all (verified live)."""
    monkeypatch.setattr(monid_news, "MONID_API_KEY", "monid_live_test")

    async def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_run_body(price=0, results=[{"url": "https://e.com/a"}]))

    async with _transport(handler) as client:
        result = await monid_news.run_endpoint(client, "tinyfish", "/free/search", {"queryParams": {"query": "x"}})

    assert result["output"]["results"][0]["url"] == "https://e.com/a"


# ------------------------------------------------------------------ date handling


def test_relative_and_absent_dates_normalise() -> None:
    """AC6: relative resolves against the clock; absent uses the window start, not `now`."""
    window_start = NOW - timedelta(minutes=45)

    relative = monid_news.parse_published("10 hours ago", NOW, window_start, 0)
    assert relative is not None
    assert abs((NOW - datetime.fromisoformat(relative)) - timedelta(hours=10)) < timedelta(minutes=30)

    absent = monid_news.parse_published("", NOW, window_start, 3)
    assert absent is not None
    assert datetime.fromisoformat(absent) == window_start + timedelta(seconds=3)


def test_old_and_future_dates_dropped() -> None:
    window_start = NOW - timedelta(minutes=60)
    assert monid_news.parse_published("2026-12-01T00:00:00Z", NOW, window_start, 0) is None
    assert monid_news.parse_published("2027-06-01T00:00:00Z", NOW, window_start, 0) is None


def test_unparseable_date_drops_the_item() -> None:
    """A date that is present but unreadable must never be re-stamped as fresh."""
    window_start = NOW - timedelta(minutes=60)
    item, reason = monid_news._candidate(
        {"url": "https://e.com/x", "title": "T", "date": "sometime last week", "snippet": "s"},
        NOW,
        window_start,
        0,
    )
    assert item is None
    assert reason == "date"


def test_rfc2822_date_is_parsed() -> None:
    window_start = NOW - timedelta(minutes=60)
    item, _reason = monid_news._candidate(
        {"url": "https://e.com/x", "title": "T", "date": "Mon, 07 Dec 2026 15:39:00 GMT", "snippet": "s"},
        NOW,
        window_start,
        0,
    )
    assert item is not None
    assert item["published_at"].startswith("2026-12-07T15:39:00")


def test_candidate_truncates_summary() -> None:
    """AC11: a 45k-char body cannot become a 45k-char row."""
    item, _reason = monid_news._candidate(
        {"url": "https://e.com/x", "title": "T", "date": "2026-12-07T17:00:00Z", "snippet": "x" * 50_000},
        NOW,
        NOW - timedelta(minutes=60),
        0,
    )
    assert item is not None
    assert len(item["summary"]) == monid_news.SUMMARY_CHARS


@pytest.mark.asyncio
async def test_http_error_does_not_halt_the_lane(monkeypatch: pytest.MonkeyPatch) -> None:
    """A 429/401 body carries no price; it must be a lane error, never a cost violation."""
    monkeypatch.setattr(monid_news, "MONID_API_KEY", "monid_live_test")

    async def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"code": 429, "message": "Rate limited on discover. Retry after 12s."})

    async with _transport(handler) as client:
        with pytest.raises(monid_news.MonidLaneError) as exc:
            await monid_news.run_endpoint(client, "tinyfish", "/free/search", {"queryParams": {"query": "x"}})

    assert not isinstance(exc.value, monid_news.MonidCostViolation)
    assert "429" in str(exc.value)


@pytest.mark.asyncio
async def test_failed_run_does_not_halt_the_lane(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(monid_news, "MONID_API_KEY", "monid_live_test")

    async def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"runId": "01X", "status": "FAILED", "reason": "pipeline crash"})

    async with _transport(handler) as client:
        with pytest.raises(monid_news.MonidLaneError) as exc:
            await monid_news.run_endpoint(client, "tinyfish", "/free/search", {"queryParams": {"query": "x"}})

    assert not isinstance(exc.value, monid_news.MonidCostViolation)


@pytest.mark.asyncio
async def test_redirect_keeps_body_under_the_requested_url(monkeypatch: pytest.MonkeyPatch) -> None:
    """`final_url` differing from the requested URL must not orphan the body."""
    monkeypatch.setattr(monid_news, "MONID_API_KEY", "monid_live_test")

    async def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json=_run_body(
                price=0,
                results=[
                    {
                        "url": "https://e.com/article",
                        "final_url": "https://www.e.com/article",
                        "text": "body",
                    }
                ],
            ),
        )

    async with _transport(handler) as client:
        bodies = await monid_news.fetch_bodies(client, ["https://e.com/article"])

    assert bodies == {"https://e.com/article": "body"}


@pytest.mark.asyncio
async def test_reddit_lane_calls_the_sft_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    """The reddit lane must not spend its quota on a duplicate web search."""
    monkeypatch.setattr(monid_news, "MONID_API_KEY", "monid_live_test")
    seen: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json_body(request)["endpoint"])
        return httpx.Response(200, json=_run_body(price=0, results=[]))

    async with _transport(handler) as client:
        await monid_news.search(client, "SPY", monid_news.LANE_REDDIT, 720)

    assert seen == ["/free/reddit/search"]


@pytest.mark.asyncio
async def test_papers_lane_scopes_by_publication_year(monkeypatch: pytest.MonkeyPatch) -> None:
    """The endpoint rejects `recency_minutes` for research_paper and accepts year bounds only.

    The lane shipped sending the freshness window for every domain type, so every papers
    search answered HTTP 400 and the lane never stored a row (ledger: 0 papers, 5 days).
    """
    monkeypatch.setattr(monid_news, "MONID_API_KEY", "monid_live_test")
    payloads: list[dict[str, Any]] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        payloads.append(json_body(request))
        return httpx.Response(200, json=_run_body(price=0, results=[]))

    async with _transport(handler) as client:
        await monid_news.search(client, monid_news.PAPERS_QUERY, monid_news.LANE_PAPERS, 720, now=NOW)

    query_params = payloads[0]["input"]["queryParams"]
    assert query_params["domain_type"] == "research_paper"
    # The endpoint's `queryParams` rejects a key it does not declare for that corpus, so the
    # parameter set is pinned exactly rather than by absence only.
    assert set(query_params) == {"query", "domain_type", "purpose", "pub_year_min", "pub_year_max"}
    # Years come from the cycle clock that was passed in, not from the wall clock.
    assert query_params["pub_year_min"] == 2025
    assert query_params["pub_year_max"] == 2026
    assert all(isinstance(query_params[key], int) for key in ("pub_year_min", "pub_year_max"))


# ----------------------------------------------------------------------- ledger


def test_knowledge_rows_keep_a_pre_2015_stamp() -> None:
    """Papers are a knowledge corpus: the corpus assumption dates them, never the news window."""
    item, reason = monid_news._candidate(
        {"url": "https://www.nber.org/papers/w33501", "title": "Overlapping factor momentum", "year": 2025},
        NOW,
        NOW - timedelta(minutes=720),
        0,
        knowledge=True,
    )

    assert reason == ""
    assert item is not None
    assert item["published_at"].startswith("2015-01-01")
    assert item["source"].startswith("Monid paper (")


def test_knowledge_rows_ignore_a_publisher_date() -> None:
    """The assumption is stated, so a stray old-or-new date must not change the stamp."""
    item, reason = monid_news._candidate(
        {"url": "https://arxiv.org/abs/2501.00001", "title": "Momentum crashes", "date": "2019-04-01"},
        NOW,
        NOW - timedelta(minutes=720),
        0,
        knowledge=True,
    )

    assert reason == ""
    assert item is not None
    assert item["published_at"].startswith("2015-01-01")


@pytest.mark.asyncio
async def test_papers_lane_persists_knowledge_choice(monkeypatch: pytest.MonkeyPatch) -> None:
    """Papers must reach the store under their own choice, never the market-moving allowlist."""
    monkeypatch.setattr(monid_news, "MONID_API_KEY", "monid_live_test")
    captured: dict[str, Any] = {}

    async def fake_persist(items, sb_client=None, only_choices=None, forced_choice=None):
        captured.update(items=items, only_choices=only_choices, forced_choice=forced_choice)
        return len(items)

    monkeypatch.setattr(monid_news, "persist_intraday_news", fake_persist)

    async def handler(request: httpx.Request) -> httpx.Response:
        if json_body(request)["endpoint"] == "/free/search":
            row = {"url": "https://www.nber.org/papers/w33501", "title": "Overlapping factor momentum", "year": 2025}
            return httpx.Response(200, json=_run_body(price=0, results=[row]))
        return httpx.Response(
            200, json=_run_body(price=0, results=[{"url": "https://www.nber.org/papers/w33501", "text": "body"}])
        )

    sb = FakeSb(reserved=["https://www.nber.org/papers/w33501"])
    async with _transport(handler) as client:
        counters = await monid_news.ingest_lane(
            client, sb, monid_news.LANE_PAPERS, (monid_news.PAPERS_QUERY,), monid_news.LANE_PAPERS, NOW
        )

    assert captured["forced_choice"] == "RESEARCH_CLAIM"
    assert captured["only_choices"] is None
    assert captured["items"][0]["published_at"].startswith("2015-01-01")
    assert counters["moving"] == 1


def test_news_rows_with_an_old_date_are_still_dropped() -> None:
    """The 24-hour gate still binds the news lane."""
    old = (NOW - timedelta(days=3)).isoformat()
    item, reason = monid_news._candidate(
        {"url": "https://e.com/a", "title": "Three-day-old wire story", "date": old},
        NOW,
        NOW - timedelta(minutes=720),
        0,
    )

    assert item is None
    assert reason == "date"


def test_reserve_uses_ninety_percent_quota_and_returns_only_reserved() -> None:
    """AC1/AC3: the RPC is the only authority on what may be fetched."""
    sb = FakeSb(reserved=["https://e.com/a"])
    reserved = monid_news.reserve(sb, monid_news.LANE_NEWS, ["https://e.com/a", "https://e.com/b"])

    assert reserved == ["https://e.com/a"]
    assert sb.rpc_name == "monid_reserve"
    assert sb.rpc_params["p_quota"] == int(monid_news.LANE_QUOTAS[monid_news.LANE_NEWS] * 0.9)


@pytest.mark.asyncio
async def test_halt_short_circuits_without_http(monkeypatch: pytest.MonkeyPatch) -> None:
    """AC4: a halted lane never reaches the network."""
    monkeypatch.setattr(monid_news, "MONID_API_KEY", "monid_live_test")
    calls: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(200, json=_run_body())

    sb = FakeSb(lane_rows=[{"lane": "news", "halted_at": "2026-12-07T12:00:00Z", "halt_reason": "cost"}])
    async with _transport(handler) as client:
        counters = await monid_news.ingest_monid_news(sb_client=sb, http_client=client, now=NOW)

    assert counters["halted"] == 1
    assert calls == []


@pytest.mark.asyncio
async def test_unconfigured_lane_makes_no_calls(monkeypatch: pytest.MonkeyPatch) -> None:
    """AC9: no key means no lane — no HTTP call and no health record."""
    monkeypatch.setattr(monid_news, "MONID_API_KEY", "")
    calls: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(200, json=_run_body())

    async with _transport(handler) as client:
        counters = await monid_news.ingest_monid_news(sb_client=FakeSb(), http_client=client, now=NOW)

    assert counters["fetched"] == 0
    assert calls == []


# --------------------------------------------------------------------- end to end


@pytest.mark.asyncio
async def test_lane_persists_market_moving_only_and_marks_ledger(monkeypatch: pytest.MonkeyPatch) -> None:
    """AC7/AC11/AC12: only MARKET_MOVING is requested, bodies are truncated, ledger is marked."""
    monkeypatch.setattr(monid_news, "MONID_API_KEY", "monid_live_test")

    captured: dict[str, Any] = {}

    async def fake_persist(items, sb_client=None, only_choices=None, **_kwargs):
        captured["items"] = items
        captured["only_choices"] = only_choices
        return 1

    monkeypatch.setattr(monid_news, "persist_intraday_news", fake_persist)

    url = "https://e.com/article"
    body = "B" * 50_000

    async def handler(request: httpx.Request) -> httpx.Response:
        payload = json_body(request)
        if "queryParams" in payload.get("input", {}):
            return httpx.Response(
                200,
                json=_run_body(
                    price=0,
                    results=[
                        {
                            "url": url,
                            "title": "Fed holds rates",
                            "publisher": "example.com",
                            "snippet": "s",
                            "date": "2026-12-07T17:30:00Z",
                        }
                    ],
                ),
            )
        return httpx.Response(200, json=_run_body(price=0, results=[{"url": url, "text": body}]))

    sb = FakeSb(reserved=[monid_news.canonical_url(url)])
    async with _transport(handler) as client:
        counters = await monid_news.ingest_lane(client, sb, monid_news.LANE_NEWS, ("one query",), "news", NOW)

    assert captured["only_choices"] == ("MARKET_MOVING",)
    assert len(captured["items"]) == 1
    assert len(captured["items"][0]["summary"]) == monid_news.SUMMARY_CHARS
    assert captured["items"][0]["source"].startswith("Monid (")
    assert counters["fetched"] == 1
    assert counters["moving"] == 1
    assert any(kind == "update" and payload.get("state") == "spent" for kind, payload in sb.writes)


def json_body(request: httpx.Request) -> dict:
    import json

    return json.loads(request.content.decode() or "{}")


def _lane_zero(**overrides: Any) -> dict[str, Any]:
    counters: dict[str, Any] = {key: 0 for key in monid_news.LANE_COUNTER_KEYS}
    counters["ran"] = 1
    counters.update(overrides)
    return counters


def _news_row(source: str, when: datetime) -> dict[str, Any]:
    return {"source": source, "created_at": when.isoformat()}


# ------------------------------------------------------------------- store guard


@pytest.mark.asyncio
async def test_unvetted_rows_are_not_persisted_by_the_lane(monkeypatch: pytest.MonkeyPatch) -> None:
    """D10: with Jev vetting off, rows arrive as UNVETTED and must still be dropped."""
    monkeypatch.setenv("INTRADAY_NEWS_JEV_VETTING", "false")
    upserts: list[Any] = []

    class _CatchAll(_Query):
        def upsert(self, payload: Any, **_k: Any) -> _Query:
            upserts.append(payload)
            return self

    class _StoreSb:
        def table(self, _name: str) -> _Query:
            return _CatchAll([], [])

    stored = await persist_intraday_news(
        [{"headline": "Fed holds", "source": "Monid (example.com)", "published_at": NOW.isoformat()}],
        sb_client=_StoreSb(),
        only_choices=("MARKET_MOVING",),
    )

    assert stored == 0
    assert upserts == []


# ------------------------------------------------------- health / failure isolation


@pytest.mark.asyncio
async def test_monid_stage_failure_does_not_mark_synthesis_healthy(monkeypatch: pytest.MonkeyPatch) -> None:
    """AC8: a lane failure is recorded under news_monid only and never propagates."""
    monkeypatch.setattr(monid_news, "MONID_API_KEY", "monid_live_test")

    async def boom(**_kwargs):
        raise RuntimeError("lane exploded")

    monkeypatch.setattr(monid_news, "ingest_monid_news", boom)
    broadcaster = FakeBroadcaster()

    await monid_news.run_monid_stage(broadcaster, 1800)

    assert broadcaster.ok == []
    assert broadcaster.errors == [("news_monid", "RuntimeError", 1800)]


@pytest.mark.asyncio
async def test_unconfigured_lane_records_no_health(monkeypatch: pytest.MonkeyPatch) -> None:
    """AC9: no key means the lane is invisible, not a false green."""
    monkeypatch.setattr(monid_news, "MONID_API_KEY", "")
    broadcaster = FakeBroadcaster()

    await monid_news.run_monid_stage(broadcaster, 1800)

    assert broadcaster.ok == []
    assert broadcaster.errors == []
