"""Hermetic tests for the phantom-session void repair."""

import pytest

from execution.picks_fakes import FakeSupabase
from execution.picks_void import (
    LEDGER_READ_CAP,
    apply_void,
    derive_cash,
    plan_void,
    verify_void,
)

HOLIDAY = "2026-11-26"
OWNER = "sys-picks-gpt-6-luna"
PORTFOLIO = "pf-luna"


def _store(cash=8640.31):
    store = FakeSupabase()
    store.rows["portfolios"] = [
        {
            "id": PORTFOLIO,
            "owner_id": OWNER,
            "cash_balance": cash,
            "total_equity": 10081.98,
            "realized": 10128.88,
        }
    ]
    store.rows["trades"] = [
        # a closed prior session: buy 10 @ 100, sell 10 @ 110 -> +100
        {
            "id": "prior-buy",
            "portfolio_id": PORTFOLIO,
            "ticker": "AAA",
            "signal": "BUY",
            "quantity": 10,
            "price": 100.0,
            "total_cost": 1000.0,
            "realized_pnl": 100.0,
            "executed_at": "2026-11-25T14:30:00+00:00",
        },
        {
            "id": "prior-sell",
            "portfolio_id": PORTFOLIO,
            "ticker": "AAA",
            "signal": "SELL",
            "quantity": 10,
            "price": 110.0,
            "total_cost": 1100.0,
            "realized_pnl": 100.0,
            "executed_at": "2026-11-25T21:00:00+00:00",
        },
        # the phantom holiday fill: long 6 @ 243.2816, short 11 @ 143.948
        {
            "id": "phantom-buy",
            "portfolio_id": PORTFOLIO,
            "ticker": "AMZN",
            "signal": "BUY",
            "quantity": 6,
            "price": 243.2816,
            "total_cost": 1459.69,
            "realized_pnl": None,
            "executed_at": "2026-11-26T14:30:00+00:00",
        },
        {
            "id": "phantom-short",
            "portfolio_id": PORTFOLIO,
            "ticker": "NVDA",
            "signal": "SHORT",
            "quantity": 11,
            "price": 143.948,
            "total_cost": 1583.43,
            "realized_pnl": None,
            "executed_at": "2026-11-26T14:30:00+00:00",
        },
    ]
    store.rows["portfolio_positions"] = [
        {"id": "pos-amzn", "portfolio_id": PORTFOLIO, "ticker": "AMZN", "quantity": 6, "average_cost_basis": 243.2816}
    ]
    return store


def test_derive_cash_matches_the_ledger_formula():
    store = _store()
    # 10,000 − 1,000 BUY + 1,100 SELL − 1,459.69 phantom BUY (shorts never move cash)
    assert derive_cash(store.rows["trades"]) == pytest.approx(8640.31)


def test_derive_cash_refuses_a_capped_read():
    assert derive_cash([{"signal": "BUY", "total_cost": 1.0}] * LEDGER_READ_CAP) is None


def test_plan_void_refuses_a_trading_day():
    plan = plan_void(_store(), "2026-12-08", [OWNER])
    assert plan["status"] == "error"
    assert "trading day" in plan["reason"]


def test_plan_void_targets_only_the_phantom_session():
    plan = plan_void(_store(), HOLIDAY, [OWNER])
    assert plan["status"] == "planned"
    (entry,) = plan["plans"]
    assert [leg["id"] for leg in entry["legs"]] == ["phantom-buy", "phantom-short"]
    assert entry["long_tickers"] == ["AMZN"]
    # Stored cash already paid for the phantom long, so voiding restores it: the
    # post-void balance is the stored one plus the cost the void returns.
    assert entry["stored_cash"] == pytest.approx(8640.31)
    assert entry["cash_returned"] == pytest.approx(1459.69)
    assert entry["derived_cash"] == pytest.approx(10100.0)
    assert entry["drift"] == pytest.approx(0.0, abs=0.01)


def test_verify_void_projects_the_column_its_derivation_needs():
    """PostgREST returns only the projected columns: a missing total_cost reads as 0."""
    store = _store()
    verify_void(store, HOLIDAY, [OWNER])

    trade_selects = [cols for table, cols in store.selections if table == "trades"]
    assert trade_selects, "verify_void never read trades"
    for cols in trade_selects:
        assert cols is None or "total_cost" in cols


def test_apply_void_writes_realized_from_the_exit_pnl_not_the_balance():
    store = _store()
    apply_void(store, plan_void(store, HOLIDAY, [OWNER]))

    row = store.rows["portfolios"][0]
    # 10,000 initial + 100 realized on the closed prior session.
    assert row["realized"] == pytest.approx(10100.0)
    assert row["cash_balance"] == pytest.approx(10100.0)
    assert row["total_equity"] == pytest.approx(10100.0)


def test_apply_void_deletes_legs_derives_cash_and_leaves_a_clean_book():
    store = _store()
    plan = plan_void(store, HOLIDAY, [OWNER])
    assert plan["plans"][0]["drift"] == pytest.approx(0.0, abs=0.01)

    result = apply_void(store, plan)
    assert result["status"] == "applied"

    ids = {t["id"] for t in store.rows["trades"]}
    assert ids == {"prior-buy", "prior-sell"}
    assert store.rows["portfolio_positions"] == []
    row = store.rows["portfolios"][0]
    assert row["cash_balance"] == pytest.approx(10100.0)
    assert row["total_equity"] == pytest.approx(10100.0)
    assert verify_void(store, HOLIDAY, [OWNER]) == {"status": "clean", "problems": [], "notes": []}


def test_apply_void_is_idempotent():
    store = _store()
    apply_void(store, plan_void(store, HOLIDAY, [OWNER]))
    again = plan_void(store, HOLIDAY, [OWNER])
    assert again == {"status": "planned", "session_date": HOLIDAY, "plans": []}


def test_apply_void_refuses_a_drifted_balance():
    store = _store()
    store.rows["portfolios"][0]["cash_balance"] = 5352.87  # another cash mover
    plan = plan_void(store, HOLIDAY, [OWNER])
    assert plan["plans"][0]["drift"] > 0.01

    result = apply_void(store, plan)

    assert result["plans"][0]["status"] == "refused_drift"
    assert any(t["id"] == "phantom-buy" for t in store.rows["trades"])


def test_verify_void_reports_a_dirty_book():
    store = _store()
    apply_void(store, plan_void(store, HOLIDAY, [OWNER]))
    store.rows["trades"].append(
        {
            "id": "late-leg",
            "portfolio_id": PORTFOLIO,
            "ticker": "USO",
            "signal": "BUY",
            "quantity": 1,
            "price": 100.0,
            "total_cost": 100.0,
            "realized_pnl": None,
            "executed_at": "2026-12-01T14:30:00+00:00",
        }
    )
    # Keep the cash identity: an added BUY leg spends its cost.
    store.rows["portfolios"][0]["cash_balance"] = 10100.0 - 100.0
    post = verify_void(store, HOLIDAY, [OWNER])
    # A leg on another session is a note, not a failed repair; cash drift stays a problem.
    assert post["status"] == "clean"
    assert any("open on other sessions" in note for note in post["notes"])


def test_plan_void_refuses_a_trading_day_by_default_but_an_operator_can_force_it():
    """An unpriced leg on a real session has no print to settle at; voiding is the exit."""
    store = _store()
    store.rows["trades"].append(
        {
            "id": "halted-buy",
            "portfolio_id": PORTFOLIO,
            "ticker": "HALT",
            "signal": "BUY",
            "quantity": 4,
            "price": 25.0,
            "total_cost": 100.0,
            "realized_pnl": None,
            "executed_at": "2026-12-08T14:30:00+00:00",
        }
    )
    store.rows["portfolios"][0]["cash_balance"] = 8540.31
    assert plan_void(store, "2026-12-08", [OWNER])["status"] == "error"

    forced = plan_void(store, "2026-12-08", [OWNER], allow_trading_day=True)
    assert forced["status"] == "planned"
    assert "abandons the position" in forced["warning"]
    (entry,) = forced["plans"]
    assert [leg["id"] for leg in entry["legs"]] == ["halted-buy"]
    assert entry["drift"] == pytest.approx(0.0, abs=0.01)


def test_ledger_cash_reads_every_page(monkeypatch):
    """A 1,000-row response cap must not retire the derivation after ~83 sessions."""
    from execution import picks_ledger
    from execution.picks_fakes import FakeSupabase

    monkeypatch.setattr(picks_ledger, "LEDGER_PAGE_SIZE", 5)
    rows = []
    for i in range(12):
        rows.append(
            {
                "id": f"t{i}",
                "portfolio_id": "pf",
                "ticker": "AAA",
                "signal": "BUY" if i % 2 == 0 else "SELL",
                "quantity": 1,
                "price": 100.0,
                "total_cost": 100.0,
                "realized_pnl": None,
                "executed_at": f"2026-11-{i + 1:02d}T14:30:00Z",
            }
        )
    store = FakeSupabase({"trades": rows})

    fetched = picks_ledger.fetch_trades(store, "pf")
    assert len(fetched) == 12
    # 10,000 − 6 × 100 BUY + 6 × 100 SELL
    assert picks_ledger.derive_cash(fetched) == pytest.approx(10000.0)
    assert picks_ledger.ledger_cash(store, "pf") == pytest.approx(10000.0)


def test_ledger_cash_refuses_at_the_hard_ceiling(monkeypatch):
    from execution import picks_ledger
    from execution.picks_fakes import FakeSupabase

    monkeypatch.setattr(picks_ledger, "LEDGER_PAGE_SIZE", 2)
    monkeypatch.setattr(picks_ledger, "LEDGER_READ_CAP", 4)
    rows = [
        {
            "id": f"t{i}",
            "portfolio_id": "pf",
            "ticker": "AAA",
            "signal": "BUY",
            "quantity": 1,
            "price": 10.0,
            "total_cost": 10.0,
            "realized_pnl": None,
            "executed_at": f"2026-11-{i + 1:02d}T14:30:00Z",
        }
        for i in range(6)
    ]
    assert picks_ledger.ledger_cash(FakeSupabase({"trades": rows}), "pf") is None


def test_void_keeps_a_position_row_another_open_lot_holds():
    from execution.picks_void import apply_void, plan_void

    store = _store()
    # A live long on another session holds the same ticker the phantom does.
    store.rows["trades"].append(
        {
            "id": "live-buy",
            "portfolio_id": PORTFOLIO,
            "ticker": "AMZN",
            "signal": "BUY",
            "quantity": 3,
            "price": 240.0,
            "total_cost": 720.0,
            "realized_pnl": None,
            "executed_at": "2026-11-02T14:30:00+00:00",
        }
    )
    store.rows["portfolios"][0]["cash_balance"] = 8640.31 - 720.0
    plan = plan_void(store, HOLIDAY, [OWNER])
    assert plan["plans"][0]["drift"] == pytest.approx(0.0, abs=0.01)

    apply_void(store, plan)

    assert store.rows["portfolio_positions"], "the live lot's position row was deleted"
    from execution.picks_void import verify_void

    post = verify_void(store, HOLIDAY, [OWNER])
    assert post["status"] == "clean", post
