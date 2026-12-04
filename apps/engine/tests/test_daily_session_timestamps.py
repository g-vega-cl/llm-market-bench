"""The daily lane used to hardcode 9:30 ET as 13:30Z, which is an hour early in EST."""

from __future__ import annotations

from datetime import date, datetime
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


def test_an_unreadable_calendar_falls_back_to_the_offline_et_edge():
    """A holiday or a `/v2/calendar` outage must not re-stamp the winter 13:30Z bug."""
    from execution.daily_trading import _session_utc

    with patch("trading.market_calendar.get_market_calendar", side_effect=RuntimeError("boom")):
        assert _session_utc("2026-12-02", "open") == "2026-12-02T14:30:00Z"
        assert _session_utc("2026-11-27", "close") == "2026-11-27T18:00:00Z"


def test_the_clientless_calendar_gets_dst_right_in_real_code():
    """No patched double here: `session_for` must use ET arithmetic, not a fixed UTC hour."""
    from trading.market_calendar import configure_market_calendar, session_edge_utc

    configure_market_calendar(None)
    assert session_edge_utc("2026-12-02", "open") == "2026-12-02T14:30:00Z"
    assert session_edge_utc("2026-07-01", "open") == "2026-07-01T13:30:00Z"
    assert session_edge_utc("2026-11-27", "close") == "2026-11-27T18:00:00Z"
    assert session_edge_utc("2026-12-02", "close") == "2026-12-02T21:00:00Z"


def test_the_calendar_owns_the_edge_helper():
    from trading.market_calendar import session_edge_utc

    with patch("trading.market_calendar.get_market_calendar", return_value=_calendar(9, 16)):
        assert session_edge_utc("2026-12-02", "open") == "2026-12-02T14:30:00Z"
        assert session_edge_utc(date(2026, 12, 2), "close") == "2026-12-02T21:00:00Z"


def test_both_daily_lanes_stamp_the_same_edge():
    from execution.daily_trading import _session_utc
    from trading.market_calendar import session_edge_utc

    with patch("trading.market_calendar.get_market_calendar", return_value=_calendar(9, 16)):
        for day in ("2026-12-02", "2026-07-01"):
            for edge in ("open", "close"):
                assert _session_utc(day, edge) == session_edge_utc(day, edge)


def test_a_half_day_close_is_not_the_regular_bell():
    from trading.market_calendar import session_edge_utc

    with patch("trading.market_calendar.get_market_calendar", return_value=_calendar(9, 13)):
        assert session_edge_utc("2026-11-27", "close") == "2026-11-27T18:00:00Z"


def test_the_live_daily_lane_has_no_fixed_utc_session_literals():
    """A fixed 13:30Z/19:30Z is one hour early in EST; the lane must ask the calendar."""
    from pathlib import Path

    source = (Path(__file__).resolve().parents[1] / "execution" / "daily_session_orders.py").read_text(encoding="utf-8")
    for literal in ("T13:30:00Z", "T19:30:00Z", "T20:00:00Z"):
        assert literal not in source, f"{literal} is a fixed UTC session hour again"
