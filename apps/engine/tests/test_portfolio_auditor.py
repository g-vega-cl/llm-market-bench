"""Hermetic tests for the read-only portfolio health auditor.

Verifies:
1. Detection of missing daily SPY trades when daily predictions exist.
2. Detection of unliquidated weekly sector positions.
3. Clean status when all portfolios traded as expected.
4. A missed leg is reported and NEVER reconstructed: zero inserts, updates, deletes.
"""

from unittest.mock import MagicMock

import pytest


@pytest.fixture
def mock_db():
    """Mock Supabase client with chainable query builder methods."""
    client = MagicMock()
    table_mock = MagicMock()
    client.table.return_value = table_mock

    table_mock.select.return_value = table_mock
    table_mock.insert.return_value = table_mock
    table_mock.upsert.return_value = table_mock
    table_mock.update.return_value = table_mock
    table_mock.delete.return_value = table_mock
    table_mock.eq.return_value = table_mock
    table_mock.gte.return_value = table_mock
    table_mock.lte.return_value = table_mock
    table_mock.lt.return_value = table_mock
    table_mock.like.return_value = table_mock
    table_mock.order.return_value = table_mock
    table_mock.limit.return_value = table_mock
    table_mock.execute.return_value = MagicMock(data=[])

    return client


@pytest.mark.asyncio
async def test_audit_clean_portfolio(mock_db):
    """When all system portfolios have traded as expected, status is clean."""
    from audit.portfolio_auditor import audit_system_portfolios

    # Mock predictions for target date
    target_date = "2026-09-29"
    pred = {
        "id": "pred-1",
        "model_name": "MiniMax-M3.1-Flash",
        "predicted_direction": "UP",
        "expected_return_pct": 0.15,
        "target_date": target_date,
        "open_price": 766.83,
        "high_price": 766.98,
        "low_price": 762.37,
        "close_price": 764.08,
    }

    # Setup table return values based on table name
    def table_router(table_name):
        mock_t = MagicMock()
        mock_t.select.return_value = mock_t
        mock_t.eq.return_value = mock_t
        mock_t.is_.return_value = mock_t
        mock_t.gte.return_value = mock_t
        mock_t.lte.return_value = mock_t
        mock_t.like.return_value = mock_t

        if table_name == "daily_predictions":
            mock_t.execute.return_value = MagicMock(data=[pred])
        elif table_name == "portfolios":
            mock_t.execute.return_value = MagicMock(
                data=[
                    {
                        "id": "p-1",
                        "owner_id": "sys-daily-spy-close-minimax-flash",
                        "cash_balance": 10000.0,
                        "total_equity": 10000.0,
                    },
                    {
                        "id": "p-2",
                        "owner_id": "sys-daily-spy-minimax-flash",
                        "cash_balance": 10000.0,
                        "total_equity": 10000.0,
                    },
                ]
            )
        elif table_name == "trades":
            # Both portfolios have 2 trades on target_date
            mock_t.execute.return_value = MagicMock(
                data=[
                    {
                        "id": "t-1",
                        "signal": "BUY",
                        "quantity": 13,
                        "price": 766.98,
                        "executed_at": f"{target_date}T13:30:00Z",
                    },
                    {
                        "id": "t-2",
                        "signal": "SELL",
                        "quantity": 13,
                        "price": 763.92,
                        "executed_at": f"{target_date}T20:00:00Z",
                    },
                ]
            )
        elif table_name == "portfolio_positions":
            mock_t.execute.return_value = MagicMock(data=[])
        else:
            mock_t.execute.return_value = MagicMock(data=[])
        return mock_t

    mock_db.table.side_effect = table_router

    report = await audit_system_portfolios(
        target_date=target_date,
        lookback_days=1,
        db_client=mock_db,
    )

    assert report["status"] == "clean"
    assert len(report["anomalies"]) == 0
    assert len(report["healed"]) == 0


@pytest.mark.asyncio
async def test_audit_detects_missing_daily_spy_trade(mock_db):
    """When daily prediction exists but portfolio has 0 trades, anomaly is detected."""
    from audit.portfolio_auditor import audit_system_portfolios

    target_date = "2026-09-29"
    pred = {
        "id": "pred-1",
        "model_name": "MiniMax-M3.1-Flash",
        "predicted_direction": "UP",
        "expected_return_pct": 0.15,
        "target_date": target_date,
        "open_price": 766.83,
        "high_price": 766.98,
        "low_price": 762.37,
        "close_price": 764.08,
    }

    def table_router(table_name):
        mock_t = MagicMock()
        mock_t.select.return_value = mock_t
        mock_t.eq.return_value = mock_t
        mock_t.is_.return_value = mock_t
        mock_t.gte.return_value = mock_t
        mock_t.lte.return_value = mock_t
        mock_t.like.return_value = mock_t

        if table_name == "daily_predictions":
            mock_t.execute.return_value = MagicMock(data=[pred])
        elif table_name == "portfolios":
            mock_t.execute.return_value = MagicMock(
                data=[
                    {
                        "id": "p-1",
                        "owner_id": "sys-daily-spy-close-minimax-flash",
                        "cash_balance": 10000.0,
                        "total_equity": 10000.0,
                    },
                ]
            )
        elif table_name == "trades":
            # 0 trades found!
            mock_t.execute.return_value = MagicMock(data=[])
        elif table_name == "portfolio_positions":
            mock_t.execute.return_value = MagicMock(data=[])
        else:
            mock_t.execute.return_value = MagicMock(data=[])
        return mock_t

    mock_db.table.side_effect = table_router

    report = await audit_system_portfolios(
        target_date=target_date,
        lookback_days=1,
        db_client=mock_db,
    )

    assert report["status"] == "anomalies_detected"
    assert len(report["anomalies"]) >= 1
    anomaly = report["anomalies"][0]
    assert anomaly["type"] == "MISSING_DAILY_SPY_TRADE"
    assert anomaly["owner_id"] == "sys-daily-spy-close-minimax-flash"
    assert anomaly["date"] == target_date


@pytest.mark.asyncio
async def test_audit_detects_unliquidated_weekly_sector_position(mock_db):
    """Detects when a weekly sector portfolio holds open positions past Friday close."""
    from audit.portfolio_auditor import audit_system_portfolios

    def table_router(table_name):
        mock_t = MagicMock()
        mock_t.select.return_value = mock_t
        mock_t.eq.return_value = mock_t
        mock_t.is_.return_value = mock_t
        mock_t.gte.return_value = mock_t
        mock_t.lte.return_value = mock_t
        mock_t.like.return_value = mock_t

        if table_name == "daily_predictions":
            mock_t.execute.return_value = MagicMock(data=[])
        elif table_name == "portfolios":
            mock_t.execute.return_value = MagicMock(
                data=[
                    {
                        "id": "p-sec-1",
                        "owner_id": "sys-sector-ls-consensus",
                        "cash_balance": 5000.0,
                        "total_equity": 10000.0,
                    },
                ]
            )
        elif table_name == "trades":
            mock_t.execute.return_value = MagicMock(data=[])
        elif table_name == "portfolio_positions":
            # Unliquidated weekly position holding XLE
            mock_t.execute.return_value = MagicMock(
                data=[{"portfolio_id": "p-sec-1", "ticker": "XLE", "quantity": 50, "average_cost_basis": 90.0}]
            )
        else:
            mock_t.execute.return_value = MagicMock(data=[])
        return mock_t

    mock_db.table.side_effect = table_router

    # Auditing a Saturday or Monday before rebalance
    report = await audit_system_portfolios(
        target_date="2026-09-26",  # Saturday
        lookback_days=1,
        db_client=mock_db,
    )

    assert report["status"] == "anomalies_detected"
    assert any(a["type"] == "UNLIQUIDATED_WEEKLY_SECTOR_POSITION" for a in report["anomalies"])


@pytest.mark.asyncio
async def test_audit_detects_unliquidated_weekly_sector_short_position(mock_db):
    """A short-only weekly sector book must not read as flat: its legs are in trades."""
    from audit.portfolio_auditor import audit_system_portfolios

    def table_router(table_name):
        mock_t = MagicMock()
        mock_t.select.return_value = mock_t
        mock_t.eq.return_value = mock_t
        mock_t.is_.return_value = mock_t
        mock_t.gte.return_value = mock_t
        mock_t.lte.return_value = mock_t
        mock_t.like.return_value = mock_t

        if table_name == "portfolios":
            mock_t.execute.return_value = MagicMock(
                data=[
                    {
                        "id": "p-sec-1",
                        "owner_id": "sys-sector-ls-consensus",
                        "cash_balance": 5000.0,
                        "total_equity": 10000.0,
                    },
                ]
            )
        elif table_name == "trades":
            mock_t.execute.return_value = MagicMock(
                data=[{"ticker": "XLE", "quantity": 50, "price": 90.0, "executed_at": "2026-09-25T14:30:00Z"}]
            )
        elif table_name == "portfolio_positions":
            mock_t.execute.return_value = MagicMock(data=[])
        else:
            mock_t.execute.return_value = MagicMock(data=[])
        return mock_t

    mock_db.table.side_effect = table_router

    report = await audit_system_portfolios(
        target_date="2026-09-26",
        lookback_days=1,
        db_client=mock_db,
    )

    assert any(a["type"] == "UNLIQUIDATED_WEEKLY_SECTOR_POSITION" for a in report["anomalies"])


@pytest.mark.asyncio
async def test_audit_detects_invalid_entry_price_daily_spy(mock_db):
    """Detects when SPY daily entry price took previous day close instead of session open."""
    from audit.portfolio_auditor import audit_system_portfolios

    target_date = "2026-10-02"
    pred = {
        "id": "pred-10-02",
        "model_name": "deepseek-flash",
        "predicted_direction": "UP",
        "expected_return_pct": 0.20,
        "target_date": target_date,
        "open_price": 770.58,
        "high_price": 772.65,
        "low_price": 767.15,
        "close_price": 769.50,
    }

    def table_router(table_name):
        mock_t = MagicMock()
        mock_t.select.return_value = mock_t
        mock_t.eq.return_value = mock_t
        mock_t.is_.return_value = mock_t
        mock_t.gte.return_value = mock_t
        mock_t.lte.return_value = mock_t
        mock_t.like.return_value = mock_t

        if table_name == "daily_predictions":
            mock_t.execute.return_value = MagicMock(data=[pred])
        elif table_name == "portfolios":
            mock_t.execute.return_value = MagicMock(
                data=[
                    {
                        "id": "p-1",
                        "owner_id": "sys-daily-spy-close-deepseek-flash",
                        "cash_balance": 10000.0,
                        "total_equity": 10000.0,
                    },
                ]
            )
        elif table_name == "trades":
            # Entry trade price was 763.99 (previous close) instead of 770.58!
            mock_t.execute.return_value = MagicMock(
                data=[
                    {
                        "id": "t-entry",
                        "signal": "BUY",
                        "price": 763.99,
                        "quantity": 13,
                        "executed_at": f"{target_date}T13:30:00Z",
                    },
                    {
                        "id": "t-exit",
                        "signal": "SELL",
                        "price": 769.50,
                        "quantity": 13,
                        "executed_at": f"{target_date}T20:00:00Z",
                    },
                ]
            )
        elif table_name == "portfolio_positions":
            mock_t.execute.return_value = MagicMock(data=[])
        else:
            mock_t.execute.return_value = MagicMock(data=[])
        return mock_t

    mock_db.table.side_effect = table_router

    report = await audit_system_portfolios(
        target_date=target_date,
        lookback_days=1,
        db_client=mock_db,
    )

    assert report["status"] == "anomalies_detected"
    assert len(report["anomalies"]) == 1
    anomaly = report["anomalies"][0]
    assert anomaly["type"] == "INVALID_ENTRY_PRICE_DAILY_SPY"
    assert anomaly["owner_id"] == "sys-daily-spy-close-deepseek-flash"
    assert "763.99" in anomaly["details"]
    assert "770.58" in anomaly["details"]


class _DesyncedEquityPerfMock:
    def __init__(self, updates_list):
        self.is_lt = False
        self._updates = updates_list

    def select(self, *a, **kw):
        return self

    def eq(self, col, val):
        return self

    def lt(self, col, val):
        self.is_lt = True
        return self

    def order(self, *a, **kw):
        return self

    def limit(self, *a, **kw):
        return self

    def update(self, payload):
        self._updates.append(payload)
        return self

    def execute(self):
        if self.is_lt:
            return MagicMock(data=[{"total_equity": 10025.51}])
        return MagicMock(data=[{"total_equity": 10025.21}])


def _create_desynced_equity_table_router(pred, trades, performance_updates):
    def table_router(table_name):
        mock_t = MagicMock()
        mock_t.select.return_value = mock_t
        mock_t.update.side_effect = lambda payload: performance_updates.append(payload) or mock_t
        mock_t.eq.return_value = mock_t
        mock_t.gte.return_value = mock_t
        mock_t.lte.return_value = mock_t
        mock_t.lt.return_value = mock_t
        mock_t.like.return_value = mock_t
        mock_t.order.return_value = mock_t
        mock_t.limit.return_value = mock_t

        table_data_map = {
            "daily_predictions": [pred],
            "portfolios": [
                {
                    "id": "p-jev",
                    "owner_id": "sys-daily-spy-close-~typesafe/jev-latest",
                    "cash_balance": 10050.72,
                    "total_equity": 10050.72,
                }
            ],
            "trades": trades,
            "portfolio_positions": [],
        }

        if table_name == "portfolio_performance":
            return _DesyncedEquityPerfMock(performance_updates)
        mock_t.execute.return_value = MagicMock(data=table_data_map.get(table_name, []))
        return mock_t

    return table_router


class TestPicksPortfolioAudit:
    """Daily stock pick legs must never survive their session close."""

    @staticmethod
    def _client(rows):
        client = MagicMock()

        def _table(name):
            table = MagicMock()
            table.select.return_value = table
            table.eq.return_value = table
            table.is_.return_value = table
            table.execute.return_value = MagicMock(data=rows if name == "trades" else [])
            return table

        client.table.side_effect = _table
        return client

    @pytest.mark.asyncio
    async def test_flags_unliquidated_picks_legs(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo

        from audit.portfolio_auditor import _audit_picks_portfolios

        now_ny = datetime(2026, 11, 19, 18, 0, tzinfo=ZoneInfo("America/New_York"))
        rows = [
            {"id": "t1", "ticker": "NVDA", "signal": "BUY", "executed_at": "2026-11-19T14:30:00Z"},
            {"id": "t2", "ticker": "GLD", "signal": "SHORT", "executed_at": "2026-11-19T14:30:00Z"},
        ]
        portfolios = {"sys-picks-consensus": {"id": "pf-1", "owner_id": "sys-picks-consensus"}}

        anomalies, healed, flagged = await _audit_picks_portfolios(self._client(rows), portfolios, now_ny)

        assert len(anomalies) == 1
        assert anomalies[0]["type"] == "unliquidated_picks_legs"
        assert anomalies[0]["owner_id"] == "sys-picks-consensus"
        assert anomalies[0]["date"] == "2026-11-19"
        assert healed == []
        assert flagged == anomalies


@pytest.mark.asyncio
async def test_audit_skips_archived_and_non_spy_daily_portfolios(mock_db):
    """Verify audit_system_portfolios never mutates archived or non-SPY sys-daily-spy* portfolios."""
    from audit.portfolio_auditor import audit_system_portfolios

    target_date = "2026-11-19"
    preds = [
        {
            "id": "p-arch",
            "model_name": "jev-four-regime-champion",
            "ticker": "SPY",
            "predicted_direction": "UP",
            "expected_return_pct": 0.0,
            "target_date": target_date,
            "open_price": 500.0,
            "high_price": 502.0,
            "low_price": 499.0,
            "close_price": 501.0,
        },
        {
            "id": "p-luna-spy",
            "model_name": "gpt-6-luna",
            "ticker": "SPY",
            "predicted_direction": "UP",
            "expected_return_pct": 0.4,
            "target_date": target_date,
            "open_price": 500.0,
            "high_price": 502.0,
            "low_price": 499.0,
            "close_price": 501.0,
        },
    ]

    def table_router(table_name):
        mock_t = MagicMock()
        mock_t.select.return_value = mock_t
        mock_t.eq.return_value = mock_t
        mock_t.is_.return_value = mock_t
        mock_t.like.return_value = mock_t
        mock_t.gte.return_value = mock_t
        mock_t.lte.return_value = mock_t
        if table_name == "daily_predictions":
            mock_t.execute.return_value = MagicMock(data=preds)
        elif table_name == "portfolios":
            mock_t.execute.return_value = MagicMock(
                data=[
                    {
                        "id": "arch-1",
                        "owner_id": "sys-daily-spy-close-jev-four-regime-champion",
                        "cash_balance": 9505.61,
                        "total_equity": 9505.61,
                    },
                    {
                        "id": "luna-1",
                        "owner_id": "sys-daily-spy-gpt-luna",
                        "cash_balance": 10000.0,
                        "total_equity": 10000.0,
                    },
                ]
            )
        else:
            mock_t.execute.return_value = MagicMock(data=[])
        return mock_t

    mock_db.table.side_effect = table_router

    report = await audit_system_portfolios(
        target_date=target_date,
        lookback_days=1,
        db_client=mock_db,
    )

    assert report["status"] == "clean"
    assert report["anomalies"] == []
    assert report["healed"] == []


class _WriteSpy:
    """Supabase stand-in that answers reads and records every write attempt."""

    def __init__(self, tables: dict[str, list[dict]] | None = None):
        self.tables = tables or {}
        self.writes: list[tuple[str, str]] = []

    def table(self, name: str):
        spy = self

        class _Query:
            def select(self, *_a, **_k):
                return self

            def eq(self, *_a, **_k):
                return self

            def gte(self, *_a, **_k):
                return self

            def lte(self, *_a, **_k):
                return self

            def lt(self, *_a, **_k):
                return self

            def like(self, *_a, **_k):
                return self

            def is_(self, *_a, **_k):
                return self

            def order(self, *_a, **_k):
                return self

            def limit(self, *_a, **_k):
                return self

            def update(self, payload):
                spy.writes.append((name, "update"))
                return self

            def insert(self, payload):
                spy.writes.append((name, "insert"))
                return self

            def upsert(self, payload, **_k):
                spy.writes.append((name, "upsert"))
                return self

            def delete(self):
                spy.writes.append((name, "delete"))
                return self

            def execute(self):
                return MagicMock(data=spy.tables.get(name, []))

        return _Query()


@pytest.mark.asyncio
async def test_missing_daily_spy_trade_is_reported_and_never_reconstructed():
    """The whole point of dropping --fix: a missed leg stays missed, and nothing is written."""
    from audit.portfolio_auditor import audit_system_portfolios

    target_date = "2026-09-29"
    pred = {
        "id": "pred-1",
        "model_name": "MiniMax-M3.1-Flash",
        "predicted_direction": "UP",
        "expected_return_pct": 0.15,
        "target_date": target_date,
        "open_price": 766.83,
        "high_price": 766.98,
        "low_price": 762.37,
        "close_price": 764.08,
    }
    spy = _WriteSpy(
        {
            "daily_predictions": [pred],
            "portfolios": [
                {
                    "id": "p-1",
                    "owner_id": "sys-daily-spy-close-minimax-flash",
                    "cash_balance": 10000.0,
                    "total_equity": 10000.0,
                }
            ],
            "trades": [],
            "portfolio_positions": [],
            "portfolio_performance": [],
        }
    )

    report = await audit_system_portfolios(target_date=target_date, lookback_days=1, db_client=spy)

    assert any(a["type"] == "MISSING_DAILY_SPY_TRADE" for a in report["anomalies"])
    assert report["healed"] == []
    assert spy.writes == [], f"auditor mutated rows: {spy.writes}"


@pytest.mark.asyncio
async def test_picks_audit_flags_stale_legs_and_never_liquidates_them():
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from audit.portfolio_auditor import _audit_picks_portfolios

    now_ny = datetime(2026, 11, 19, 18, 0, tzinfo=ZoneInfo("America/New_York"))
    spy = _WriteSpy(
        {
            "trades": [
                {"id": "t1", "ticker": "NVDA", "signal": "BUY", "executed_at": "2026-11-19T14:30:00Z"},
            ],
            "portfolio_performance": [],
        }
    )

    anomalies, healed, flagged = await _audit_picks_portfolios(
        spy, {"sys-picks-consensus": {"id": "pf-1", "owner_id": "sys-picks-consensus"}}, now_ny
    )

    assert any(a["type"] == "unliquidated_picks_legs" for a in anomalies)
    assert flagged
    assert healed == []
    assert spy.writes == []


@pytest.mark.asyncio
async def test_max_pain_audit_flags_and_never_exits(monkeypatch):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from audit import max_pain_auditor

    async def _boom(*_a, **_k):
        raise AssertionError("max-pain auditor must never exit a position")

    monkeypatch.setattr(max_pain_auditor, "_attempt_live_max_pain_exit", _boom)

    spy = _WriteSpy(
        {
            "portfolio_positions": [
                {
                    "ticker": "SPY",
                    "quantity": 10,
                    "average_cost_basis": 763.0,
                    "last_updated_at": "2026-11-19T14:30:00Z",
                }
            ]
        }
    )
    now_ny = datetime(2026, 11, 19, 18, 0, tzinfo=ZoneInfo("America/New_York"))

    anomalies, healed, flagged = await max_pain_auditor.audit_max_pain_portfolio(
        spy,
        {max_pain_auditor.SYS_MAX_PAIN_OWNER_ID: {"id": "pf-mp", "owner_id": max_pain_auditor.SYS_MAX_PAIN_OWNER_ID}},
        "2026-11-19",
        ["2026-11-19"],
        now_ny,
    )

    assert anomalies and flagged
    assert healed == []
    assert spy.writes == []


@pytest.mark.asyncio
async def test_audit_accepts_a_quote_priced_entry_after_the_session_lane_inception(mock_db):
    """From 2026-12-04 the entry is the 09:31 quote, so a gap from the open is correct."""
    from audit.portfolio_auditor import audit_system_portfolios

    target_date = "2026-12-04"
    pred = {
        "id": "pred-12-04",
        "model_name": "deepseek-flash",
        "predicted_direction": "UP",
        "expected_return_pct": 0.30,
        "target_date": target_date,
        "open_price": 733.71,
        "high_price": 736.18,
        "low_price": 728.97,
        "close_price": 730.72,
    }

    def table_router(table_name):
        mock_t = MagicMock()
        mock_t.select.return_value = mock_t
        mock_t.eq.return_value = mock_t
        mock_t.is_.return_value = mock_t
        mock_t.gte.return_value = mock_t
        mock_t.lte.return_value = mock_t
        mock_t.like.return_value = mock_t

        if table_name == "daily_predictions":
            mock_t.execute.return_value = MagicMock(data=[pred])
        elif table_name == "portfolios":
            mock_t.execute.return_value = MagicMock(
                data=[
                    {
                        "id": "p-1",
                        "owner_id": "sys-daily-spy-deepseek-flash",
                        "cash_balance": 10000.0,
                        "total_equity": 10000.0,
                    },
                ]
            )
        elif table_name == "trades":
            # 734.21 is the 09:31 quote, 0.07% above the 733.71 open: a correct trade.
            mock_t.execute.return_value = MagicMock(
                data=[
                    {
                        "id": "t-entry",
                        "signal": "BUY",
                        "price": 734.21,
                        "quantity": 13,
                        "executed_at": f"{target_date}T14:31:00Z",
                    },
                    {
                        "id": "t-exit",
                        "signal": "SELL",
                        "price": 739.03,
                        "quantity": 13,
                        "executed_at": f"{target_date}T20:57:00Z",
                    },
                ]
            )
        else:
            mock_t.execute.return_value = MagicMock(data=[])
        return mock_t

    mock_db.table.side_effect = table_router

    report = await audit_system_portfolios(
        target_date=target_date,
        lookback_days=1,
        db_client=mock_db,
    )

    assert [a["type"] for a in report.get("anomalies", [])] == []


@pytest.mark.asyncio
async def test_audit_flags_a_quote_outside_the_session_range(mock_db):
    """The replacement invariant for the 09:31 lane: the booked price must be in the range."""
    from audit.portfolio_auditor import audit_system_portfolios

    target_date = "2026-12-04"
    pred = {
        "id": "pred-range",
        "model_name": "deepseek-flash",
        "predicted_direction": "UP",
        "expected_return_pct": 0.30,
        "target_date": target_date,
        "open_price": 733.71,
        "high_price": 736.18,
        "low_price": 728.97,
        "close_price": 730.72,
    }

    def table_router(table_name):
        mock_t = MagicMock()
        mock_t.select.return_value = mock_t
        mock_t.eq.return_value = mock_t
        mock_t.is_.return_value = mock_t
        mock_t.gte.return_value = mock_t
        mock_t.lte.return_value = mock_t
        mock_t.like.return_value = mock_t
        if table_name == "daily_predictions":
            mock_t.execute.return_value = MagicMock(data=[pred])
        elif table_name == "portfolios":
            mock_t.execute.return_value = MagicMock(
                data=[
                    {"id": "p-1", "owner_id": "sys-daily-spy-deepseek-flash", "cash_balance": 1e4, "total_equity": 1e4}
                ]
            )
        elif table_name == "trades":
            # 733.10 was the pre-market quote: 0.1% under the session low, so it cannot be a fill.
            mock_t.execute.return_value = MagicMock(
                data=[
                    {
                        "id": "t-entry",
                        "signal": "BUY",
                        "price": 727.90,
                        "quantity": 13,
                        "executed_at": f"{target_date}T14:31:00Z",
                    },
                    {
                        "id": "t-exit",
                        "signal": "SELL",
                        "price": 730.72,
                        "quantity": 13,
                        "executed_at": f"{target_date}T20:57:00Z",
                    },
                ]
            )
        else:
            mock_t.execute.return_value = MagicMock(data=[])
        return mock_t

    mock_db.table.side_effect = table_router
    report = await audit_system_portfolios(target_date=target_date, lookback_days=1, db_client=mock_db)
    assert [a["type"] for a in report.get("anomalies", [])] == ["INVALID_ENTRY_PRICE_DAILY_SPY"]


@pytest.mark.asyncio
async def test_audit_keeps_the_open_based_check_for_the_bond_lane(mock_db):
    """TLT still enters pre-market off the session open, so it is not gated by the SPY inception."""
    from audit.portfolio_auditor import audit_system_portfolios

    target_date = "2026-12-04"
    pred = {
        "id": "pred-tlt",
        "ticker": "TLT",
        "model_name": "gpt-6-luna",
        "predicted_direction": "UP",
        "expected_return_pct": 0.2,
        "target_date": target_date,
        "open_price": 80.60,
        "high_price": 81.10,
        "low_price": 80.40,
        "close_price": 80.90,
    }

    def table_router(table_name):
        mock_t = MagicMock()
        mock_t.select.return_value = mock_t
        mock_t.eq.return_value = mock_t
        mock_t.is_.return_value = mock_t
        mock_t.gte.return_value = mock_t
        mock_t.lte.return_value = mock_t
        mock_t.like.return_value = mock_t
        if table_name == "daily_predictions":
            mock_t.execute.return_value = MagicMock(data=[pred])
        elif table_name == "portfolios":
            mock_t.execute.return_value = MagicMock(
                data=[
                    {
                        "id": "p-tlt",
                        "owner_id": "sys-daily-tlt-close-gpt-luna",
                        "cash_balance": 1e4,
                        "total_equity": 1e4,
                    }
                ]
            )
        elif table_name == "trades":
            # Pre-market entry 0.9% under the open: still the old rule's target, and inside the band.
            mock_t.execute.return_value = MagicMock(
                data=[
                    {
                        "id": "t-in",
                        "signal": "BUY",
                        "price": 79.90,
                        "quantity": 2,
                        "executed_at": f"{target_date}T14:30:00Z",
                    },
                    {
                        "id": "t-out",
                        "signal": "SELL",
                        "price": 80.90,
                        "quantity": 2,
                        "executed_at": f"{target_date}T20:50:00Z",
                    },
                ]
            )
        else:
            mock_t.execute.return_value = MagicMock(data=[])
        return mock_t

    mock_db.table.side_effect = table_router
    report = await audit_system_portfolios(target_date=target_date, lookback_days=1, db_client=mock_db)
    assert [a["type"] for a in report.get("anomalies", [])] == ["INVALID_ENTRY_PRICE_DAILY_SPY"]
