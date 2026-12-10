"""Cash is a function of the sector ledger, not of one run's arithmetic.

The exit path used to credit cash once, after its loop. A crash between the last
exit insert and that write lost the proceeds for good: the exit row's deterministic
id keeps the entry out of every later ``plan_exits``, so no rerun ever added them
back. These tests pin the derivation and the repair.
"""

from unittest.mock import MagicMock, patch

import pytest

from execution.sector_exit import reconcile_cash
from execution.sector_ledger import LEDGER_ROW_CEILING, exit_leg_id, ledger_cash
from execution.sector_trading import execute_mechanical_sector_exit, execute_system_sector_exit
from execution.system_portfolios import DEFAULT_SLIPPAGE_BPS, INITIAL_PORTFOLIO_CASH, SYS_SECTOR_UNCORR_20D_OWNER_ID


def _static_client(rows, count=None):
    """One chain for every table, plus the position-delete payloads it records.

    ``count`` models a server-side cap: the response carries fewer rows than the table
    holds, which is the state the pager has to notice.
    """
    client = MagicMock()
    chain = MagicMock()
    for method in ("select", "insert", "update", "upsert", "match", "order", "range", "eq", "in_", "gte", "lt"):
        getattr(chain, method).return_value = chain
    chain.execute.return_value = MagicMock(data=rows, count=len(rows) if count is None else count)
    deletes: list[dict] = []

    def _delete():
        doomed = MagicMock()
        doomed.match.side_effect = lambda payload: (deletes.append(payload), doomed)[1]
        doomed.eq.return_value = doomed
        doomed.execute.return_value = MagicMock(data=[])
        return doomed

    chain.delete.side_effect = _delete
    client.table.return_value = chain
    return client, chain, deletes


def _cash_writes(chain):
    return [call[0][0] for call in chain.update.call_args_list if "cash_balance" in (call[0][0] if call[0] else {})]


def test_ledger_cash_nets_buys_sells_and_covers():
    rows = [
        {"signal": "BUY", "quantity": 10, "price": 100.0, "total_cost": 1000.0},
        {"signal": "SELL", "quantity": 10, "price": 109.55, "total_cost": 1095.5},
        {"signal": "SHORT", "quantity": 20, "price": 50.0, "total_cost": 1000.0},
        {"signal": "COVER", "quantity": 20, "price": 45.0, "total_cost": 900.0, "realized_pnl": 100.0},
    ]

    assert ledger_cash(rows, INITIAL_PORTFOLIO_CASH) == pytest.approx(10195.5)
    # A row written before `total_cost` existed still counts at quantity × price.
    assert ledger_cash([{"signal": "BUY", "quantity": 4, "price": 25.0}], 100.0) == pytest.approx(0.0)


@pytest.mark.asyncio
async def test_an_exit_that_landed_without_its_cash_credit_is_repaired_on_rerun():
    """The reported loss: exit row written, daemon died before the single cash credit.

    ``plan_exits`` skips the entry because its deterministic exit id exists, so the
    rerun sees "no open positions" — and used to return without touching cash.
    """
    rows = [
        {
            "id": "e1",
            "ticker": "XLK",
            "signal": "BUY",
            "quantity": 10,
            "price": 100.0,
            "total_cost": 1000.0,
            "executed_at": "2026-12-07T14:31:00Z",
            "realized_pnl": 95.5,
        },
        {
            "id": exit_leg_id("p1", "e1"),
            "ticker": "XLK",
            "signal": "SELL",
            "quantity": 10,
            "price": 109.55,
            "total_cost": 1095.5,
            "executed_at": "2026-12-11T20:27:00Z",
            "realized_pnl": 95.5,
        },
    ]
    client, chain, deletes = _static_client(rows)
    # Entry cost already deducted, exit proceeds never credited.
    portfolio = MagicMock(id="p1", cash_balance=9000.0)

    with (
        patch("execution.sector_trading.get_db_client", return_value=client),
        patch("execution.sector_trading.get_or_create_system_portfolio", return_value=portfolio),
    ):
        res = await execute_system_sector_exit(week_end_date="2026-12-11", price_map={"XLK": 110.0})

    assert res["status"] == "skipped"
    writes = _cash_writes(chain)
    assert writes, "the ledger-implied cash must be written even when nothing is left to close"
    assert writes[0]["cash_balance"] == pytest.approx(10000.0 - 1000.0 + 1095.5)


@pytest.mark.asyncio
async def test_a_mid_cycle_crash_keeps_the_other_legs_proceeds_on_the_next_run():
    """One leg closed before the crash; the rerun must credit both, not just its own."""
    rows = [
        {
            "id": "e1",
            "ticker": "XLK",
            "signal": "BUY",
            "quantity": 10,
            "price": 100.0,
            "total_cost": 1000.0,
            "executed_at": "2026-12-07T14:31:00Z",
            "realized_pnl": 95.5,
        },
        {
            "id": exit_leg_id("p1", "e1"),
            "ticker": "XLK",
            "signal": "SELL",
            "quantity": 10,
            "price": 109.55,
            "total_cost": 1095.5,
            "executed_at": "2026-12-11T20:27:00Z",
            "realized_pnl": 95.5,
        },
        {
            "id": "e2",
            "ticker": "XLV",
            "signal": "BUY",
            "quantity": 20,
            "price": 50.0,
            "total_cost": 1000.0,
            "executed_at": "2026-12-07T14:31:00Z",
            "realized_pnl": None,
        },
    ]
    client, chain, deletes = _static_client(rows)
    portfolio = MagicMock(id="p1", cash_balance=8000.0)  # both entries paid, no exit credited

    with (
        patch("execution.sector_trading.get_db_client", return_value=client),
        patch("execution.sector_trading.get_or_create_system_portfolio", return_value=portfolio),
    ):
        res = await execute_system_sector_exit(week_end_date="2026-12-11", price_map={"XLV": 55.0})

    assert res["status"] == "success"
    exit_price = 55.0 * (1.0 - DEFAULT_SLIPPAGE_BPS / 10000.0)
    assert res["new_equity"] == pytest.approx(10000.0 - 1000.0 - 1000.0 + 1095.5 + 20 * exit_price)


@pytest.mark.asyncio
async def test_a_mechanical_exit_repairs_a_landed_but_uncredited_close():
    rows = [
        {
            "id": "m1",
            "ticker": "XLE",
            "signal": "BUY",
            "quantity": 40,
            "price": 80.0,
            "total_cost": 3200.0,
            "executed_at": "2026-12-07T14:31:00Z",
            "realized_pnl": 400.0,
        },
        {
            "id": exit_leg_id("pm", "m1"),
            "ticker": "XLE",
            "signal": "SELL",
            "quantity": 40,
            "price": 90.0,
            "total_cost": 3600.0,
            "executed_at": "2026-12-11T20:27:00Z",
            "realized_pnl": 400.0,
        },
    ]
    client, chain, deletes = _static_client(rows)
    portfolio = MagicMock(id="pm", cash_balance=6800.0)

    with (
        patch("execution.sector_trading.get_db_client", return_value=client),
        patch("execution.sector_trading.get_or_create_system_portfolio", return_value=portfolio),
    ):
        res = await execute_mechanical_sector_exit(
            owner_id=SYS_SECTOR_UNCORR_20D_OWNER_ID,
            week_end_date="2026-12-11",
            price_map={"XLE": 90.0},
        )

    assert res["status"] == "skipped"
    writes = _cash_writes(chain)
    assert writes and writes[0]["cash_balance"] == pytest.approx(10000.0 - 3200.0 + 3600.0)


def _closed_leg_rows(realized_pnl=95.5):
    return [
        {
            "id": "e1",
            "ticker": "XLK",
            "signal": "BUY",
            "quantity": 10,
            "price": 100.0,
            "total_cost": 1000.0,
            "executed_at": "2026-12-07T14:31:00Z",
            "realized_pnl": realized_pnl,
        },
        {
            "id": exit_leg_id("p1", "e1"),
            "ticker": "XLK",
            "signal": "SELL",
            "quantity": 10,
            "price": 109.55,
            "total_cost": 1095.5,
            "executed_at": "2026-12-11T20:27:00Z",
            "realized_pnl": 95.5,
        },
    ]


@pytest.mark.asyncio
async def test_repairing_cash_also_clears_the_position_the_crash_left_behind():
    """The interrupted exit lands its row and dies before clearing the position.

    Deriving cash alone would then count the lot twice — proceeds in cash and the
    same shares in the mark — because ``plan_exits`` never plans that entry again.
    """
    client, chain, deletes = _static_client(_closed_leg_rows(realized_pnl=None))
    portfolio = MagicMock(id="p1", cash_balance=9000.0)

    with (
        patch("execution.sector_trading.get_db_client", return_value=client),
        patch("execution.sector_trading.get_or_create_system_portfolio", return_value=portfolio),
    ):
        res = await execute_system_sector_exit(week_end_date="2026-12-11", price_map={"XLK": 110.0})

    assert res["status"] == "skipped"
    assert {"portfolio_id": "p1", "ticker": "XLK"} in deletes
    assert _cash_writes(chain)[0]["cash_balance"] == pytest.approx(10095.5)


@pytest.mark.asyncio
async def test_a_still_open_leg_keeps_its_position_row():
    """A leg with no exit row is the book, not a leftover: its row must survive.

    XLK's exit landed without clearing its position; XLV is still open and unpriced,
    so this run closes nothing and only XLK's stale row may be cleared.
    """
    rows = _closed_leg_rows()
    rows.append(
        {
            "id": "e2",
            "ticker": "XLV",
            "signal": "BUY",
            "quantity": 5,
            "price": 101.0,
            "total_cost": 505.0,
            "executed_at": "2026-12-14T14:31:00Z",
            "realized_pnl": None,
        }
    )
    client, chain, deletes = _static_client(rows)
    portfolio = MagicMock(id="p1", cash_balance=5000.0)

    with (
        patch("execution.sector_trading.get_db_client", return_value=client),
        patch("execution.sector_trading.get_or_create_system_portfolio", return_value=portfolio),
    ):
        await execute_system_sector_exit(week_end_date="2026-12-18", price_map={})

    assert {"portfolio_id": "p1", "ticker": "XLK"} in deletes
    assert {"portfolio_id": "p1", "ticker": "XLV"} not in deletes


def test_a_failed_repair_write_does_not_raise():
    """Cash reconciliation is a repair: a PostgREST failure must not abort the exit."""
    client = MagicMock()
    chain = client.table.return_value
    chain.update.return_value = chain
    chain.eq.return_value = chain
    chain.execute.side_effect = RuntimeError("postgrest unavailable")
    portfolio = MagicMock(id="p1", cash_balance=9000.0)

    assert reconcile_cash(client, portfolio, 10095.5) is False
    assert portfolio.cash_balance == 9000.0


@pytest.mark.asyncio
async def test_a_capped_trade_read_does_not_overwrite_cash():
    """At the ceiling the ledger may be truncated, so increment the stored balance."""
    rows = [
        {
            "id": f"e{i}",
            "ticker": f"T{i}",
            "signal": "BUY",
            "quantity": 1,
            "price": 10.0,
            "total_cost": 10.0,
            "executed_at": "2026-12-07T14:31:00Z",
            "realized_pnl": None,
        }
        for i in range(LEDGER_ROW_CEILING)
    ]
    # The server holds more rows than it returned: this is the capped read the pager must notice.
    client, chain, _ = _static_client(rows, count=LEDGER_ROW_CEILING + 66)
    portfolio = MagicMock(id="p1", cash_balance=8000.0)

    with (
        patch("execution.sector_trading.get_db_client", return_value=client),
        patch("execution.sector_trading.get_or_create_system_portfolio", return_value=portfolio),
    ):
        res = await execute_system_sector_exit(week_end_date="2026-12-11", price_map={})

    # Nothing priced, nothing planned: the stored balance stands, it is not re-derived
    # from a read that may have dropped the oldest legs.
    assert res["new_equity"] == pytest.approx(8000.0)


@pytest.mark.asyncio
async def test_a_failing_position_delete_does_not_abort_the_exit():
    """The cleanup is a repair too: a 503 on the position delete must not stop the run."""
    rows = _closed_leg_rows()
    rows[0]["realized_pnl"] = None  # repair stamps it, then the delete fails
    client, chain, _ = _static_client(rows)
    chain.delete.side_effect = RuntimeError("postgrest 503")
    portfolio = MagicMock(id="p1", cash_balance=9000.0)

    with (
        patch("execution.sector_trading.get_db_client", return_value=client),
        patch("execution.sector_trading.get_or_create_system_portfolio", return_value=portfolio),
    ):
        res = await execute_system_sector_exit(week_end_date="2026-12-11", price_map={"XLK": 110.0})

    assert res["status"] == "skipped"
    assert _cash_writes(chain), "the cash repair must still run when the delete fails"


@pytest.mark.asyncio
async def test_an_open_leg_outside_only_entry_ids_keeps_its_row():
    """`only_entry_ids` narrows the work list, not the definition of an open leg."""
    rows = _closed_leg_rows()  # e1 XLK closed
    rows.append(
        {
            "id": "e2",
            "ticker": "XLK",
            "signal": "BUY",
            "quantity": 5,
            "price": 101.0,
            "total_cost": 505.0,
            "executed_at": "2026-12-14T14:31:00Z",
            "realized_pnl": None,
        }
    )
    rows.append(
        {
            "id": "e3",
            "ticker": "XLV",
            "signal": "BUY",
            "quantity": 5,
            "price": 50.0,
            "total_cost": 250.0,
            "executed_at": "2026-12-14T14:31:00Z",
            "realized_pnl": None,
        }
    )
    client, chain, deletes = _static_client(rows)
    portfolio = MagicMock(id="p1", cash_balance=5000.0)

    with (
        patch("execution.sector_trading.get_db_client", return_value=client),
        patch("execution.sector_trading.get_or_create_system_portfolio", return_value=portfolio),
    ):
        await execute_system_sector_exit(week_end_date="2026-12-18", price_map={"XLV": 55.0}, only_entry_ids={"e3"})

    assert {"portfolio_id": "p1", "ticker": "XLK"} not in deletes
