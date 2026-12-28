"""Hermetic regression tests for remaining live-trader, BTC receipt, and autoresearch fixes."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from analysis.market_feeling import get_latest_market_feeling
from autoresearch.live_trader_autoresearch import (
    run_all_live_trader_autoresearch,
    run_live_trader_autoresearch_for_track,
)
from autoresearch.live_trader_metrics import LIVE_TRADER_TRACKS
from autoresearch.test_live_trader_autoresearch import _in_memory_sb
from execution.alpaca_broker import AlpacaBroker
from execution.crypto_receipt import (
    DEFAULT_CRYPTO_ATTEST_QTY,
    MIN_CRYPTO_ATTEST_NOTIONAL_USD,
    compute_crypto_target_attest_qty,
    resolve_attest_qty,
    resolve_crypto_sell_attest_qty,
)


@pytest.mark.asyncio
async def test_get_latest_market_feeling_defaults_to_spy_live_trader():
    sb = MagicMock()
    chain = sb.table.return_value.select.return_value
    chain.eq.return_value = chain
    chain.order.return_value.limit.return_value.execute.return_value = SimpleNamespace(data=[{"id": "mf-spy"}])

    with patch("analysis.market_feeling.get_db_client", return_value=sb):
        row = await get_latest_market_feeling()

    assert row == {"id": "mf-spy"}
    assert [c.args for c in chain.eq.call_args_list] == [
        ("ticker", "SPY"),
        ("owner_id", "live-spy-trader"),
    ]


def test_resolve_crypto_sell_attest_qty_caps_to_fee_adjusted_available_balance():
    client = MagicMock()
    client.get_open_position.return_value = SimpleNamespace(qty="0.0002", qty_available="0.0001995")
    assert resolve_crypto_sell_attest_qty(client, "BTC/USD") == pytest.approx(0.0001995, rel=1e-9)

    # Larger balance stays capped at DEFAULT_CRYPTO_ATTEST_QTY
    client.get_open_position.return_value = SimpleNamespace(qty="0.05", qty_available="0.05")
    assert resolve_crypto_sell_attest_qty(client, "BTC/USD") == pytest.approx(DEFAULT_CRYPTO_ATTEST_QTY, rel=1e-9)

    client.get_open_position.side_effect = [SimpleNamespace(qty="0.0001995")]
    assert resolve_crypto_sell_attest_qty(client, "BTC/USD") == pytest.approx(0.0001995, rel=1e-9)
    assert client.get_open_position.call_args[0][0] == "BTCUSD"


@pytest.mark.asyncio
async def test_resolve_attest_qty_clears_min_notional_at_sub_50k_btc_price():
    # Default fallback alone clears Alpaca's $10 minimum even below $50k BTC (down to ~$28.6k)
    assert DEFAULT_CRYPTO_ATTEST_QTY * 48571.64 >= MIN_CRYPTO_ATTEST_NOTIONAL_USD

    # Dynamic sizing from reference_price clears MIN_CRYPTO_ATTEST_NOTIONAL_USD ($12) for any price
    buy_qty_btc = await resolve_attest_qty(
        client=None,
        ticker="BTC/USD",
        is_crypto=True,
        is_sell=False,
        reference_price=48571.64,
    )
    assert buy_qty_btc * 48571.64 >= MIN_CRYPTO_ATTEST_NOTIONAL_USD
    assert buy_qty_btc * 48571.64 < MIN_CRYPTO_ATTEST_NOTIONAL_USD + 0.01

    buy_qty_eth = await resolve_attest_qty(
        client=None,
        ticker="ETH/USD",
        is_crypto=True,
        is_sell=False,
        reference_price=3000.0,
    )
    assert buy_qty_eth == pytest.approx(0.004, rel=1e-9)

    # Dynamic SELL cap still respects available fee-adjusted balance
    client = MagicMock()
    client.get_open_position.return_value = SimpleNamespace(qty="0.05", qty_available="0.05")
    sell_qty_btc = await resolve_attest_qty(
        client=client,
        ticker="BTC/USD",
        is_crypto=True,
        is_sell=True,
        reference_price=48571.64,
    )
    assert sell_qty_btc == pytest.approx(buy_qty_btc, rel=1e-9)

    # Non-positive or non-finite reference_price falls back cleanly to DEFAULT_CRYPTO_ATTEST_QTY
    for bad_price in (0.0, -100.0, float("nan"), float("inf"), None):
        fallback_qty = await resolve_attest_qty(
            client=None,
            ticker="BTC/USD",
            is_crypto=True,
            is_sell=False,
            reference_price=bad_price,
        )
        assert fallback_qty == pytest.approx(DEFAULT_CRYPTO_ATTEST_QTY, rel=1e-9)

    # Equities remain strictly 1 share regardless of reference_price
    assert (
        await resolve_attest_qty(client=None, ticker="SPY", is_crypto=False, is_sell=False, reference_price=500.0) == 1
    )


def test_try_get_alpaca_position_normalizes_crypto_symbol():
    primary = MagicMock()
    secondary = MagicMock()
    secondary.get_open_position.return_value = SimpleNamespace(qty="0")

    def _get_pos(sym):
        if "/" in sym:
            raise RuntimeError("unencoded slash must not be sent")
        return SimpleNamespace(qty="0.0001995")

    primary.get_open_position.side_effect = _get_pos
    broker = AlpacaBroker(client=primary, sb_client=MagicMock(), secondary=secondary)
    assert broker.try_get_alpaca_position("BTC/USD") == pytest.approx(0.0001995, rel=1e-9)


@pytest.mark.asyncio
async def test_alpaca_broker_crypto_sell_uses_available_balance_after_fee():
    primary = MagicMock()
    primary.get_open_position.return_value = SimpleNamespace(qty="0.0002", qty_available="0.0001995")
    primary.submit_order.return_value = SimpleNamespace(id="ord-btc-sell")
    broker = AlpacaBroker(client=primary, sb_client=MagicMock(), secondary=MagicMock())
    with (
        patch("execution.attestation.session_is_open", return_value=False),
        patch.object(AlpacaBroker, "_update_trade", new=AsyncMock(return_value=True)),
    ):
        res = await broker.submit_market_order(
            trade_id=uuid4(),
            ticker="BTC/USD",
            quantity=0.04,
            signal="SELL",
            agent_id="live-btc-trader",
        )

    assert res["status"] == "SUBMITTED"
    req = primary.submit_order.call_args[0][0]
    assert req.qty == pytest.approx(0.0001995, rel=1e-9)


@pytest.mark.asyncio
async def test_alpaca_broker_crypto_buy_uses_dynamic_reference_price():
    primary = MagicMock()
    primary.submit_order.return_value = SimpleNamespace(id="ord-btc-buy-dyn")
    broker = AlpacaBroker(client=primary, sb_client=MagicMock(), secondary=MagicMock())
    price = 48571.64
    with (
        patch("execution.attestation.session_is_open", return_value=False),
        patch.object(AlpacaBroker, "_update_trade", new=AsyncMock(return_value=True)),
    ):
        res = await broker.submit_market_order(
            trade_id=uuid4(),
            ticker="BTC/USD",
            quantity=0.05,
            signal="BUY",
            agent_id="live-btc-jev",
            reference_price=price,
        )

    assert res["status"] == "SUBMITTED"
    req = primary.submit_order.call_args[0][0]
    expected_qty = compute_crypto_target_attest_qty(reference_price=price)
    assert req.qty == pytest.approx(expected_qty, rel=1e-9)
    assert req.qty * price >= MIN_CRYPTO_ATTEST_NOTIONAL_USD


@pytest.mark.asyncio
async def test_mirror_to_alpaca_forwards_reference_price_only_for_crypto():
    from trading.intraday_portfolio_legs import mirror_to_alpaca

    broker = MagicMock()
    broker.submit_market_order = AsyncMock(return_value={"status": "SUBMITTED", "order_id": "oid-1"})
    await mirror_to_alpaca(MagicMock(), broker, "t-1", "BTC/USD", 0.05, "BUY", "live-btc-jev", reference_price=48571.64)
    assert broker.submit_market_order.call_args.kwargs["reference_price"] == 48571.64

    broker.submit_market_order.reset_mock()
    await mirror_to_alpaca(MagicMock(), broker, "t-2", "SPY", 2, "BUY", "live-spy-trader", reference_price=600.0)
    assert "reference_price" not in broker.submit_market_order.call_args.kwargs


@pytest.mark.asyncio
async def test_apply_weekly_rollback_activates_first_and_stamps_is_restored_baseline():
    cfg = LIVE_TRADER_TRACKS["live-spy-trader"]
    tables = {
        "portfolios": [{"id": "p-spy", "owner_id": "live-spy-trader"}],
        "portfolio_performance": [
            {"portfolio_id": "p-spy", "date": "2026-12-19", "total_equity": 10000.0},
            {"portfolio_id": "p-spy", "date": "2026-12-22", "total_equity": 9750.0},
        ],
        "trades": [],
        "market_feeling": [
            {"owner_id": "live-spy-trader", "ticker": "SPY", "created_at": f"2026-12-2{d}T15:00:00+00:00"}
            for d in (1, 2, 3, 4)
        ],
        "price_history": [],
        "prompt_experiments": [
            {
                "variant_tag": "spy-champ",
                "prompt_name": cfg.prompt_name,
                "track_id": cfg.owner_id,
                "prompt_content": "champ",
                "status": "baseline",
                "experiment_type": "incremental",
                "parent_tag": "seed-0",
                "week_start": "2026-11-01",
                "is_backtest": False,
                "metrics": {"score": 1.5},
                "created_at": "2026-11-01T00:00:00+00:00",
            },
            {
                "variant_tag": "spy-mut",
                "prompt_name": cfg.prompt_name,
                "track_id": cfg.owner_id,
                "prompt_content": "bad",
                "status": "active",
                "experiment_type": "incremental",
                "parent_tag": "spy-champ",
                "week_start": "2026-12-10",
                "is_backtest": False,
                "metrics": {},
                "created_at": "2026-12-10T00:00:00+00:00",
            },
        ],
    }
    res = await run_live_trader_autoresearch_for_track(
        cfg,
        mode="health_check",
        today=date(2026, 12, 25),
        sb_client=_in_memory_sb(tables),
        record_memory_fn=MagicMock(),
    )
    assert res["action"] == "rolled_back"
    champ = next(r for r in tables["prompt_experiments"] if r["variant_tag"] == "spy-champ")
    assert champ["status"] == "active"
    assert champ["research_output"]["is_restored_baseline"] is True

    # Past day 7 it must remain protected as baseline_active
    res_later = await run_live_trader_autoresearch_for_track(
        cfg, mode="health_check", today=date(2027, 1, 5), sb_client=_in_memory_sb(tables), record_memory_fn=MagicMock()
    )
    assert res_later["action"] == "kept"
    assert res_later["reason"] == "baseline_active"


@pytest.mark.asyncio
async def test_run_all_rejects_invalid_mode():
    with pytest.raises(ValueError, match="Invalid mode 'bogus'"):
        await run_all_live_trader_autoresearch(mode="bogus", sb_client=MagicMock())


@pytest.mark.asyncio
async def test_crypto_sell_prior_receipt_skips_venue_balance_lookup():
    primary = MagicMock()
    broker = AlpacaBroker(client=primary, sb_client=MagicMock(), secondary=MagicMock())
    early = {"status": "SUBMITTED", "order_id": "already-sent"}
    with (
        patch.object(
            AlpacaBroker, "_check_prior_receipt", new=AsyncMock(return_value=({"status": "SUBMITTED"}, early))
        ),
        patch("execution.alpaca_broker.resolve_attest_qty", new=AsyncMock()) as mock_resolve,
    ):
        res = await broker.submit_market_order(
            trade_id=uuid4(),
            ticker="BTC/USD",
            quantity=0.04,
            signal="SELL",
            agent_id="live-btc-trader",
        )
    assert res == early
    mock_resolve.assert_not_awaited()
    primary.get_open_position.assert_not_called()


def test_benchmark_scalar_fallback_skips_null_boundary_rows():
    from datetime import date

    from autoresearch.live_trader_autoresearch import _fetch_benchmark_return_pct

    cfg = LIVE_TRADER_TRACKS["live-btc-trader"]
    tables = {
        "price_history": [],
        "market_feeling": [
            {
                "owner_id": "live-btc-trader",
                "ticker": "BTC/USD",
                "created_at": "2026-12-01T00:00:00+00:00",
                "trades_summary": {},
            },
            {
                "owner_id": "live-btc-trader",
                "ticker": "BTC/USD",
                "created_at": "2026-12-02T00:00:00+00:00",
                "trades_summary": {"technicals": {"last_close": 50000.0}},
            },
            {
                "owner_id": "live-btc-trader",
                "ticker": "BTC/USD",
                "created_at": "2026-12-10T00:00:00+00:00",
                "trades_summary": {"technicals": {"last_close": 52500.0}},
            },
            {
                "owner_id": "live-btc-trader",
                "ticker": "BTC/USD",
                "created_at": "2026-12-11T00:00:00+00:00",
                "trades_summary": {},
            },
        ],
    }
    pct = _fetch_benchmark_return_pct(_in_memory_sb(tables), cfg, date(2026, 12, 1), "2026-12-12")
    assert pct == pytest.approx(5.0)


@pytest.mark.asyncio
async def test_apply_weekly_rollback_retries_transient_demote_error():
    cfg = LIVE_TRADER_TRACKS["live-spy-trader"]
    tables = {
        "portfolios": [{"id": "p-spy", "owner_id": "live-spy-trader"}],
        "portfolio_performance": [
            {"portfolio_id": "p-spy", "date": "2026-12-19", "total_equity": 10000.0},
            {"portfolio_id": "p-spy", "date": "2026-12-22", "total_equity": 9750.0},
        ],
        "trades": [],
        "market_feeling": [
            {"owner_id": "live-spy-trader", "ticker": "SPY", "created_at": f"2026-12-2{d}T15:00:00+00:00"}
            for d in (1, 2, 3, 4)
        ],
        "price_history": [],
        "prompt_experiments": [
            {
                "variant_tag": "spy-champ",
                "prompt_name": cfg.prompt_name,
                "track_id": cfg.owner_id,
                "prompt_content": "champ",
                "status": "baseline",
                "experiment_type": "baseline",
                "parent_tag": None,
                "week_start": "2026-11-01",
                "is_backtest": False,
                "metrics": {"score": 1.5},
                "created_at": "2026-11-01T00:00:00+00:00",
            },
            {
                "variant_tag": "spy-mut",
                "prompt_name": cfg.prompt_name,
                "track_id": cfg.owner_id,
                "prompt_content": "bad",
                "status": "active",
                "experiment_type": "incremental",
                "parent_tag": "spy-champ",
                "week_start": "2026-12-10",
                "is_backtest": False,
                "metrics": {},
                "created_at": "2026-12-10T00:00:00+00:00",
            },
        ],
    }
    sb = _in_memory_sb(tables)
    orig_table = sb.table.side_effect
    demote_attempts = {"count": 0}

    def _flaky_demote(name: str):
        q = orig_table(name)
        if name == "prompt_experiments":
            orig_exec = q.execute

            def _exec():
                if q._update is not None and q._update.get("status") == "discarded":
                    demote_attempts["count"] += 1
                    if demote_attempts["count"] == 1:
                        raise RuntimeError("transient postgrest timeout")
                return orig_exec()

            q.execute = _exec
        return q

    sb.table.side_effect = _flaky_demote
    res = await run_live_trader_autoresearch_for_track(
        cfg, mode="health_check", today=date(2026, 12, 25), sb_client=sb, record_memory_fn=MagicMock()
    )
    assert res["action"] == "rolled_back"
    assert demote_attempts["count"] == 2
    by_tag = {r["variant_tag"]: r for r in tables["prompt_experiments"]}
    assert by_tag["spy-champ"]["status"] == "active"
    assert by_tag["spy-mut"]["status"] == "discarded"

    # Persistent failure on both attempts clears prompt cache and re-raises
    tables["prompt_experiments"][0]["status"] = "baseline"
    tables["prompt_experiments"][1]["status"] = "active"
    sb_always_fail = _in_memory_sb(tables)
    orig_fail_table = sb_always_fail.table.side_effect

    def _always_fail_demote(name: str):
        q = orig_fail_table(name)
        if name == "prompt_experiments":
            orig_exec = q.execute

            def _exec():
                if q._update is not None and q._update.get("status") == "discarded":
                    raise RuntimeError("persistent postgrest error")
                return orig_exec()

            q.execute = _exec
        return q

    sb_always_fail.table.side_effect = _always_fail_demote
    with (
        patch("autoresearch.live_trader_autoresearch.clear_live_prompt_cache") as mock_clear,
        pytest.raises(RuntimeError, match="persistent postgrest error"),
    ):
        await run_live_trader_autoresearch_for_track(
            cfg, mode="health_check", today=date(2026, 12, 25), sb_client=sb_always_fail, record_memory_fn=MagicMock()
        )
    mock_clear.assert_called_once()
