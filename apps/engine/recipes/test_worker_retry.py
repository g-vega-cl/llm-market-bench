"""Live-turn retry: a failed slot job may run again, but only in-session and only
while attempts remain; `slot_key` is what makes the retry idempotent."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch


class _RetryQueue:
    """Queue stand-in: one row with attempt/slot_key, recording every update."""

    def __init__(self, attempt: int, slot_key: str | None):
        self.row = {"attempt": attempt, "slot_key": slot_key}
        self.updates: list[dict] = []

    def table(self, name: str):
        store = self

        class _Q:
            def select(self, *_a, **_k):
                return self

            def eq(self, *_a, **_k):
                return self

            def limit(self, *_a, **_k):
                return self

            def update(self, payload):
                store.updates.append(payload)
                return self

            def execute(self):
                return SimpleNamespace(data=[store.row])

        return _Q()


def _patch_session(open_: bool):
    from types import SimpleNamespace as NS

    return patch(
        "trading.market_calendar.get_market_calendar",
        return_value=NS(is_open=lambda *a, **k: open_),
    )


def test_failed_live_turn_is_requeued_while_the_session_is_open():
    from recipes.worker import _record_job_failure

    queue = _RetryQueue(attempt=1, slot_key="2026-12-02T15:30")
    with _patch_session(True):
        _record_job_failure(queue, {"job_id": "job-1", "mode": "live_turn"}, RuntimeError("boom"))

    assert queue.updates[0]["status"] == "pending"
    assert queue.updates[0]["attempt"] == 2
    assert queue.updates[0]["started_at"] is None
    assert "boom" in queue.updates[0]["error_message"]


def test_live_turn_that_exhausted_its_attempts_is_marked_failed():
    from recipes.worker import _record_job_failure

    queue = _RetryQueue(attempt=3, slot_key="2026-12-02T15:30")
    with _patch_session(True):
        _record_job_failure(queue, {"job_id": "job-2", "mode": "live_turn"}, RuntimeError("boom"))

    assert queue.updates[0]["status"] == "failed"


def test_live_turn_is_not_retried_after_the_close():
    """A retry outside the session would place an order the ledger never priced."""
    from recipes.worker import _record_job_failure

    queue = _RetryQueue(attempt=1, slot_key="2026-12-02T15:30")
    with _patch_session(False):
        _record_job_failure(queue, {"job_id": "job-3", "mode": "live_turn"}, RuntimeError("boom"))

    assert queue.updates[0]["status"] == "failed"


def test_a_turbo_turn_without_a_slot_is_never_retried():
    """Turbo turns carry no slot key, so there is nothing to make a retry idempotent."""
    from recipes.worker import _record_job_failure

    queue = _RetryQueue(attempt=1, slot_key=None)
    with _patch_session(True):
        _record_job_failure(queue, {"job_id": "job-4", "mode": "live_turn"}, RuntimeError("boom"))

    assert queue.updates[0]["status"] == "failed"
