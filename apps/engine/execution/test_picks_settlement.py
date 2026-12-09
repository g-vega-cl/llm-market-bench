"""Hermetic tests for settling picks legs a missed close left open."""

from datetime import date

import pytest

from execution.picks_fakes import (
    LONG_TICKERS,
    PICKS_MODEL_TRACKS,
    SESSION,
    SHORT_TICKERS,
    FakeSupabase,
    open_price_map,
    portfolio_getter,
    seed_session,
    stored_portfolio_getter,
)
from execution.picks_settlement import (
    STUCK_LANE_TITLE,
    open_legs_by_owner,
    phantom_legs_by_owner,
    settle_before_entries,
    settle_stranded_picks_legs,
    should_settle_before_entry,
)
from execution.stock_picks_trading import (
    execute_picks_entries,
    execute_picks_exits,
    picks_owner_id,
)

NEXT = "2026-11-20"


@pytest.fixture(autouse=True)
def alpaca_mirror(monkeypatch):
    """Never reach the shared Alpaca paper account from a slice test."""
    calls = []

    async def _capture(legs, owner_id):
        calls.append((owner_id, legs))

    monkeypatch.setattr("execution.stock_picks_trading._mirror_long_legs_to_alpaca", _capture)
    return calls


def _seed_next_session(store, models=PICKS_MODEL_TRACKS, ticker="AAA", session=NEXT, full=False):
    for index, model in enumerate(models):
        bid = f"basket-next-{index}"
        store.rows["daily_stock_baskets"].append(
            {"id": bid, "target_date": session, "model_name": model, "status": "pending"}
        )
        if full:
            for rank, name in enumerate(LONG_TICKERS, start=1):
                store.rows["daily_stock_picks"].append(
                    {
                        "id": f"pick-next-{index}-up-{rank}",
                        "basket_id": bid,
                        "target_date": session,
                        "model_name": model,
                        "ticker": name,
                        "direction": "UP",
                        "rank": rank,
                        "confidence": 70.0,
                        "status": "pending",
                    }
                )
            for rank, name in enumerate(SHORT_TICKERS, start=1):
                store.rows["daily_stock_picks"].append(
                    {
                        "id": f"pick-next-{index}-down-{rank}",
                        "basket_id": bid,
                        "target_date": session,
                        "model_name": model,
                        "ticker": name,
                        "direction": "DOWN",
                        "rank": rank,
                        "confidence": 70.0,
                        "status": "pending",
                    }
                )
            continue
        store.rows["daily_stock_picks"].append(
            {
                "id": f"pick-next-{index}",
                "basket_id": bid,
                "target_date": session,
                "model_name": model,
                "ticker": ticker,
                "direction": "UP",
                "rank": 1,
                "confidence": 70.0,
                "status": "pending",
            }
        )


def _open_entries(store, portfolio_id, day=None):
    return [
        t
        for t in store.rows.get("trades", [])
        if str(t.get("portfolio_id")) == str(portfolio_id)
        and t.get("signal") in ("BUY", "SHORT")
        and t.get("realized_pnl") is None
        and (day is None or str(t.get("executed_at", ""))[:10] == day)
    ]


def test_should_settle_before_entry_only_for_the_live_session():
    assert should_settle_before_entry(NEXT, NEXT) is True
    assert should_settle_before_entry(NEXT, "2026-11-21") is False


@pytest.mark.asyncio
async def test_entry_settles_prior_session_legs_then_enters(alpaca_mirror):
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
    cash_after_first = consensus.cash_balance

    result = await execute_picks_entries(
        NEXT,
        price_map=open_price_map(),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
        live_date=NEXT,
    )

    assert result["status"] == "success", result
    assert result["settlement_blocked"] == []
    # The prior session's legs are closed rather than refusing the book forever.
    assert _open_entries(store, consensus.id, day=SESSION) == []
    closes = [
        t
        for t in store.rows["trades"]
        if str(t.get("portfolio_id")) == str(consensus.id) and t.get("signal") in ("SELL", "COVER")
    ]
    assert len(closes) == 6
    # ...and today's basket is on the book at the same 09:30 print.
    assert len(_open_entries(store, consensus.id, day=NEXT)) == 1
    # Settlement credited the long proceeds before the entry sized, so cash is not
    # double-spent: 50% of the settled equity buys today's single long.
    assert consensus.cash_balance > 0
    assert consensus.cash_balance != pytest.approx(cash_after_first)


@pytest.mark.asyncio
async def test_entry_blocks_only_the_owner_with_an_unpriced_stranded_leg(alpaca_mirror):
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
    price_map = open_price_map()  # ZZZ is deliberately missing

    result = await execute_picks_entries(
        NEXT,
        price_map=price_map,
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
        live_date=NEXT,
    )

    assert result["status"] == "success"
    assert result["settlement_blocked"] == ["sys-picks-consensus"]
    assert "prior legs unsettled" in result["skipped"]["sys-picks-consensus"]
    # The unpriced lane still holds its leg; the other three books settled and entered.
    assert any(t["id"] == "stranded-zzz" and t.get("realized_pnl") is None for t in store.rows["trades"])
    assert len(_open_entries(store, consensus.id, day=NEXT)) == 0
    for model in ("deepseek-flash", "MiniMax-M3.1-Flash", "gpt-6-luna"):
        owner = picks_owner_id(model)
        assert len(_open_entries(store, portfolios[owner].id, day=NEXT)) == 1


@pytest.mark.asyncio
async def test_stuck_lane_alert_is_written_once(alpaca_mirror):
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
    for _ in range(2):
        await execute_picks_entries(
            NEXT,
            price_map=open_price_map(),
            get_supabase_client_fn=lambda: store,
            get_or_create_system_portfolio_fn=getter,
            live_date=NEXT,
        )

    alerts = [
        a
        for a in store.rows.get("system_audits", [])
        if a.get("title") == STUCK_LANE_TITLE and a.get("status") == "OPEN"
    ]
    assert len(alerts) == 1
    assert alerts[0]["severity"] == "HIGH"
    # Only the four types the audits page renders reach an operator.
    assert alerts[0]["audit_type"] == "DB_ANOMALY"
    # `system_audits.source_id` is a UUID column: a string key is a 22P02 on insert,
    # which the best-effort handler swallows — the alert would never exist.
    assert alerts[0]["source_id"] is None
    assert alerts[0]["metadata"]["session_date"] == NEXT
    assert "sys-picks-consensus" in alerts[0]["description"]


@pytest.mark.asyncio
async def test_settlement_refuses_to_close_an_unpriced_leg():
    store = seed_session(FakeSupabase(), session=SESSION)
    portfolios, getter = stored_portfolio_getter(store)
    await execute_picks_entries(
        SESSION,
        price_map=open_price_map(),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
        live_date=SESSION,
    )
    stranded = open_legs_by_owner(store, NEXT)
    assert set(stranded) == {picks_owner_id(m) for m in PICKS_MODEL_TRACKS}
    trades_before = len(store.rows["trades"])

    result = await settle_stranded_picks_legs(
        store,
        NEXT,
        {"AAA": 100.0},  # every stranded ticker except AAA is unpriced
        stranded,
        get_or_create_system_portfolio_fn=getter,
    )

    assert result["status"] == "error"
    assert set(result["failed"]) == set(stranded)
    assert len(store.rows["trades"]) == trades_before


def test_open_legs_by_owner_never_mints_a_portfolio_row():
    store = FakeSupabase()
    assert open_legs_by_owner(store, NEXT) == {}
    assert store.rows.get("portfolios", []) == []


@pytest.mark.asyncio
async def test_exit_closes_a_prior_session_leg_and_writes_its_snapshot():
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

    result = await execute_picks_exits(
        NEXT,
        price_map=open_price_map(price=101.0),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
    )

    assert result["status"] == "success"
    assert _open_entries(store, consensus.id) == []
    closes = [
        t
        for t in store.rows["trades"]
        if str(t.get("portfolio_id")) == str(consensus.id) and t.get("signal") in ("SELL", "COVER")
    ]
    assert len(closes) == 6
    assert {str(t["executed_at"])[:10] for t in closes} == {NEXT}
    perf = next(r for r in store.rows["portfolio_performance"] if r["date"] == NEXT)
    assert perf["total_equity"] > 0


@pytest.mark.asyncio
async def test_exit_does_not_touch_a_later_session():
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
    await execute_picks_entries(
        NEXT,
        price_map=open_price_map(),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
        live_date=NEXT,
    )
    consensus = portfolios[picks_owner_id("consensus")]

    await execute_picks_exits(
        SESSION,
        price_map=open_price_map(price=101.0),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
    )

    assert len(_open_entries(store, consensus.id, day=NEXT)) == 1


@pytest.mark.asyncio
async def test_backdated_entry_does_not_settle():
    store = seed_session(FakeSupabase(), session=SESSION)
    _, getter = portfolio_getter()
    blocked = await settle_before_entries(
        store,
        SESSION,
        "2026-11-21",
        open_price_map(),
        get_or_create_system_portfolio_fn=getter,
    )
    assert blocked == set()


def test_holiday_is_not_a_trading_day():
    """The void repair keys off the same calendar gate the fill bypassed."""
    from trading.market_calendar import is_us_trading_day

    assert is_us_trading_day(date(2026, 11, 26)) is False


@pytest.mark.asyncio
async def test_a_phantom_leg_is_never_settled_at_the_next_print(alpaca_mirror):
    """A fill on a session that never traded has no print; closing it fabricates a trip."""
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
            "executed_at": "2026-11-26T14:30:00+00:00",  # Thanksgiving: never traded
        }
    )
    _seed_next_session(store, session="2026-11-27")

    assert "sys-picks-consensus" in phantom_legs_by_owner(store, "2026-11-27")
    tradable_ids = {leg["id"] for legs in open_legs_by_owner(store, "2026-11-27").values() for leg in legs}
    assert "holiday-buy" not in tradable_ids

    result = await execute_picks_entries(
        "2026-11-27",
        price_map=open_price_map(price=243.28),
        get_supabase_client_fn=lambda: store,
        get_or_create_system_portfolio_fn=getter,
        live_date="2026-11-27",
    )

    assert result["settlement_blocked"] == ["sys-picks-consensus"]
    assert result["skipped"]["sys-picks-consensus"] == "prior legs unsettled (2026-11-26)"
    # Nothing was closed at a fabricated print: the phantom leg is still the void's job,
    # while the same book's genuine 2026-11-19 legs settled normally.
    assert not any(
        t for t in store.rows["trades"] if t.get("ticker") == "AMZN" and t.get("signal") in ("SELL", "COVER")
    )
    assert any(t["id"] == "holiday-buy" and t.get("realized_pnl") is None for t in store.rows["trades"])
    consensus_closes = [
        t
        for t in store.rows["trades"]
        if str(t.get("portfolio_id")) == str(consensus.id) and t.get("signal") in ("SELL", "COVER")
    ]
    assert len(consensus_closes) == 6
