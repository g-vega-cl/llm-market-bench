"""The desk feed must never be emptied by a failed insert, and known orphans must not
retry their foreign key on every pass."""

from __future__ import annotations

from types import SimpleNamespace

from audit.attestation_reconciler import upsert_rows
from recipes.public_stats import _write_desk_materialisations


class Recorder:
    def __init__(self, insert_raises: bool = False, existing_orphans: list[str] | None = None):
        self.calls: list[tuple] = []
        self.insert_raises = insert_raises
        self.existing_orphans = existing_orphans or []

    def table(self, name):
        rec = self

        class Q:
            def __init__(self, mode="select", payload=None):
                self.mode = mode
                self.payload = payload

            def select(self, *_a, **_k):
                return Q("select")

            def in_(self, *_a, **_k):
                return self

            def is_(self, *_a, **_k):
                return self

            def upsert(self, payload, **_k):
                rec.calls.append(("upsert", name))
                return self

            def insert(self, payload, **_k):
                rec.calls.append(("insert", name, len(payload)))
                if rec.insert_raises:
                    raise RuntimeError("42501 permission denied for sequence")
                return Q("insert", payload)

            def delete(self, **_k):
                return Q("delete")

            def gte(self, *_a, **_k):
                rec.calls.append(("delete_all", name))
                return self

            def lt(self, column, value, **_k):
                rec.calls.append(("prune", name, column, value))
                return self

            def eq(self, *_a, **_k):
                return self

            def execute(self):
                if self.mode == "insert":
                    return SimpleNamespace(data=[{"id": i + 1} for i in range(len(self.payload or []))])
                if self.mode == "select":
                    return SimpleNamespace(data=[{"client_order_id": c} for c in rec.existing_orphans])
                return SimpleNamespace(data=[])

        return Q()


STATS = [{"recipe_id": "r1", "name": "Lane"}]
RESULTS = {"r1": {"_created_at": "2026-12-02T17:30:00Z", "executed_signals": [{"ticker": "SPY", "action": "BUY"}]}}


def test_the_desk_feed_is_written_before_it_is_pruned():
    rec = Recorder()
    _write_desk_materialisations(rec, STATS, RESULTS)

    order = [c[0] for c in rec.calls if c[1] == "recipe_desk_feed"]
    assert order, rec.calls
    assert "insert" in order
    assert "delete_all" not in order


def test_a_failed_insert_never_empties_the_tape():
    rec = Recorder(insert_raises=True)
    _write_desk_materialisations(rec, STATS, RESULTS)

    assert not [c for c in rec.calls if c[0] in ("delete_all", "prune")]


def test_a_known_orphan_is_written_without_the_foreign_key_attempt():
    rec = Recorder(existing_orphans=["gone__SPY__BUY__t9"])

    written = upsert_rows(
        rec,
        [{"client_order_id": "gone__SPY__BUY__t9", "trade_id": "t9", "symbol": "SPY", "status": "FILLED"}],
    )

    assert written == 1
    assert ("upsert", "order_attestations") in rec.calls
