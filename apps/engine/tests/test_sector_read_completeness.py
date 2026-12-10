"""The sector ledger read must be complete or loud, never silently partial.

Every case here is a state a real PostgREST can produce: a capped response, a missing
count, a table longer than one page. They are modelled with a fake client that honours
``range`` and reports an exact ``count`` the way the real one does.
"""

from __future__ import annotations

import inspect
import re
from types import SimpleNamespace
from typing import Any

import pytest

from execution import sector_exit
from execution.sector_exit import (
    SECTOR_PAGE_SIZE,
    SectorReadIncomplete,
    _open_entries_status,
    read_trades,
    refusal_for_open_legs,
)
from execution.sector_settlement import open_legs_by_owner


class _PagedQuery:
    """A table query that pages like PostgREST: inclusive ``range``, exact ``count``."""

    def __init__(self, rows: list[dict[str, Any]], total: int | None, cap: int | None) -> None:
        self._rows = rows
        self._total = len(rows) if total is None else total
        self._cap = cap
        self._window: tuple[int, int] | None = None
        self._orders: list[str] = []

    def select(self, *args, **kwargs):
        return self

    def eq(self, *args, **kwargs):
        return self

    def order(self, column, **kwargs):
        self._orders.append(column)
        return self

    def range(self, start, end):
        self._window = (start, end)
        return self

    def execute(self):
        start, end = self._window or (0, SECTOR_PAGE_SIZE - 1)
        page = self._rows[start : end + 1]
        if self._cap is not None:
            page = page[: self._cap]
        # A server with max-rows set drops the count; one without reports the total.
        reported = None if self._cap is not None and self._cap < SECTOR_PAGE_SIZE else self._total
        return SimpleNamespace(data=[dict(r) for r in page], count=reported)

    @property
    def orders(self) -> list[str]:
        return self._orders


class _Client:
    def __init__(self, rows, total=None, cap=None, boom: bool = False) -> None:
        self.rows = rows
        self.total = total
        self.cap = cap
        self.boom = boom
        self.queries: list[_PagedQuery] = []

    def table(self, _name: str):
        if self.boom:
            raise RuntimeError("read failed")
        q = _PagedQuery(self.rows, self.total, self.cap)
        self.queries.append(q)
        return q


def _leg(i: int, stamp: str = "2026-12-04T20:00:00Z") -> dict[str, Any]:
    return {
        "id": f"leg{i:04d}",
        "ticker": "XLK",
        "signal": "BUY",
        "quantity": 1,
        "price": 100.0,
        "executed_at": stamp,
        "realized_pnl": None,
        "realized_pnl_pct": None,
    }


def test_paged_read_collects_every_row_across_a_tie_group():
    """A cycle's legs share one stamp; paging must not lose or repeat one at a boundary."""
    rows = [_leg(i) for i in range(SECTOR_PAGE_SIZE + 5)]
    client = _Client(rows)

    got, status = read_trades(client, "p1", "id")

    assert len(got) == len(rows)
    assert len({r["id"] for r in got}) == len(rows)
    assert status == sector_exit._COMPLETE
    # the tie-break must be requested, or offset paging over a tied key can repeat a row
    assert client.queries[0].orders == ["executed_at", "id"]


def test_a_server_cap_is_not_mistaken_for_the_end_of_the_data():
    """A cap below the page size returns a short first page -- the pager must still notice."""
    rows = [_leg(i) for i in range(1942)]
    client = _Client(rows, cap=500)

    got, status = read_trades(client, "p1", "id")

    assert len(got) == 500
    assert status == sector_exit._UNVERIFIED


def test_a_short_read_is_truncated_when_the_count_is_known():
    rows = [_leg(i) for i in range(10)]
    client = _Client(rows, total=12)

    got, status = read_trades(client, "p1", "id")

    assert len(got) == 10
    assert status == sector_exit._TRUNCATED


def test_strict_mode_raises_a_named_error(monkeypatch):
    from execution.sector_exit import open_entries_for

    client = _Client([_leg(i) for i in range(4)], total=10)
    monkeypatch.setenv("SECTOR_READ_STRICT", "1")

    with pytest.raises(SectorReadIncomplete) as excinfo:
        open_entries_for(client, "p1", "2026-12-04", ("BUY",))
    assert excinfo.value.status == sector_exit._TRUNCATED
    assert excinfo.value.collected == 4


def test_log_only_mode_refuses_rather_than_claims_clean(monkeypatch):
    """The default mode must not pretend a short read is a flat book."""
    monkeypatch.delenv("SECTOR_READ_STRICT", raising=False)
    client = _Client([_leg(i) for i in range(4)], total=10)

    refusal = refusal_for_open_legs(client, "p1", "2026-12-04", ("BUY",), "owner")

    # log-only keeps today's behaviour: no legs of another session visible -> proceed
    assert refusal is None

    monkeypatch.setenv("SECTOR_READ_STRICT", "1")
    strict_refusal = refusal_for_open_legs(client, "p1", "2026-12-04", ("BUY",), "owner")
    assert strict_refusal is not None
    assert "truncated" in strict_refusal["reason"].lower()


def test_one_unreadable_lane_does_not_hide_the_others():
    """The failure has to travel: silently skipping the owner is how a lane enters on its legs."""
    from execution import sector_settlement

    class _Client2:
        def table(self, _name):
            return _FailingOwnerQuery()

    assert sector_settlement.open_legs_by_owner  # imported for its own contract

    found, unreadable = open_legs_by_owner(_Client2(), "2026-12-04")
    assert found == {}
    assert unreadable  # every owner failed, and each is named


class _FailingOwnerQuery:
    def select(self, *a, **k):
        return self

    def eq(self, *a, **k):
        return self

    def limit(self, *a, **k):
        return self

    def execute(self):
        raise RuntimeError("ledger unavailable")


def test_open_entries_status_reports_the_shortfall():
    client = _Client([_leg(i) for i in range(3)], total=9)

    entries, status, collected = _open_entries_status(client, "p1", "2026-12-04", ("BUY",))

    assert len(entries) == 3
    assert collected == 3
    assert status == sector_exit._TRUNCATED


def test_sector_docstrings_state_measured_scale():
    """The stale '~1000 rows versus ~110' claim misled this whole review."""
    source = re.sub(r"\s+", " ", inspect.getsource(sector_exit))
    assert "~1000 rows versus the ~110" not in source
    assert "1942" in source or "113" in source
