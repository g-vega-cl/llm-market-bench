"""The daily lane used to hardcode 9:30 ET as 13:30Z, which is an hour early in EST."""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace
from unittest.mock import patch
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")


def _calendar(open_h: int, close_h: int):
    def session_for(day):
        return (
            datetime(day.year, day.month, day.day, open_h, 30, tzinfo=ET),
            datetime(day.year, day.month, day.day, close_h, 0, tzinfo=ET),
        )

    return SimpleNamespace(session_for=session_for)


def test_winter_entry_is_stamped_at_the_real_open():
    from execution.daily_trading import _session_utc

    with patch("trading.market_calendar.get_market_calendar", return_value=_calendar(9, 16)):
        assert _session_utc("2026-12-02", "open") == "2026-12-02T14:30:00Z"
        assert _session_utc("2026-12-02", "close") == "2026-12-02T21:00:00Z"


def test_summer_entry_keeps_the_hour_it_always_had():
    from execution.daily_trading import _session_utc

    with patch("trading.market_calendar.get_market_calendar", return_value=_calendar(9, 16)):
        assert _session_utc("2026-07-01", "open") == "2026-07-01T13:30:00Z"


def test_an_unreadable_calendar_falls_back_to_the_legacy_utc_edge():
    from execution.daily_trading import _session_utc

    with patch("trading.market_calendar.get_market_calendar", side_effect=RuntimeError("boom")):
        assert _session_utc("2026-12-02", "open") == "2026-12-02T13:30:00Z"
