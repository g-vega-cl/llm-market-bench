"""Hermetic TDD tests for live eToro close guard and live sleeve-equity sizing."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from execution.etoro_mirror import mirror_recent_trades, sync_initial_holdings
from execution.test_etoro_mirror import _FakeEtoroClient, _seed_db


def test_close_skips_and_marks_db_closed_when_managed_position_missing_on_etoro():
    now = datetime(2026, 12, 24, 16, 0, 0, tzinfo=UTC)
    open_id = str(uuid4())
    close_trade_id = str(uuid4())
    db = _seed_db(
        trades=[
            {
                "id": close_trade_id,
                "portfolio_id": "p-gem",
                "ticker": "AVGO",
                "signal": "SELL",
                "quantity": 5,
                "price": 400.0,
                "executed_at": (now - timedelta(minutes=1)).isoformat(),
            }
        ]
    )
    db.tables["etoro_orders"].append(
        {
            "id": open_id,
            "trade_id": str(uuid4()),
            "mode": "demo",
            "owner_id": "gemini-flash-lite",
            "source_ticker": "AVGO",
            "source_signal": "BUY",
            "execution_ticker": "AVGO",
            "execution_action": "OPEN_LONG",
            "instrument_id": 4236,
            "x_request_id": str(uuid4()),
            "amount_usd": 300.0,
            "remaining_amount_usd": 300.0,
            "units": 0.75,
            "remaining_units": 0.75,
            "etoro_position_id": 777999,
            "status": "FILLED",
            "closed_at": None,
        }
    )
    # eToro live portfolio does NOT contain 777999 (only personal positions 999001/999002).
    client = _FakeEtoroClient(mode="demo")
    res = mirror_recent_trades(db, client, now=now, start_at="2026-12-24T15:00:00+00:00")
    assert res["submitted"] == 0
    assert res["skipped"] == 1
    assert client.closed == []

    open_row = db.tables["etoro_orders"][0]
    assert open_row["closed_at"] is not None
    assert float(open_row["remaining_units"]) == 0.0
    assert float(open_row["remaining_amount_usd"]) == 0.0

    skip_row = db.tables["etoro_orders"][1]
    assert skip_row["trade_id"] == close_trade_id
    assert skip_row["execution_action"] == "CLOSE_POSITION"
    assert skip_row["status"] == "SKIPPED"


def test_close_only_sends_for_live_managed_positions_not_stale_ones():
    now = datetime(2026, 12, 24, 16, 0, 0, tzinfo=UTC)
    db = _seed_db(
        trades=[
            {
                "id": str(uuid4()),
                "portfolio_id": "p-gem",
                "ticker": "AVGO",
                "signal": "SELL",
                "quantity": 5,
                "price": 400.0,
                "executed_at": (now - timedelta(minutes=1)).isoformat(),
            }
        ]
    )
    db.tables["etoro_orders"].extend(
        [
            {
                "id": str(uuid4()),
                "trade_id": str(uuid4()),
                "mode": "demo",
                "owner_id": "gemini-flash-lite",
                "source_ticker": "AVGO",
                "source_signal": "BUY",
                "execution_ticker": "AVGO",
                "execution_action": "OPEN_LONG",
                "instrument_id": 4236,
                "x_request_id": str(uuid4()),
                "amount_usd": 200.0,
                "remaining_amount_usd": 200.0,
                "units": 0.5,
                "remaining_units": 0.5,
                "etoro_position_id": 777111,  # gone on eToro
                "status": "FILLED",
                "closed_at": None,
                "created_at": (now - timedelta(days=2)).isoformat(),
            },
            {
                "id": str(uuid4()),
                "trade_id": str(uuid4()),
                "mode": "demo",
                "owner_id": "gemini-flash-lite",
                "source_ticker": "AVGO",
                "source_signal": "BUY",
                "execution_ticker": "AVGO",
                "execution_action": "OPEN_LONG",
                "instrument_id": 4236,
                "x_request_id": str(uuid4()),
                "amount_usd": 250.0,
                "remaining_amount_usd": 250.0,
                "units": 0.625,
                "remaining_units": 0.625,
                "etoro_position_id": 777222,  # still live on eToro
                "status": "FILLED",
                "closed_at": None,
                "created_at": (now - timedelta(days=1)).isoformat(),
            },
        ]
    )
    client = _FakeEtoroClient(mode="demo")
    client.personal_positions.append({"positionID": 777222, "instrumentID": 4236, "amount": 250.0})

    res = mirror_recent_trades(db, client, now=now, start_at="2026-12-24T15:00:00+00:00")
    assert res["submitted"] == 1
    assert len(client.closed) == 1
    assert client.closed[0]["position_id"] == 777222
    assert db.tables["etoro_orders"][0]["closed_at"] is not None
    assert float(db.tables["etoro_orders"][0]["remaining_amount_usd"]) == 0.0


def test_close_fails_closed_when_live_portfolio_fetch_fails():
    now = datetime(2026, 12, 24, 16, 0, 0, tzinfo=UTC)
    db = _seed_db(
        trades=[
            {
                "id": str(uuid4()),
                "portfolio_id": "p-gem",
                "ticker": "AVGO",
                "signal": "SELL",
                "quantity": 5,
                "price": 400.0,
                "executed_at": (now - timedelta(minutes=1)).isoformat(),
            }
        ]
    )
    client = _FakeEtoroClient(mode="demo")

    def _boom():
        raise RuntimeError("eToro 503")

    client.get_portfolio = _boom  # type: ignore[method-assign]

    with pytest.raises(RuntimeError, match="eToro 503"):
        mirror_recent_trades(db, client, now=now, start_at="2026-12-24T15:00:00+00:00")
    assert client.closed == []
    assert db.tables["etoro_orders"] == []


def test_live_sleeve_equity_excludes_personal_and_preserves_equity_across_same_tick_opens():
    now = datetime(2026, 12, 24, 16, 0, 0, tzinfo=UTC)
    t1 = (now - timedelta(minutes=2)).isoformat()
    t2 = (now - timedelta(minutes=1)).isoformat()
    # Credit = $1,600, personal positions = $1,300 (must be IGNORED!).
    # Managed open = $400 (live position 777333 in etoro_orders).
    # So total managed equity = $1,600 + $400 = $2,000 -> sleeve_equity = $1,000 (NOT $1,500!).
    db = _seed_db(
        trades=[
            {
                "id": str(uuid4()),
                "portfolio_id": "p-gem",
                "ticker": "AAPL",
                "signal": "BUY",
                "quantity": 10,
                "price": 200.0,  # 20% of $10k paper equity -> 20% of $1,000 = $200.00
                "executed_at": t1,
            },
            {
                "id": str(uuid4()),
                "portfolio_id": "p-gem",
                "ticker": "PG",
                "signal": "BUY",
                "quantity": 10,
                "price": 200.0,  # Same tick: equity stays $2,000 ($1,400 credit + $600 managed) -> $200.00
                "executed_at": t2,
            },
        ]
    )
    db.tables["etoro_orders"].append(
        {
            "id": str(uuid4()),
            "trade_id": str(uuid4()),
            "mode": "demo",
            "owner_id": "sys-max-pain",
            "source_ticker": "SPY",
            "source_signal": "BUY",
            "execution_ticker": "SPY",
            "execution_action": "OPEN_LONG",
            "instrument_id": 3000,
            "x_request_id": str(uuid4()),
            "amount_usd": 400.0,
            "remaining_amount_usd": 400.0,
            "etoro_position_id": 777333,
            "status": "FILLED",
            "closed_at": None,
        }
    )
    client = _FakeEtoroClient(mode="demo", credit=Decimal("1600.00"))
    # Personal positions total $1,300 (must NOT inflate sleeve equity)
    client.personal_positions.append({"positionID": 777333, "instrumentID": 3000, "amount": 400.0})

    res = mirror_recent_trades(db, client, now=now, start_at="2026-12-24T15:00:00+00:00")
    assert res["submitted"] == 2
    assert client.opened[0]["amount_usd"] == Decimal("200.00")
    assert client.opened[1]["amount_usd"] == Decimal("200.00")


def test_live_sleeve_equity_capped_at_1500_when_demo_has_large_credit():
    db = _seed_db(
        trades=[],
        positions=[
            {"portfolio_id": "p-gem", "ticker": "AVGO", "quantity": 5, "average_cost_basis": 400.0},  # 20%
        ],
    )
    client = _FakeEtoroClient(mode="demo", credit=Decimal("88370.85"))
    preview = sync_initial_holdings(db, client, owner_id="gemini-flash-lite", confirm=False)
    # Capped at $1,500 sleeve equity -> 20% = $300.00
    assert Decimal(str(preview["planned"][0]["amount_usd"])) == Decimal("300.00")


@pytest.mark.parametrize(
    "bad_snapshot",
    [
        {"credit": Decimal("1000.00")},
        {"credit": Decimal("1000.00"), "positions": None},
        {"credit": Decimal("1000.00"), "positions": ["not-a-dict"]},
        {"credit": Decimal("1000.00"), "positions": [{"instrumentID": 1001, "amount": 100.0}]},
    ],
)
def test_close_fails_closed_on_malformed_portfolio_snapshot(bad_snapshot):
    now = datetime(2026, 12, 24, 16, 0, 0, tzinfo=UTC)
    open_id = str(uuid4())
    db = _seed_db(
        trades=[
            {
                "id": str(uuid4()),
                "portfolio_id": "p-gem",
                "ticker": "AVGO",
                "signal": "SELL",
                "quantity": 5,
                "price": 400.0,
                "executed_at": (now - timedelta(minutes=1)).isoformat(),
            }
        ]
    )
    db.tables["etoro_orders"].append(
        {
            "id": open_id,
            "trade_id": str(uuid4()),
            "mode": "demo",
            "owner_id": "gemini-flash-lite",
            "source_ticker": "AVGO",
            "source_signal": "BUY",
            "execution_ticker": "AVGO",
            "execution_action": "OPEN_LONG",
            "instrument_id": 4236,
            "x_request_id": str(uuid4()),
            "amount_usd": 300.0,
            "remaining_amount_usd": 300.0,
            "units": 0.75,
            "remaining_units": 0.75,
            "etoro_position_id": 777555,
            "status": "FILLED",
            "closed_at": None,
        }
    )
    client = _FakeEtoroClient(mode="demo")
    client.get_portfolio = lambda: bad_snapshot  # type: ignore[method-assign]
    with pytest.raises(RuntimeError, match="Malformed eToro portfolio snapshot"):
        mirror_recent_trades(db, client, now=now, start_at="2026-12-24T15:00:00+00:00")
    assert client.closed == []
    # Open row MUST remain unclosed!
    assert db.tables["etoro_orders"][0]["closed_at"] is None
    assert len(db.tables["etoro_orders"]) == 1
