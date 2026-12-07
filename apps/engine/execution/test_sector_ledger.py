"""The sector lane's stamps and leg ids are values, not literals."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest


class _FakeQuery:
    """Records the PostgREST clauses a read used; returns fixed rows."""

    def __init__(self, rows):
        self.rows = rows
        self.calls: list[tuple[str, tuple]] = []

    def select(self, *args):
        self.calls.append(("select", args))
        return self

    def eq(self, *args):
        self.calls.append(("eq", args))
        return self

    def in_(self, *args):
        self.calls.append(("in_", args))
        return self

    def gte(self, *args):
        self.calls.append(("gte", args))
        return self

    def lt(self, *args):
        self.calls.append(("lt", args))
        return self

    def execute(self):
        return SimpleNamespace(data=self.rows)


def test_leg_id_is_deterministic_and_per_leg():
    from execution.sector_ledger import leg_id

    first = leg_id("port-1", "2026-12-07", "xlc", "buy")
    assert first == leg_id("port-1", "2026-12-07", "XLC", "BUY")
    assert first != leg_id("port-1", "2026-12-07", "XLC", "SHORT")
    assert first != leg_id("port-1", "2026-12-14", "XLC", "BUY")
    assert first != leg_id("port-2", "2026-12-07", "XLC", "BUY")
    # The id is what the ledger insert carries, so it must be a UUID string.
    assert len(first) == 36 and first.count("-") == 4


def test_decision_stamp_is_the_actual_instant_not_a_session_literal():
    from execution.sector_ledger import decision_stamp

    moment = datetime(2026, 12, 7, 14, 56, 53, 123456, tzinfo=UTC)
    assert decision_stamp(moment) == "2026-12-07T14:56:53+00:00"
    # A naive clock is read as UTC, never as ET.
    assert decision_stamp(datetime(2026, 12, 7, 14, 56, 53)) == "2026-12-07T14:56:53+00:00"  # noqa: DTZ001
    # 08:30 ET is the bug this replaced; the stamp must not be a fixed hour.
    assert decision_stamp(moment) != "2026-12-07T13:30:00Z"


def test_session_day_of_reads_the_eastern_session_date():
    from execution.sector_ledger import session_day_of

    assert session_day_of("2026-12-07T20:27:13+00:00") == "2026-12-07"
    # 00:30Z is still the previous evening in ET: a late exit must not move a day.
    assert session_day_of("2026-12-08T00:30:00Z") == "2026-12-07"
    assert session_day_of("2026-09-18T20:00:00Z") == "2026-09-18"
    assert session_day_of(None) is None
    assert session_day_of("not-a-stamp") is None


def test_session_day_bounds_follow_the_eastern_day():
    """ET midnight, not UTC: a 00:30Z row belongs to the previous ET session."""
    from execution.sector_ledger import session_day_bounds_utc

    assert session_day_bounds_utc("2026-12-07") == ("2026-12-07T05:00:00+00:00", "2026-12-08T05:00:00+00:00")
    # Summer (EDT) is the same ET midnight, one hour earlier in UTC.
    assert session_day_bounds_utc("2026-07-06") == ("2026-07-06T04:00:00+00:00", "2026-07-07T04:00:00+00:00")


def test_booked_legs_reads_the_session_day_not_a_stamp():
    """The transition session is the point: a legacy 13:30Z row is the same claim."""
    from execution.sector_ledger import booked_legs

    query = _FakeQuery(
        [
            {"ticker": "xlc", "signal": "buy", "total_cost": 1095.05},
            {"ticker": "XME", "signal": "SHORT", "total_cost": 5002.5},
            {"ticker": None, "signal": "BUY", "total_cost": 1.0},
        ]
    )
    client = SimpleNamespace(table=lambda _name: query)

    assert booked_legs(client, "port-1", "2026-12-07", ("BUY", "SHORT")) == {
        ("XLC", "BUY"),
        ("XME", "SHORT"),
    }

    clauses = {name: args for name, args in query.calls}
    assert clauses["eq"] == ("portfolio_id", "port-1")
    assert clauses["in_"] == ("signal", ["BUY", "SHORT"])
    assert clauses["gte"] == ("executed_at", "2026-12-07T05:00:00+00:00")
    assert clauses["lt"] == ("executed_at", "2026-12-08T05:00:00+00:00")


def test_no_venue_evidence_matches_the_receipt_sweep():
    """A drift in attestation's marker would silently stop sector rows being swept."""
    from execution.attestation import NO_VENUE_EVIDENCE as sweep_marker
    from execution.sector_ledger import NO_VENUE_EVIDENCE as lane_marker

    assert lane_marker == sweep_marker


def test_exit_leg_id_is_keyed_on_the_entry():
    """One ticker can hold two entries; each exit must have its own id."""
    from execution.sector_ledger import exit_leg_id, leg_id

    first = exit_leg_id("port-1", "entry-a")
    assert first == exit_leg_id("port-1", "entry-a")
    assert first != exit_leg_id("port-1", "entry-b")
    assert first != exit_leg_id("port-2", "entry-a")
    # Not the per-(day, ticker, signal) shape that collided on a second entry.
    assert first != leg_id("port-1", "2026-12-11", "XLK", "SELL")


def test_a_failed_booked_legs_read_raises_instead_of_booking_over_it():
    from execution.sector_ledger import booked_legs

    class _Boom:
        def select(self, *a):
            return self

        def eq(self, *a):
            return self

        def in_(self, *a):
            return self

        def gte(self, *a):
            return self

        def lt(self, *a):
            return self

        def execute(self):
            raise RuntimeError("postgrest down")

    client = SimpleNamespace(table=lambda _name: _Boom())
    with pytest.raises(RuntimeError):
        booked_legs(client, "port-1", "2026-12-07", ("BUY", "SHORT"))


def test_the_lane_has_no_fixed_utc_session_literal_and_no_limit_mirror():
    """A source guard: the literals and the stale-price limit path must not return."""
    source = (Path(__file__).resolve().parents[1] / "execution" / "sector_trading.py").read_text(encoding="utf-8")
    for literal in ("T13:30:00Z", "T20:00:00Z"):
        assert literal not in source, f"{literal} is a fixed UTC session hour again"
    assert "submit_limit_order" not in source, "the lane must receipt through the unattested sweep, not a resting limit"
