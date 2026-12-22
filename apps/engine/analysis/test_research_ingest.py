"""Tests for last30days research ingest: claims, brief, receipts, dedupe."""

from __future__ import annotations

from typing import Any

from analysis.research_ingest import (
    BRIEF_CHOICE,
    CLAIM_CHOICE,
    claim_hash,
    content_hash,
    ingest_research_payload,
    persist_raw_articles,
    raw_item_hash,
)


class _Resp:
    def __init__(self, data: list[dict[str, Any]]):
        self.data = data


class FakeTable:
    def __init__(self, name: str, select_data: list[dict[str, Any]]):
        self.name = name
        self.select_data = list(select_data)
        self.upserts: list[dict[str, Any]] = []
        self._mode = "select"

    def select(self, *_a, **_k):
        self._mode = "select"
        return self

    def eq(self, *_a, **_k):
        return self

    def gte(self, *_a, **_k):
        return self

    def in_(self, *_a, **_k):
        return self

    def order(self, *_a, **_k):
        return self

    def limit(self, *_a, **_k):
        return self

    def upsert(self, rows, on_conflict=None, **kwargs):
        self._mode = "upsert"
        self._last_batch = list(rows)
        self.upserts.append({"rows": list(rows), "on_conflict": on_conflict, "kwargs": kwargs})
        return self

    def execute(self):
        # Upserts echo the batch back, like PostgREST's return=representation.
        return _Resp(self.select_data if self._mode == "select" else getattr(self, "_last_batch", []))


class FakeSB:
    def __init__(self, select_map: dict[str, list[dict[str, Any]]] | None = None):
        self.select_map = select_map or {}
        self.tables: dict[str, FakeTable] = {}

    def table(self, name: str) -> FakeTable:
        if name not in self.tables:
            self.tables[name] = FakeTable(name, self.select_map.get(name, []))
        return self.tables[name]

    def rows(self, name: str) -> list[dict[str, Any]]:
        return [r for call in self.tables[name].upserts for r in call["rows"]]


def _claim(text: str, urls: list[str], **kw: Any) -> dict[str, Any]:
    return {"text": text, "support_urls": urls, "tickers": ["SPY"], "relevance": 82.0, "source": "r/options", **kw}


def _payload(**kw: Any) -> dict[str, Any]:
    payload = {
        "run_id": "run-1",
        "slot": "11:00",
        "topic": "SPY positioning",
        "brief_markdown": "Retail is long into opex.",
        "source_status": {"reddit": "ok"},
        "claims": [_claim("Retail flow pinned long 590 into opex", ["https://r/1"])],
        "items": [
            {
                "source": "r/options",
                "url": "https://r/1",
                "author": "u/x",
                "title": "0DTE thread",
                "body": "we are long 590",
                "published_at": "2026-11-30T15:00:00Z",
            }
        ],
    }
    payload.update(kw)
    return payload


def test_stores_brief_claims_and_raw_receipts():
    sb = FakeSB()

    result = ingest_research_payload(_payload(), sb_client=sb)

    assert result == {"status": "ok", "claims_stored": 1, "duplicates": 0, "raw_stored": 1}

    news = sb.rows("intraday_market_news")
    brief = next(r for r in news if r["jev_choice"] == BRIEF_CHOICE)
    claim = next(r for r in news if r["jev_choice"] == CLAIM_CHOICE)
    assert brief["headline"].startswith("Community scan 11:00 ET")
    assert brief["summary"] == "Retail is long into opex."
    assert claim["headline"] == "Retail flow pinned long 590 into opex"
    assert claim["source_id_hash"] == claim_hash("Retail flow pinned long 590 into opex")
    assert claim["metadata"]["support_urls"] == ["https://r/1"]
    assert claim["metadata"]["support_hashes"] == [raw_item_hash("https://r/1", "r/options", "0DTE thread")]

    raw = sb.rows("intraday_news_raw")
    assert len(raw) == 1
    assert raw[0]["body"] == "we are long 590"
    assert raw[0]["content_hash"] == content_hash("we are long 590")
    assert raw[0]["run_id"] == "run-1"

    runs = sb.rows("research_runs")
    assert runs[-1]["claim_count"] == 1 and runs[-1]["status"] == "ok"


def test_suppresses_exact_duplicate_claim():
    existing = {
        "source_id_hash": claim_hash("Retail flow pinned long 590 into opex"),
        "headline": "Retail flow pinned long 590 into opex",
        "metadata": {"support_urls": ["https://r/1"]},
    }
    sb = FakeSB({"intraday_market_news": [existing]})

    result = ingest_research_payload(_payload(), sb_client=sb)

    assert result["claims_stored"] == 0
    assert result["duplicates"] == 1


def test_suppresses_claim_reworded_on_the_same_evidence():
    existing = {
        "source_id_hash": "other",
        "headline": "Retail flow is pinned long 590 into opex expiry",
        "metadata": {"support_urls": ["https://r/1", "https://r/2"]},
    }
    sb = FakeSB({"intraday_market_news": [existing]})

    result = ingest_research_payload(_payload(), sb_client=sb)

    assert result["claims_stored"] == 0
    assert result["duplicates"] == 1


def test_suppresses_paraphrase_with_new_supporting_url():
    existing = {
        "source_id_hash": "other",
        "headline": "Retail flow pinned long 590 into opex",
        "metadata": {"support_urls": ["https://r/1"]},
    }
    sb = FakeSB({"intraday_market_news": [existing]})

    payload = _payload(
        claims=[_claim("Retail flow is pinned long 590 into opex", ["https://r/9"])],
        items=[{"source": "r/options", "url": "https://r/9", "body": "long", "title": "t"}],
    )
    result = ingest_research_payload(payload, sb_client=sb)

    assert result["claims_stored"] == 0
    assert result["duplicates"] == 1


def test_keeps_claim_that_adds_evidence():
    existing = {
        "source_id_hash": "other",
        "headline": "Something unrelated entirely about Fed minutes",
        "metadata": {"support_urls": ["https://r/1"]},
    }
    sb = FakeSB({"intraday_market_news": [existing]})

    payload = _payload(
        claims=[_claim("Dealer gamma flip sits at 585", ["https://r/9"])],
        items=[{"source": "r/options", "url": "https://r/9", "body": "gamma", "title": "t"}],
    )
    result = ingest_research_payload(payload, sb_client=sb)

    assert result["claims_stored"] == 1
    assert result["duplicates"] == 0


def test_raw_versions_differ_when_body_changes():
    item = {"source": "r/wallstreetbets", "url": "https://r/7", "title": "thread", "body": "first"}
    sb = FakeSB()
    ingest_research_payload(_payload(items=[item], claims=[]), sb_client=sb)

    edited = {**item, "body": "first, plus a reply"}
    ingest_research_payload(_payload(run_id="run-2", items=[edited], claims=[]), sb_client=sb)

    bodies = [r["body"] for r in sb.rows("intraday_news_raw")]
    hashes = {r["content_hash"] for r in sb.rows("intraday_news_raw")}
    assert bodies == ["first", "first, plus a reply"]
    assert len(hashes) == 2
    assert sb.tables["intraday_news_raw"].upserts[0]["on_conflict"] == "source_id_hash,content_hash"


def test_empty_run_still_writes_brief_and_run_row():
    sb = FakeSB()

    result = ingest_research_payload(_payload(claims=[], items=[]), sb_client=sb)

    assert result["claims_stored"] == 0
    run = sb.rows("research_runs")[-1]
    assert run["status"] == "empty"
    assert any(r["jev_choice"] == BRIEF_CHOICE for r in sb.rows("intraday_market_news"))


def test_claim_hash_ignores_whitespace_and_case():
    assert claim_hash("Fed  cuts rates ") == claim_hash("fed cuts rates")


def _stored(claim_text: str, urls: list[str], run_id: str = "old-run") -> dict[str, Any]:
    return {
        "source_id_hash": claim_hash(claim_text),
        "headline": "an entirely different stored sentence about liquidity",
        "metadata": {"run_id": run_id, "support_urls": urls},
    }


def test_url_set_equality_suppresses_even_when_wording_differs():
    sb = FakeSB({"intraday_market_news": [_stored("x", ["https://a.com/1", "https://b.com/2"])]})
    payload = _payload(
        claims=[_claim("Dealers are long gamma above 588 into the close", ["https://a.com/1", "https://b.com/2"])],
        items=[],
    )

    result = ingest_research_payload(payload, sb_client=sb)

    assert result["claims_stored"] == 0 and result["duplicates"] == 1


def test_url_subset_with_two_sources_suppresses():
    sb = FakeSB({"intraday_market_news": [_stored("x", ["https://a.com/1", "https://b.com/2", "https://c.com/3"])]})
    payload = _payload(
        claims=[_claim("Dealers are long gamma above 588 into the close", ["https://a.com/1", "https://b.com/2"])],
        items=[],
    )

    assert ingest_research_payload(payload, sb_client=sb)["duplicates"] == 1


def test_single_shared_source_is_new_analysis_not_a_duplicate():
    sb = FakeSB({"intraday_market_news": [_stored("x", ["https://a.com/1", "https://b.com/2", "https://c.com/3"])]})
    payload = _payload(
        claims=[_claim("Dealers are long gamma above 588 into the close", ["https://a.com/1"])],
        items=[],
    )

    result = ingest_research_payload(payload, sb_client=sb)

    assert result["claims_stored"] == 1 and result["duplicates"] == 0


def test_url_comparison_ignores_tracking_params_fragments_and_trailing_slashes():
    sb = FakeSB({"intraday_market_news": [_stored("x", ["https://a.com/thread/1"])]})
    payload = _payload(
        claims=[
            _claim("Follow-on take on the same thread with fresh wording", ["https://A.com/thread/1/?utm_source=x#top"])
        ],
        items=[],
    )

    assert ingest_research_payload(payload, sb_client=sb)["duplicates"] == 1


def test_non_finite_relevance_falls_back_to_neutral():
    sb = FakeSB()
    payload = _payload(claims=[_claim("Gamma flip sits at 585 today", ["https://a.com/1"], relevance=float("nan"))])

    result = ingest_research_payload(payload, sb_client=sb)

    assert result["claims_stored"] == 1
    assert sb.rows("intraday_market_news")[0]["jev_confidence"] == 50.0


def test_punctuation_only_claim_is_skipped():
    sb = FakeSB()
    payload = _payload(claims=[_claim("!!! --- ;;;", ["https://a.com/1"])])

    assert ingest_research_payload(payload, sb_client=sb)["claims_stored"] == 0


def test_reingest_same_run_does_not_zero_its_own_counts():
    sb = FakeSB()
    first = ingest_research_payload(_payload(), sb_client=sb)

    sb.select_map["intraday_market_news"] = [
        {
            "source_id_hash": claim_hash("Retail flow pinned long 590 into opex"),
            "headline": "Retail flow pinned long 590 into opex",
            "metadata": {"run_id": "run-1", "support_urls": ["https://r/1"]},
        }
    ]
    second = ingest_research_payload(_payload(), sb_client=sb)

    assert first["claims_stored"] == 1
    # Own rows are excluded from dedupe, so a retry re-upserts instead of reporting empty
    assert second["claims_stored"] == 1


def test_oversized_payload_fails_without_writing_claims():
    sb = FakeSB()
    huge = [{"source": "r/x", "url": f"https://a.com/{i}", "body": "x" * 60000, "title": "t"} for i in range(60)]

    result = ingest_research_payload(_payload(items=huge), sb_client=sb)

    assert result["status"] == "failed"
    assert result["claims_stored"] == 0
    assert "intraday_market_news" not in sb.tables


def test_claims_are_capped_per_run():
    sb = FakeSB()
    texts = [
        "Dealers are long gamma above 588 into the close",
        "Implied vol has collapsed to the 12th percentile for the year",
        "Retail call buying concentrated in the 600 strike weekly expiry",
        "Breadth is narrowing with equal weight lagging cap weight by 3%",
        "Term structure inverted with front month bid over back month",
        "Put skew steepening as hedgers pay up for downside protection",
        "Overnight futures volume thin relative to the twenty day average",
        "Market makers carrying record short vega into the monthly expiry",
        "Vanna and charm flows positive if we close above the flip level",
        "Cross asset correlation breaking down between bonds and equities",
        "Dividend capture demand lifting the utilities sector bid",
        "Small cap underperformance continuing for the ninth straight week",
        "Sector rotation into energy accelerating after the crude spike",
        "Borrow costs tightening in the crowded short names once again",
        "Earnings revisions breadth improving outside of megacap technology",
        "Auction concession building ahead of the thirty year bond sale",
        "Funding markets showing year end pressure in the repo complex",
        "Credit spreads stable despite the equity drawdown last week",
        "Volatility risk premium elevated relative to realized dispersion",
        "Dispersion trades crowded as single stock correlation collapses",
        "Macro hedge funds adding tail protection through the December line",
        "Dealer inventory imbalanced long puts from last weeks liquidation",
        "Passive inflows still positive despite the risk off tape recently",
        "Retail margin balances at the highest level since the spring peak",
        "New issue supply absorbing demand in the high yield complex now",
    ]
    claims = [_claim(t, [f"https://a.com/{i}"]) for i, t in enumerate(texts)]

    result = ingest_research_payload(_payload(claims=claims), sb_client=sb)

    assert result["claims_stored"] == 25


def test_write_failure_marks_run_partial():
    class Boom(FakeSB):
        def table(self, name):
            table = super().table(name)
            if name == "intraday_news_raw":
                table.upsert = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
            return table

    sb = Boom()
    result = ingest_research_payload(_payload(), sb_client=sb)

    assert result["status"] == "partial"
    assert sb.rows("research_runs")[-1]["status"] == "partial"


def test_two_sources_sharing_a_url_keep_separate_receipts():
    item = {"url": "https://news.example/a", "body": "same text", "title": "t"}
    sb = FakeSB()
    payload = _payload(
        claims=[],
        items=[{**item, "source": "r/options", "author": "u/a"}, {**item, "source": "@macro", "author": "macro"}],
    )

    ingest_research_payload(payload, sb_client=sb)

    rows = sb.rows("intraday_news_raw")
    assert len(rows) == 2
    assert {r["source"] for r in rows} == {"r/options", "@macro"}
    assert len({r["source_id_hash"] for r in rows}) == 2


def test_raw_count_reports_only_rows_actually_inserted():
    class DuplicateEverything(FakeSB):
        def table(self, name):
            table = super().table(name)
            if name == "intraday_news_raw":
                table.upsert = lambda *a, **k: type("Q", (), {"execute": lambda self: _Resp([])})()
            return table

    sb = DuplicateEverything()
    result = ingest_research_payload(_payload(), sb_client=sb)

    assert result["raw_stored"] == 0
    assert sb.rows("research_runs")[-1]["raw_count"] == 0


def test_raw_receipt_count_update_omits_required_columns_absent_from_partial_row():
    # PostgREST checks NOT NULL before resolving ON CONFLICT; a partial upsert without
    # default_to_null=False sends slot=None and fails even though run_id already exists.
    sb = FakeSB()
    item = {"source": "Firecrawl (example.com)", "url": "https://example.com/a", "title": "t", "body": "body"}

    assert persist_raw_articles("run-raw", "Firecrawl archive", [item], sb_client=sb) == 1

    upserts = sb.tables["research_runs"].upserts
    assert len(upserts) == 2
    assert upserts[1]["rows"] == [{"run_id": "run-raw", "raw_count": 1}]
    assert upserts[1]["kwargs"].get("default_to_null") is False


def test_malformed_claims_and_items_shapes_do_not_raise():
    sb = FakeSB()

    result = ingest_research_payload(_payload(claims={"text": "not a list"}, items="nope"), sb_client=sb)

    assert result["status"] == "empty"
    assert result["claims_stored"] == 0


def test_cross_run_repeat_with_shared_numbers_is_suppressed():
    stored = {
        "source_id_hash": "old",
        "headline": "Rates are priced for a hike, not a cut: Kalshi puts a 25bp hike at the December 9 meeting at 95%",
        "metadata": {"support_urls": ["https://a.com/1"]},
    }
    sb = FakeSB({"intraday_market_news": [stored]})
    payload = _payload(
        claims=[
            _claim(
                "The December 9 FOMC is priced for a 25 bp hike: 95% on Polymarket and 97% on Kalshi",
                ["https://b.com/2"],
            )
        ],
        items=[],
    )

    result = ingest_research_payload(payload, sb_client=sb)

    assert result["claims_stored"] == 0 and result["duplicates"] == 1


def test_claim_sharing_one_number_is_kept():
    stored = {
        "source_id_hash": "old",
        "headline": "Dealers are net long gamma at 7,330 and hedging dampens moves into the close",
        "metadata": {"support_urls": ["https://a.com/1"]},
    }
    sb = FakeSB({"intraday_market_news": [stored]})
    payload = _payload(
        claims=[_claim("Put wall sits at 7,330 and squeezes anyone long into the settlement", ["https://b.com/2"])],
        items=[],
    )

    assert ingest_research_payload(payload, sb_client=sb)["claims_stored"] == 1


def test_slot_label_is_canonicalised():
    from analysis.research_ingest import _canonical_slot

    assert _canonical_slot("11:00 ET") == "11:00"
    assert _canonical_slot("08:00") == "08:00"
    assert _canonical_slot("20:07") == "20:07"
    assert _canonical_slot("lunchtime") == ""
