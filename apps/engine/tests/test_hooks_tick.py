"""The hooks loop must sample the pre-close window, not drift past it.

The daily stock picks exit is a three-minute window that has to land before the bell,
because the venue receipt is only attested while the session is open. A five-minute
sleep walks straight over it, so the loop shortens its tick before the close.
"""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")


def test_mid_session_ticks_at_the_loop_interval():
    from trading.market_calendar import hooks_tick_seconds

    assert hooks_tick_seconds(datetime(2026, 12, 9, 12, 0, tzinfo=ET)) == 300
    assert hooks_tick_seconds(datetime(2026, 12, 9, 15, 45, tzinfo=ET)) == 300


def test_closing_minutes_tick_every_minute():
    from trading.market_calendar import hooks_tick_seconds

    assert hooks_tick_seconds(datetime(2026, 12, 9, 15, 50, tzinfo=ET)) == 60
    assert hooks_tick_seconds(datetime(2026, 12, 9, 15, 56, tzinfo=ET)) == 60
    assert hooks_tick_seconds(datetime(2026, 12, 9, 15, 58, 15, tzinfo=ET)) == 60
    assert hooks_tick_seconds(datetime(2026, 12, 9, 15, 59, 59, tzinfo=ET)) == 60


def test_a_tick_just_before_the_closing_band_does_not_jump_over_it():
    """15:54:59 + 300 s is 15:59:59: one second of margin, i.e. the bug this exists for."""
    from trading.market_calendar import hooks_tick_seconds

    assert hooks_tick_seconds(datetime(2026, 12, 9, 15, 54, 59, tzinfo=ET)) == 60
    assert hooks_tick_seconds(datetime(2026, 12, 9, 15, 51, 30, tzinfo=ET)) == 60


def test_every_loop_phase_lands_in_the_picks_window_with_margin():
    """A daemon restarts at an arbitrary second of its 300 s cycle; no phase may park the
    only in-window tick on the bell."""
    from trading.market_calendar import hooks_tick_seconds

    close_at = datetime(2026, 12, 9, 16, 0, tzinfo=ET)
    window_from = datetime(2026, 12, 9, 15, 57, tzinfo=ET)
    for phase in range(0, 300, 7):
        now = datetime(2026, 12, 9, 15, 0, tzinfo=ET) + timedelta(seconds=phase)
        ticks = []
        while now < close_at:
            now += timedelta(seconds=hooks_tick_seconds(now, 300))
            if now < close_at:
                ticks.append(now)
        in_window = [tick for tick in ticks if tick >= window_from]
        assert in_window, f"phase {phase}s: no tick inside the picks window"
        assert max((close_at - tick).total_seconds() for tick in in_window) >= 60, f"phase {phase}s: bell-margin"


def test_the_tail_after_the_bell_reverts_to_the_loop_interval():
    from trading.market_calendar import hooks_tick_seconds

    assert hooks_tick_seconds(datetime(2026, 12, 9, 16, 4, tzinfo=ET)) == 300


def test_a_half_day_moves_the_short_tick_with_its_close():
    from trading.market_calendar import hooks_tick_seconds

    assert hooks_tick_seconds(datetime(2026, 11, 27, 12, 45, tzinfo=ET)) == 300
    assert hooks_tick_seconds(datetime(2026, 11, 27, 12, 50, tzinfo=ET)) == 60
    assert hooks_tick_seconds(datetime(2026, 11, 27, 13, 2, tzinfo=ET)) == 300
