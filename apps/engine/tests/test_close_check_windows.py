"""Close-check windows must follow the exchange calendar, including half days.

The 2026-12-24 early close (13:00 ET) tripped both checks: the engine exited at
12:50/12:57 and the picks close stamped 12:58, while the checks still demanded
15:50/15:57/16:00 windows. The session calendar is the single source for slots.
"""

from __future__ import annotations

import importlib.util
from datetime import date, time
from pathlib import Path

SPEC_SCRIPT = Path(__file__).resolve().parents[3] / "specs" / "daily-spy-session" / "verify_close.py"


def _load_verify_close():
    spec = importlib.util.spec_from_file_location("verify_close_under_test", SPEC_SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_verify_close_slots_shift_on_a_half_day():
    verify_close = _load_verify_close()
    half_day = date(2026, 12, 24)

    assert verify_close.expected_exit("sys-daily-spy-close-deepseek-flash", half_day) == time(12, 50)
    assert verify_close.expected_exit("sys-daily-spy-deepseek-flash", half_day) == time(12, 57)
    assert verify_close.expected_exit("sys-daily-tlt-close-~typesafe/jev-latest", half_day) == time(12, 50)
    assert verify_close.session_close(half_day) == time(13, 0)


def test_verify_close_slots_stay_regular_on_a_full_day():
    verify_close = _load_verify_close()
    full_day = date(2026, 12, 23)

    assert verify_close.expected_exit("sys-daily-spy-close-deepseek-flash", full_day) == time(15, 50)
    assert verify_close.expected_exit("sys-daily-spy-deepseek-flash", full_day) == time(15, 57)
    assert verify_close.session_close(full_day) == time(16, 0)


def test_picks_exit_window_follows_the_session_close():
    from scripts import picks_close_check

    assert picks_close_check.exit_window(date(2026, 12, 24)) == (time(12, 57), time(13, 0))
    assert picks_close_check.exit_window(date(2026, 12, 23)) == (time(15, 57), time(16, 0))
    assert picks_close_check.exit_window(date(2026, 12, 25)) is None
