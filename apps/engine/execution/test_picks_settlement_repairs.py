"""Repair-path regressions for the sys-picks settlement (paired closes, alerts)."""

import pytest

from execution.picks_fakes import (
    LONG_TICKERS,
    PICKS_MODEL_TRACKS,
    SESSION,
    SHORT_TICKERS,
    FakeSupabase,
    open_price_map,
    seed_session,
    stored_portfolio_getter,
)
from execution.picks_settlement import STUCK_LANE_TITLE
from execution.stock_picks_trading import (
    SESSION_OPEN_ET,
    execute_picks_entries,
    execute_picks_exits,
    picks_owner_id,
)
from execution.test_picks_settlement import NEXT, _open_entries, _seed_next_session


@pytest.fixture(autouse=True)
def alpaca_mirror(monkeypatch):
    """Never reach the shared Alpaca paper account from a slice test."""
    calls = []

    async def _capture(legs, owner_id):
        calls.append((owner_id, legs))

    monkeypatch.setattr("execution.stock_picks_trading._mirror_long_legs_to_alpaca", _capture)
    return calls


@pytest.mark.asyncio
async def test_an_owner_whose_settlement_failed_does_not_enter(alpaca_mirror, monkeypatch):
    """`blocked` must gate the entry itself, not just rewrite the skip reason."""
    store = seed_session(FakeSupabase(), session=SESSION)
    portfolios, getter = stored_portfolio_getter(store)
    await execute_picks_entries(
        SESSION,
        price_map=open_price_map(),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
        live_date=SESSION,
    )
    _seed_next_session(store)
    consensus = portfolios[picks_owner_id("consensus")]
    consensus_ids = {str(t["id"]) for t in store.rows["trades"] if str(t.get("portfolio_id")) == str(consensus.id)}

    from execution import stock_picks_trading as lane

    real_exit = lane.execute_picks_exits

    async def _exit_with_a_lost_credit(session_date, price_map, **kwargs):
        if set(kwargs.get("only_entry_ids") or ()) == consensus_ids:
            raise RuntimeError("cash write failed")
        return await real_exit(session_date, price_map, **kwargs)

    monkeypatch.setattr(lane, "execute_picks_exits", _exit_with_a_lost_credit)

    result = await execute_picks_entries(
        NEXT,
        price_map=open_price_map(),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
        live_date=NEXT,
    )

    assert result["settlement_blocked"] == ["sys-picks-consensus"]
    assert result["skipped"]["sys-picks-consensus"] == "prior legs unsettled (2026-11-19)"
    assert "sys-picks-consensus" not in result["portfolios"]
    # The other three books settled and entered.
    assert len(result["portfolios"]) == 3
    assert len(_open_entries(store, consensus.id, day=NEXT)) == 0


@pytest.mark.asyncio
async def test_exit_writes_the_ledger_balance_when_stored_cash_is_short(alpaca_mirror):
    """A lost credit must not survive the next close: the rows are the balance."""
    store = seed_session(FakeSupabase(), session=SESSION)
    portfolios, getter = stored_portfolio_getter(store)
    await execute_picks_entries(
        SESSION,
        price_map=open_price_map(),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
        live_date=SESSION,
    )
    consensus = portfolios[picks_owner_id("consensus")]
    consensus.cash_balance -= 1000.0  # an earlier close credited nothing
    row = next(r for r in store.rows["portfolios"] if r["id"] == consensus.id)
    row["cash_balance"] = consensus.cash_balance

    await execute_picks_exits(
        NEXT,
        price_map=open_price_map(price=101.0),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
    )

    from execution.picks_ledger import ledger_cash

    expected = ledger_cash(store, consensus.id)
    assert expected is not None
    assert consensus.cash_balance == pytest.approx(expected)
    assert consensus.cash_balance > 9500.0


@pytest.mark.asyncio
async def test_exit_leaves_a_phantom_leg_for_the_void_repair(alpaca_mirror):
    """The 16:00 sweep must not sell a leg that was never legally opened."""
    store = seed_session(FakeSupabase(), session=SESSION)
    portfolios, getter = stored_portfolio_getter(store)
    await execute_picks_entries(
        SESSION,
        price_map=open_price_map(),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
        live_date=SESSION,
    )
    consensus = portfolios[picks_owner_id("consensus")]
    store.rows["trades"].append(
        {
            "id": "holiday-buy",
            "portfolio_id": consensus.id,
            "ticker": "AMZN",
            "signal": "BUY",
            "quantity": 5,
            "price": 243.28,
            "total_cost": 1216.4,
            "realized_pnl": None,
            "executed_at": "2026-11-26T14:30:00+00:00",
        }
    )

    price_map = open_price_map(price=243.28, tickers=LONG_TICKERS + SHORT_TICKERS + ["AMZN"])

    result = await execute_picks_exits(
        "2026-11-27",
        price_map=price_map,
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
    )

    assert result["status"] == "success"
    assert "sys-picks-consensus" in result["portfolios"], result["skipped"]
    # The genuine 2026-11-19 legs closed; the holiday fill did not.
    consensus_closes = [
        t
        for t in store.rows["trades"]
        if str(t.get("portfolio_id")) == str(consensus.id) and t.get("signal") in ("SELL", "COVER")
    ]
    assert len(consensus_closes) == 6
    assert not any(t.get("ticker") == "AMZN" and t.get("signal") in ("SELL", "COVER") for t in store.rows["trades"])
    assert any(t["id"] == "holiday-buy" and t.get("realized_pnl") is None for t in store.rows["trades"])


@pytest.mark.asyncio
async def test_exit_pairs_an_orphaned_close_instead_of_reselling_it(alpaca_mirror):
    """SELL written, entry stamp lost: the next run must pair, not sell again."""
    store = seed_session(FakeSupabase(), session=SESSION)
    portfolios, getter = stored_portfolio_getter(store)
    await execute_picks_entries(
        SESSION,
        price_map=open_price_map(),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
        live_date=SESSION,
    )
    consensus = portfolios[picks_owner_id("consensus")]
    aaa_entry = next(
        t
        for t in store.rows["trades"]
        if str(t.get("portfolio_id")) == str(consensus.id) and t.get("ticker") == "AAA" and t.get("signal") == "BUY"
    )
    # A close wrote its row and died before stamping the entry.
    store.rows["trades"].append(
        {
            "id": "orphan-sell",
            "portfolio_id": consensus.id,
            "ticker": "AAA",
            "signal": "SELL",
            "quantity": aaa_entry["quantity"],
            "price": 101.0,
            "total_cost": aaa_entry["quantity"] * 101.0,
            "realized_pnl": 50.0,
            "realized_pnl_pct": 1.0,
            "executed_at": "2026-11-19T21:00:00Z",
        }
    )
    store.rows["portfolio_positions"] = [
        r for r in store.rows["portfolio_positions"] if not (r["portfolio_id"] == consensus.id and r["ticker"] == "AAA")
    ]

    result = await execute_picks_exits(
        NEXT,
        price_map=open_price_map(price=101.0),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
    )

    assert result["status"] == "success"
    aaa_sells = [
        t
        for t in store.rows["trades"]
        if str(t.get("portfolio_id")) == str(consensus.id) and t.get("ticker") == "AAA" and t.get("signal") == "SELL"
    ]
    assert len(aaa_sells) == 1  # no second sale
    assert next(t for t in store.rows["trades"] if t["id"] == aaa_entry["id"])["realized_pnl"] == pytest.approx(50.0)

    from execution.picks_ledger import ledger_cash

    expected = ledger_cash(store, consensus.id)
    assert expected is not None
    assert consensus.cash_balance == pytest.approx(expected)
    assert consensus.cash_balance < 12000.0


@pytest.mark.asyncio
async def test_dry_run_writes_no_alert(alpaca_mirror):
    store = seed_session(FakeSupabase(), session=SESSION)
    portfolios, getter = stored_portfolio_getter(store)
    await execute_picks_entries(
        SESSION,
        price_map=open_price_map(),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
        live_date=SESSION,
    )
    consensus = portfolios[picks_owner_id("consensus")]
    store.rows["trades"].append(
        {
            "id": "stranded-zzz",
            "portfolio_id": consensus.id,
            "ticker": "ZZZ",
            "signal": "BUY",
            "quantity": 5,
            "price": 10.0,
            "total_cost": 50.0,
            "realized_pnl": None,
            "executed_at": "2026-11-18T14:30:00Z",
        }
    )
    _seed_next_session(store)

    await execute_picks_entries(
        NEXT,
        price_map=open_price_map(),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
        live_date=NEXT,
        dry_run=True,
    )

    assert store.rows.get("system_audits", []) == []
    assert store.count("trades") == 25  # 24 entries + the stranded leg


@pytest.mark.asyncio
async def test_the_alert_resolves_when_the_lane_heals(alpaca_mirror):
    store = seed_session(FakeSupabase(), session=SESSION)
    portfolios, getter = stored_portfolio_getter(store)
    await execute_picks_entries(
        SESSION,
        price_map=open_price_map(),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
        live_date=SESSION,
    )
    consensus = portfolios[picks_owner_id("consensus")]
    store.rows["trades"].append(
        {
            "id": "stranded-zzz",
            "portfolio_id": consensus.id,
            "ticker": "ZZZ",
            "signal": "BUY",
            "quantity": 5,
            "price": 10.0,
            "total_cost": 50.0,
            "realized_pnl": None,
            "executed_at": "2026-11-18T14:30:00Z",
        }
    )
    _seed_next_session(store)
    blocked = await execute_picks_entries(
        NEXT,
        price_map=open_price_map(),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
        live_date=NEXT,
    )
    assert blocked["settlement_blocked"] == ["sys-picks-consensus"]
    (alert,) = [a for a in store.rows["system_audits"] if a["title"] == STUCK_LANE_TITLE]
    assert alert["status"] == "OPEN"

    # The operator prices the stale leg; the next session settles it and the row closes.
    store.rows["trades"] = [t for t in store.rows["trades"] if t["id"] != "stranded-zzz"]
    _seed_next_session(store, session="2026-11-23")
    healed = await execute_picks_entries(
        "2026-11-23",
        price_map=open_price_map(),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
        live_date="2026-11-23",
    )

    assert healed["settlement_blocked"] == []
    assert alert["status"] == "RESOLVED"
    assert alert["resolved_at"] is not None


@pytest.mark.asyncio
async def test_pairing_does_not_steal_the_same_day_settlement_rows(alpaca_mirror):
    """A missed close is settled at 09:30; the 16:00 exit must still sell that day's book.

    The settlement stamps its SELL/COVER rows at `SESSION_OPEN_ET`, the same instant the
    new session's entries carry, so an equal-stamp pairing match would treat today's
    entries as already closed: no sale, no proceeds, and a silently half-booked lane.
    """
    store = seed_session(FakeSupabase(), session=SESSION)
    portfolios, getter = stored_portfolio_getter(store)
    await execute_picks_entries(
        SESSION,
        price_map=open_price_map(),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
        live_date=SESSION,
    )
    # The same 3 UP / 3 DOWN basket as the prior session, so equal-weight sizing gives
    # each leg the same share count the settlement's close rows carry.
    _seed_next_session(store, full=True)

    # 2026-11-19's close never ran; 2026-11-20 enters, which settles it at the open stamp.
    await execute_picks_entries(
        NEXT,
        price_map=open_price_map(),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
        live_date=NEXT,
    )
    consensus = portfolios[picks_owner_id("consensus")]
    day_two_entries = _open_entries(store, consensus.id, day=NEXT)
    assert len(day_two_entries) == 6
    day_two_ids = [t["id"] for t in day_two_entries]

    # 2026-11-20 16:00: the day's own book must be sold at the close print.
    await execute_picks_exits(
        NEXT,
        price_map=open_price_map(price=101.0),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
    )

    assert _open_entries(store, consensus.id) == []
    close_rows = [
        t
        for t in store.rows["trades"]
        if str(t.get("portfolio_id")) == str(consensus.id)
        and t.get("signal") in ("SELL", "COVER")
        and str(t.get("executed_at")) == "2026-11-20T21:00:00Z"
    ]
    # The day's own leg is sold at the close stamp, not paired with the 09:30 settlement.
    assert len(close_rows) == len(day_two_ids)
    stamped = {t["id"]: t.get("realized_pnl") for t in store.rows["trades"]}
    assert all(stamped[entry_id] is not None for entry_id in day_two_ids)

    from execution.picks_ledger import ledger_cash

    assert ledger_cash(store, consensus.id) == pytest.approx(consensus.cash_balance)
    assert consensus.cash_balance > 9000.0


@pytest.mark.asyncio
async def test_alert_resolves_after_a_void_heals_the_lane(alpaca_mirror):
    """The documented repair (void) leaves no stranded leg; the alert must still close."""
    from execution.picks_void import apply_void, plan_void

    store = seed_session(FakeSupabase(), session=SESSION)
    portfolios, getter = stored_portfolio_getter(store)
    await execute_picks_entries(
        SESSION,
        price_map=open_price_map(),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
        live_date=SESSION,
    )
    consensus = portfolios[picks_owner_id("consensus")]
    store.rows["trades"].append(
        {
            "id": "holiday-buy",
            "portfolio_id": consensus.id,
            "ticker": "AMZN",
            "signal": "BUY",
            "quantity": 5,
            "price": 243.28,
            "total_cost": 1216.4,
            "realized_pnl": None,
            "executed_at": "2026-11-26T14:30:00+00:00",
        }
    )
    _seed_next_session(store, session="2026-11-27")
    blocked = await execute_picks_entries(
        "2026-11-27",
        price_map=open_price_map(),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
        live_date="2026-11-27",
    )
    assert blocked["settlement_blocked"] == ["sys-picks-consensus"]
    (alert,) = [a for a in store.rows["system_audits"] if a["title"] == STUCK_LANE_TITLE]
    assert alert["status"] == "OPEN"

    # The operator voids the phantom leg ...
    store.rows["portfolios"][0]["cash_balance"] = 10000.0 - 1216.4
    apply_void(store, plan_void(store, "2026-11-26", [picks_owner_id("consensus")]))
    store.rows["trades"] = [t for t in store.rows["trades"] if t["id"] != "holiday-buy"]
    # ... and the 2026-11-19 legs are closed by an ordinary exit run, so the next entry
    # finds nothing stranded and nothing phantom: the heal path that used to leave the
    # alert OPEN forever.
    await execute_picks_exits(
        "2026-11-27",
        price_map=open_price_map(),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
    )
    assert _open_entries(store, consensus.id) == []

    # The next clean entry closes the alert.
    _seed_next_session(store, session="2026-11-30")
    healed = await execute_picks_entries(
        "2026-11-30",
        price_map=open_price_map(),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
        live_date="2026-11-30",
    )

    assert healed["settlement_blocked"] == []
    assert alert["status"] == "RESOLVED"
    assert alert["resolved_at"] is not None


@pytest.mark.asyncio
async def test_a_flat_book_with_a_lost_credit_is_repaired_by_the_next_exit(alpaca_mirror):
    """Rows written and stamped, balance never persisted: the flat branch must repair it."""
    store = seed_session(FakeSupabase(), session=SESSION)
    portfolios, getter = stored_portfolio_getter(store)
    await execute_picks_entries(
        SESSION,
        price_map=open_price_map(),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
        live_date=SESSION,
    )
    consensus = portfolios[picks_owner_id("consensus")]
    entries = _open_entries(store, consensus.id, day=SESSION)
    assert len(entries) == 6
    # Simulate a close that wrote its rows and stamps, then died before the cash write.
    for entry in entries:
        is_long = entry["signal"] == "BUY"
        store.rows["trades"].append(
            {
                "id": f"close-{entry['id']}",
                "portfolio_id": consensus.id,
                "ticker": entry["ticker"],
                "signal": "SELL" if is_long else "COVER",
                "quantity": entry["quantity"],
                "price": 101.0,
                "total_cost": entry["quantity"] * 101.0,
                "realized_pnl": 10.0,
                "executed_at": "2026-11-19T21:00:00Z",
                "decision_id": entry.get("decision_id"),
            }
        )
        entry["realized_pnl"] = 10.0
        if is_long:
            store.rows["portfolio_positions"] = [
                r
                for r in store.rows["portfolio_positions"]
                if not (r["portfolio_id"] == consensus.id and r["ticker"] == entry["ticker"])
            ]
    stored_before = consensus.cash_balance

    await execute_picks_exits(
        NEXT,
        price_map=open_price_map(price=101.0),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
    )

    from execution.picks_ledger import ledger_cash

    expected = ledger_cash(store, consensus.id)
    assert expected is not None
    assert consensus.cash_balance == pytest.approx(expected)
    assert consensus.cash_balance != pytest.approx(stored_before)


def test_a_malformed_session_is_a_usage_error():
    import pytest as _pytest

    from scripts.void_phantom_legs import main

    with _pytest.raises(SystemExit):
        main(["--session", "not-a-date"])


@pytest.mark.asyncio
async def test_a_day_without_quotes_still_alerts_a_blocked_lane(alpaca_mirror):
    """No price map must not skip the settlement: the block would wait for a basket day."""
    store = seed_session(FakeSupabase(), session=SESSION)
    portfolios, getter = stored_portfolio_getter(store)
    await execute_picks_entries(
        SESSION,
        price_map=open_price_map(),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
        live_date=SESSION,
    )
    _seed_next_session(store, full=True)

    result = await execute_picks_entries(
        NEXT,
        price_map={},
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
        live_date=NEXT,
    )

    assert result["status"] == "skipped"
    assert set(result["settlement_blocked"]) == {picks_owner_id(m) for m in PICKS_MODEL_TRACKS}
    assert len([a for a in store.rows["system_audits"] if a["title"] == STUCK_LANE_TITLE]) == 1


@pytest.mark.asyncio
async def test_a_lost_credit_cannot_unblock_the_lane_on_the_next_tick(alpaca_mirror, monkeypatch):
    """Flat-but-short-cash must be repaired before the entry sizes, not one tick later."""
    store = seed_session(FakeSupabase(), session=SESSION)
    portfolios, getter = stored_portfolio_getter(store)
    await execute_picks_entries(
        SESSION,
        price_map=open_price_map(),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
        live_date=SESSION,
    )
    consensus = portfolios[picks_owner_id("consensus")]
    # Every book's prior close wrote and stamped its rows, then died before the balance
    # write — so no exit runs on the next day and only the entry path can repair it.
    for owner in (picks_owner_id(m) for m in PICKS_MODEL_TRACKS):
        for entry in _open_entries(store, portfolios[owner].id, day=SESSION):
            is_long = entry["signal"] == "BUY"
            store.rows["trades"].append(
                {
                    "id": f"close-{entry['id']}",
                    "portfolio_id": portfolios[owner].id,
                    "ticker": entry["ticker"],
                    "signal": "SELL" if is_long else "COVER",
                    "quantity": entry["quantity"],
                    "price": 101.0,
                    "total_cost": entry["quantity"] * 101.0,
                    "realized_pnl": 10.0,
                    "executed_at": "2026-11-19T21:00:00Z",
                    "decision_id": entry.get("decision_id"),
                }
            )
            entry["realized_pnl"] = 10.0
    stored_before = consensus.cash_balance
    from execution.picks_ledger import ledger_cash

    # What the rows say the book is worth before the new entry sizes.
    repaired = ledger_cash(store, consensus.id)
    assert repaired is not None and repaired > stored_before
    _seed_next_session(store, full=True)

    await execute_picks_entries(
        NEXT,
        price_map=open_price_map(),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
        live_date=NEXT,
    )

    long_cost = sum(
        float(t["total_cost"])
        for t in store.rows["trades"]
        if str(t.get("portfolio_id")) == str(consensus.id)
        and t.get("signal") == "BUY"
        and t.get("realized_pnl") is None
        and str(t.get("executed_at", ""))[:10] == NEXT
    )
    # Sized on the repaired balance (~half of $10.1k), not the stale one (~half of $5.2k);
    # share-count truncation keeps it just under half.
    assert repaired * 0.45 < long_cost < repaired * 0.55
    assert long_cost > stored_before * 0.75
    # ... and the entry leaves cash consistent with the rows it just wrote.
    assert ledger_cash(store, consensus.id) == pytest.approx(consensus.cash_balance)


@pytest.mark.asyncio
async def test_pairing_never_stamps_a_phantom_leg(alpaca_mirror):
    """A holiday leg has no close to pair with, and side must match too."""
    store = seed_session(FakeSupabase(), session=SESSION)
    portfolios, getter = stored_portfolio_getter(store)
    await execute_picks_entries(
        SESSION,
        price_map=open_price_map(),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
        live_date=SESSION,
    )
    consensus = portfolios[picks_owner_id("consensus")]
    store.rows["trades"].append(
        {
            "id": "holiday-buy",
            "portfolio_id": consensus.id,
            "ticker": "AAA",
            "signal": "BUY",
            "quantity": 16,
            "price": 243.28,
            "total_cost": 3892.48,
            "realized_pnl": None,
            "executed_at": "2026-11-26T14:30:00+00:00",
            "decision_id": None,
        }
    )

    # The 09:30 settlement closes the genuine legs and writes their close rows ...
    await execute_picks_exits(
        "2026-11-27",
        price_map=open_price_map(price=101.0),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
        at=SESSION_OPEN_ET,
    )
    # ... and the 16:00 close must not pair the phantom with one of them.
    await execute_picks_exits(
        "2026-11-27",
        price_map=open_price_map(price=101.0),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
    )

    assert any(t["id"] == "holiday-buy" and t.get("realized_pnl") is None for t in store.rows["trades"])
    from execution.picks_void import plan_void

    assert plan_void(store, "2026-11-26", [picks_owner_id("consensus")])["plans"], "void evidence destroyed"
