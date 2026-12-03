"""Hermetic tests for the Max Pain audit-trail writer.

Zero sockets, zero sleeps: the Supabase client is a recording double.
"""

from datetime import UTC, datetime

from execution.max_pain_history import build_attempt, record_max_pain_history, tick_key
from execution.providers.massive import calculate_max_pain


class _Table:
    def __init__(self, client, name):
        self._client = client
        self._name = name

    def upsert(self, rows, **kwargs):
        if self._client.fail_on == self._name:
            raise RuntimeError(f"{self._name} unavailable")
        self._client.writes.append((self._name, rows, kwargs))
        return self

    def execute(self):
        return self


class _Client:
    def __init__(self, fail_on=None):
        self.writes: list[tuple[str, list[dict], dict]] = []
        self.fail_on = fail_on

    def table(self, name):
        return _Table(self, name)


# Call OI 2400 vs put OI 2200 at 646 and a put wall at 644 makes 644 the min-payout strike.
OI_BY_STRIKE = {
    "642.0": {"c": 1200, "p": 3400},
    "644.0": {"c": 1800, "p": 4200},
    "646.0": {"c": 900, "p": 1100},
}

METRICS = {
    "max_pain": 644.0,
    "expiration": "2026-11-27",
    "put_call_oi_ratio": 1.4,
    "oi_date": "2026-11-25",
    "oi_age_days": 2,
    "n_strikes": 3,
    "n_contracts": 6,
    "source": "alpaca_open_interest",
    "oi_by_strike": OI_BY_STRIKE,
}


def _rebuilt_contracts(oi_by_strike: dict[str, dict[str, int]]) -> list[dict]:
    rows = []
    for strike, sides in oi_by_strike.items():
        for contract_type, side in (("call", "c"), ("put", "p")):
            if sides[side]:
                rows.append(
                    {
                        "details": {"strike_price": float(strike), "contract_type": contract_type},
                        "open_interest": sides[side],
                    }
                )
    return rows


def test_tick_key_is_et_second():
    utc = datetime(2026, 12, 3, 14, 33, 11, tzinfo=UTC)
    assert tick_key(utc) == "2026-12-03T09:33:11"


def test_stored_chain_rederives_the_strike():
    """The audit row must be reproducible: feed oi_by_strike back through calculate_max_pain."""
    assert calculate_max_pain(_rebuilt_contracts(OI_BY_STRIKE)) == METRICS["max_pain"]


def test_record_writes_one_snapshot_per_attempt_and_one_chain_per_expiry():
    client = _Client()
    attempts = [
        build_attempt("SPY", "hold", "holding_keep", METRICS, spot=641.0, discount_pct=0.47),
        build_attempt("SPY", "screen", "skip_discount", METRICS, spot=641.0, discount_pct=0.47),
    ]

    written = record_max_pain_history(
        client,
        portfolio_id="d282af37-5184-4aee-bf07-1ab63e0daeeb",
        session_date="2026-11-27",
        captured_at=datetime(2026, 11, 27, 14, 39, 16, tzinfo=UTC),
        attempts=attempts,
    )

    assert written == 2
    assert [name for name, _rows, _kw in client.writes] == ["max_pain_chains", "max_pain_snapshots"]

    _name, chains, chain_kwargs = client.writes[0]
    assert len(chains) == 1  # both attempts share (SPY, 2026-11-27)
    assert chains[0]["strike"] == 644.0
    assert chains[0]["oi_by_strike"] == OI_BY_STRIKE
    assert chain_kwargs == {"on_conflict": "ticker,expiration", "ignore_duplicates": True}

    _name, rows, row_kwargs = client.writes[1]
    assert row_kwargs == {
        "on_conflict": "portfolio_id,ticker,phase,tick_key",
        "ignore_duplicates": True,
    }
    assert [row["outcome"] for row in rows] == ["holding_keep", "skip_discount"]
    assert all(row["tick_key"] == "2026-11-27T09:39:16" for row in rows)
    assert all(row["captured_at"] == "2026-11-27T14:39:16+00:00" for row in rows)
    assert all(row["session_date"] == "2026-11-27" for row in rows)
    assert all(row["portfolio_id"] == "d282af37-5184-4aee-bf07-1ab63e0daeeb" for row in rows)
    # The chain never leaks into the snapshot payload.
    assert all("_chain" not in row and "oi_by_strike" not in row for row in rows)


def test_attempt_without_a_chain_writes_no_chain_row():
    client = _Client()
    record_max_pain_history(
        client,
        portfolio_id="p",
        session_date="2026-12-03",
        captured_at=datetime(2026, 12, 3, 14, 33, tzinfo=UTC),
        attempts=[build_attempt("QQQ", "screen", "skip_no_chain", skip_reason="no chain")],
    )
    assert [name for name, _rows, _kw in client.writes] == ["max_pain_snapshots"]


def test_none_client_is_a_silent_noop():
    attempts = [build_attempt("SPY", "screen", "skip_discount", METRICS)]
    assert (
        record_max_pain_history(
            None,
            portfolio_id="p",
            session_date="2026-12-03",
            captured_at=datetime(2026, 12, 3, 14, 33, tzinfo=UTC),
            attempts=attempts,
        )
        == 0
    )


def test_write_failure_is_logged_not_raised(caplog):
    client = _Client(fail_on="max_pain_snapshots")
    attempts = [build_attempt("SPY", "screen", "skip_discount", METRICS)]
    with caplog.at_level("ERROR", logger="engine"):
        written = record_max_pain_history(
            client,
            portfolio_id="p",
            session_date="2026-12-03",
            captured_at=datetime(2026, 12, 3, 14, 33, tzinfo=UTC),
            attempts=attempts,
        )
    assert written == 0
    assert "snapshot history write failed" in caplog.text


def test_every_recorded_outcome_exists_in_the_migration_check():
    """The CHECK constraint must accept every outcome the task writes, or rows vanish silently."""
    import re
    from pathlib import Path

    candidates = [
        Path("../../supabase/migrations/20261203120000_max_pain_history.sql"),
        Path("supabase/migrations/20261203120000_max_pain_history.sql"),
    ]
    sql = next(path.read_text() for path in candidates if path.exists())
    block = re.search(r"outcome IN \((.*?)\)\s*,", sql, re.S)
    assert block, "outcome CHECK not found in the migration"

    allowed = set(re.findall(r"'([a-z0-9_]+)'", block.group(1)))
    emitted = {
        "entered",
        "entry_failed",
        "skip_no_order",
        "skip_discount",
        "skip_not_0dte",
        "skip_no_chain",
        "skip_no_strike",
        "skip_no_spot",
        "skip_already_entered",
        "skip_jev",
        "holding_keep",
        "holding_exit",
    }
    assert allowed == emitted
    # The writer connects as service_role; without these grants every upsert fails 42501.
    assert "GRANT SELECT, INSERT, UPDATE ON public.max_pain_chains TO service_role;" in sql
    assert "GRANT SELECT, INSERT, UPDATE ON public.max_pain_snapshots TO service_role;" in sql


def test_partial_attempt_does_not_emit_a_chain_row():
    """Chain columns are NOT NULL and ship as one bulk upsert, so skip incomplete rows."""
    client = _Client()
    record_max_pain_history(
        client,
        portfolio_id="p",
        session_date="2026-12-03",
        captured_at=datetime(2026, 12, 3, 14, 33, tzinfo=UTC),
        attempts=[
            {
                "ticker": "SPY",
                "phase": "screen",
                "outcome": "entered",
                "expiration": "2026-12-03",
                "strike": None,
                "n_strikes": 120,
                "n_contracts": 200,
                "_chain": {"644.0": {"c": 1, "p": 2}},
            }
        ],
    )
    assert [name for name, _rows, _kw in client.writes] == ["max_pain_snapshots"]
