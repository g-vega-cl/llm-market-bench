"""The repair script's bracketing gate: a bad price for one session must abort.

The control gate only checks a *different* session, so on its own it lets a wrong
open print for the date being repaired through — which is how the script would write
a fabricated equity on a live table.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "backfill_lost_position_marks.py"


def _load():
    spec = importlib.util.spec_from_file_location("backfill_lost_position_marks", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def backfill():
    return _load()


def test_a_plausible_rebuild_passes_the_band(backfill):
    rebuilt = {
        "2026-11-30": (9518.08, 9440.69),
        "2026-12-01": (9481.62, 9440.69),
        "2026-12-02": (9430.03, 9440.69),
        "2026-12-03": (9392.92, 9440.69),
    }
    assert backfill.check_band(list(rebuilt), rebuilt, 9519.91, 9545.36) == {}


def test_one_bad_session_aborts(backfill):
    """One wrong open print (5.00 instead of ~184.65) must be caught on its own date."""
    rebuilt = {
        "2026-11-30": (7252.00, 9440.69),
        "2026-12-01": (9481.62, 9440.69),
    }
    outside = backfill.check_band(list(rebuilt), rebuilt, 9519.91, 9545.36)
    assert list(outside) == ["2026-11-30"]


def test_the_band_is_the_neighbours_not_the_stored_row(backfill):
    """Stored rows in the window are the corrupt ones, so they cannot define the band."""
    # 9392.92 is 1.3% below the control and passes; the old stored 6926.47 would not.
    assert backfill.check_band(["d"], {"d": (9392.92, 0.0)}, 9519.91, 9545.36) == {}
    assert backfill.check_band(["d"], {"d": (6926.47, 0.0)}, 9519.91, 9545.36) == {"d": 6926.47}


def test_a_single_day_misprint_passes_the_level_band_but_not_the_step_gate(backfill):
    """A half-mispriced lot sits inside the ±10% neighbour band; the step gate sees it.

    This is the case the level band cannot catch: one ~$1.9k lot marked 50% high on a
    $9.5k book is +10% of equity, well inside a band measured against a distant control.
    """
    control = 9519.91
    series = [("2026-11-27", control), ("2026-11-30", control), ("2026-12-01", control * 1.10)]
    assert backfill.check_band(["2026-12-01"], {"2026-12-01": (control * 1.10, 0.0)}, 9519.91, 9545.36) == {}
    assert list(backfill.check_daily_moves(series)) == ["2026-12-01"]


def test_the_real_repaired_series_has_no_implausible_step(backfill):
    series = [
        ("2026-11-27", 9519.91),
        ("2026-11-30", 9518.08),
        ("2026-12-01", 9481.62),
        ("2026-12-02", 9430.03),
        ("2026-12-03", 9392.92),
    ]
    assert backfill.check_daily_moves(series) == {}
