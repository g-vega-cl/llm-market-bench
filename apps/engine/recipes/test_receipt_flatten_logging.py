"""The flatten must say why it declined — 2026-12-10/11 shipped zero flatten rows silently.

Hermetic: the calendar, the receipt book and the submission seam are stubbed; no network,
no sleeps.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from recipes import receipt_flatten as rf

ET = ZoneInfo("America/New_York")


def _calendar(close_hour: int = 16, close_minute: int = 0, session: bool = True):
    class _Cal:
        def session_for(self, _day):
            if not session:
                return None
            return (
                datetime(2026, 12, 11, 9, 30, tzinfo=ET),
                datetime(2026, 12, 11, close_hour, close_minute, tzinfo=ET),
            )

    return _Cal()


class Book:
    """Answers the flatten row count; ``count=None`` models an unreadable book."""

    def __init__(self, count: int | None):
        self.count_value = count
        self.filters: list[tuple[str, str]] = []

    def table(self, name: str):
        assert name == "order_attestations", name
        return _Query(self)


class _Query:
    def __init__(self, book: Book):
        self.book = book

    def select(self, *_a, **_k):
        return self

    def eq(self, column, value):
        self.book.filters.append((str(column), str(value)))
        return self

    def gte(self, column, value):
        self.book.filters.append((str(column), str(value)))
        return self

    def limit(self, *_a, **_k):
        return self

    def execute(self):
        if self.book.count_value is None:
            raise RuntimeError("count unavailable")
        return SimpleNamespace(count=self.book.count_value, data=[])


@pytest.fixture(autouse=True)
def _fresh_state(monkeypatch):
    monkeypatch.setattr(rf, "get_market_calendar", lambda: _calendar())
    rf._window_states.clear()
    yield
    rf._window_states.clear()


def _at(hour: int, minute: int, second: int = 0) -> datetime:
    return datetime(2026, 12, 11, hour, minute, second, tzinfo=ET).astimezone(UTC)


def _stub_flatten(monkeypatch):
    calls: list[datetime | None] = []

    async def fake(*, broker=None, sb=None, now_utc=None, max_attempts=3):
        calls.append(now_utc)
        return [{"ticker": "SPY"}]

    monkeypatch.setattr(rf, "flatten_receipts", fake)
    return calls


@pytest.mark.asyncio
async def test_a_tick_after_the_close_with_no_flatten_row_warns_once(monkeypatch, caplog):
    """The book holds no flatten receipt and the window never opened: say so, once."""
    calls = _stub_flatten(monkeypatch)
    book = Book(count=0)
    with caplog.at_level(logging.INFO, logger="engine"):
        for _ in range(2):
            assert await rf.flatten_receipt_book_if_due(book, now=_at(16, 5)) == []

    warnings = [r for r in caplog.records if r.levelno == logging.WARNING and "window missed" in r.getMessage()]
    assert len(warnings) == 1
    assert "15:57:30" in warnings[0].getMessage()
    assert calls == []


@pytest.mark.asyncio
async def test_a_restart_after_the_bell_does_not_report_a_healthy_session_as_missed(monkeypatch, caplog):
    """Process memory is gone after a restart; the receipt book still proves the flatten ran."""
    _stub_flatten(monkeypatch)
    rf._window_states.clear()  # a fresh worker: it never saw 15:58
    with caplog.at_level(logging.INFO, logger="engine"):
        await rf.flatten_receipt_book_if_due(Book(count=33), now=_at(16, 3))

    assert not [r for r in caplog.records if "window missed" in r.getMessage()]


@pytest.mark.asyncio
async def test_a_window_that_opened_but_submitted_nothing_is_still_reported(monkeypatch, caplog):
    """Every position skipped is the same outcome as a missed window: no flatten receipt."""
    calls = _stub_flatten(monkeypatch)

    async def _empty(**kwargs):
        calls.append(kwargs.get("now_utc"))
        return []

    monkeypatch.setattr(rf, "flatten_receipts", _empty)
    with caplog.at_level(logging.INFO, logger="engine"):
        await rf.flatten_receipt_book_if_due(Book(count=0), now=_at(15, 58))
        await rf.flatten_receipt_book_if_due(Book(count=0), now=_at(16, 3))

    assert len(calls) == 1
    assert len([r for r in caplog.records if "window missed" in r.getMessage()]) == 1


@pytest.mark.asyncio
async def test_an_unreadable_flatten_count_is_a_note_not_a_warning(monkeypatch, caplog):
    _stub_flatten(monkeypatch)
    with caplog.at_level(logging.INFO, logger="engine"):
        await rf.flatten_receipt_book_if_due(Book(count=None), now=_at(16, 3))

    assert not [r for r in caplog.records if r.levelno == logging.WARNING and "window missed" in r.getMessage()]
    assert [r for r in caplog.records if "could not be verified" in r.getMessage()]


@pytest.mark.asyncio
async def test_inside_the_window_it_flattens_every_tick_and_names_the_window_once(monkeypatch, caplog):
    calls = _stub_flatten(monkeypatch)
    with caplog.at_level(logging.INFO, logger="engine"):
        await rf.flatten_receipt_book_if_due(Book(count=0), now=_at(15, 58))
        await rf.flatten_receipt_book_if_due(Book(count=0), now=_at(15, 59))

    assert len(calls) == 2
    opened = [r for r in caplog.records if "flatten window open" in r.getMessage().lower()]
    assert len(opened) == 1


@pytest.mark.asyncio
async def test_a_day_with_no_session_is_one_note_not_a_warning(monkeypatch, caplog):
    """A weekend or a holiday is not a fault, and it must not read like one."""
    monkeypatch.setattr(rf, "get_market_calendar", lambda: _calendar(session=False))
    _stub_flatten(monkeypatch)
    with caplog.at_level(logging.INFO, logger="engine"):
        await rf.flatten_receipt_book_if_due(Book(count=0), now=_at(15, 58))
        await rf.flatten_receipt_book_if_due(Book(count=0), now=_at(15, 59))

    notes = [r for r in caplog.records if "no trading session" in r.getMessage()]
    assert len(notes) == 1
    assert notes[0].levelno == logging.INFO


@pytest.mark.asyncio
async def test_a_missed_window_stays_one_warning_all_evening(monkeypatch, caplog):
    _stub_flatten(monkeypatch)
    with caplog.at_level(logging.INFO, logger="engine"):
        for hour in (16, 17, 18):
            await rf.flatten_receipt_book_if_due(Book(count=0), now=_at(hour, 5))

    assert len([r for r in caplog.records if "window missed" in r.getMessage()]) == 1


@pytest.mark.asyncio
async def test_mid_session_stays_silent(monkeypatch, caplog):
    """A 300 s tick at 11:00 is not a decline worth a line: only the close band is."""
    calls = _stub_flatten(monkeypatch)
    with caplog.at_level(logging.INFO, logger="engine"):
        assert await rf.flatten_receipt_book_if_due(Book(count=0), now=_at(11, 0)) == []

    assert calls == []
    assert not [r for r in caplog.records if r.name == "engine" and r.levelno >= logging.WARNING]


@pytest.mark.asyncio
async def test_the_window_opens_against_the_session_close_not_a_constant(monkeypatch, caplog):
    """A half day closes at 13:00; the window must follow it instead of the 16:00 bell."""
    monkeypatch.setattr(rf, "get_market_calendar", lambda: _calendar(13, 0))
    calls = _stub_flatten(monkeypatch)
    with caplog.at_level(logging.INFO, logger="engine"):
        await rf.flatten_receipt_book_if_due(Book(count=0), now=_at(12, 58))
        await rf.flatten_receipt_book_if_due(Book(count=0), now=_at(13, 5))

    assert len(calls) == 1
    assert calls[0] is not None


def test_the_count_is_bounded_to_today_and_the_flatten_kind():
    """An unbounded count would report last week's flatten as this session's."""
    book = Book(count=5)
    rf._flatten_rows_today(book, _at(16, 3))

    assert ("kind", "flatten") in book.filters
    assert any(column == "submitted_at" and value.startswith("2026-12-11T05:00") for column, value in book.filters)


class _NoCountBook:
    """A response with rows but no Content-Range: the total is unknown, not `len(rows)`."""

    def table(self, _name):
        return self

    def select(self, *_a, **_k):
        return self

    def eq(self, *_a, **_k):
        return self

    def gte(self, *_a, **_k):
        return self

    def limit(self, *_a, **_k):
        return self

    def execute(self):
        return SimpleNamespace(data=[{"client_order_id": "flatten__SPY__20261211__A__1"}])


def test_a_missing_count_is_unknown_not_one_row():
    assert rf._flatten_rows_today(_NoCountBook(), _at(16, 3)) is None


def test_the_lead_is_one_hundred_and_fifty_seconds():
    """The window must start after the 15:57 intraday exits and the market orders' ~2 s life."""
    assert rf.FLATTEN_LEAD_SECONDS == 150
    assert timedelta(seconds=rf.FLATTEN_LEAD_SECONDS) == timedelta(minutes=2, seconds=30)
