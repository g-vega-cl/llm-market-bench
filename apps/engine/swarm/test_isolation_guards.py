"""Regression tests proving swarm books stay excluded from benchmark trust, Alpaca alerts, flatten, and CLI wiring."""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from audit.strategy_trust import _load_trust_inputs
from cli.parser import build_parser
from cli.router import DISPATCH_MAP, run_cli
from core.config import COMMAND_SWARM_AUTORESEARCH, COMMAND_SWARM_DAILY, COMMAND_SWARM_TRUST
from execution.flatten import keep_targets
from execution.mirror_alerts import alert_unmirrored_session


class _QueryMock:
    def __init__(self, rows: list[dict]):
        self._rows = rows

    def select(self, *_args, **_kwargs):
        return self

    def eq(self, col: str, val: object):
        return _QueryMock([r for r in self._rows if r.get(col) == val])

    def gte(self, col: str, val: object):
        return _QueryMock([r for r in self._rows if str(r.get(col) or "") >= str(val)])

    def lte(self, col: str, val: object):
        return _QueryMock([r for r in self._rows if str(r.get(col) or "") <= str(val)])

    def is_(self, col: str, val: object):
        if str(val).lower() == "null":
            return _QueryMock([r for r in self._rows if r.get(col) is None])
        return self

    def or_(self, expr: str):
        if expr == "reasoning_source.is.null,reasoning_source.neq.swarm":
            return _QueryMock([r for r in self._rows if str(r.get("reasoning_source") or "").lower() != "swarm"])
        return self

    def order(self, *_args, **_kwargs):
        return self

    def limit(self, *_args, **_kwargs):
        return self

    def range(self, start: int, end: int):
        return _QueryMock(self._rows[start : end + 1])

    def execute(self):
        return SimpleNamespace(data=self._rows)


class _StubDB:
    def __init__(self, tables: dict[str, list[dict]]):
        self.tables = tables

    def table(self, name: str):
        return _QueryMock(self.tables.get(name, []))


def test_strategy_trust_excludes_swarm_portfolios_by_prefix_and_cohort():
    db = _StubDB(
        {
            "price_history": [{"fetched_at": "2026-12-26T21:00:00+00:00", "close": 590.0}],
            "portfolios": [
                {"id": "p-bench", "owner_id": "gpt-luna", "cohort": "benchmark"},
                {"id": "p-swarm-prefix", "owner_id": "swarm-exp-momentum", "cohort": "swarm"},
                {"id": "p-swarm-cohort", "owner_id": "sys-custom-probe", "cohort": "swarm"},
            ],
            "portfolio_performance": [
                {"portfolio_id": "p-bench", "date": "2026-12-26", "total_equity": 10200.0},
                {"portfolio_id": "p-swarm-prefix", "date": "2026-12-26", "total_equity": 15000.0},
                {"portfolio_id": "p-swarm-cohort", "date": "2026-12-26", "total_equity": 15000.0},
            ],
            "trades": [
                {"id": "t1", "portfolio_id": "p-bench", "executed_at": "2026-12-26T15:00:00+00:00"},
                {"id": "t2", "portfolio_id": "p-swarm-prefix", "executed_at": "2026-12-26T15:00:00+00:00"},
                {"id": "t3", "portfolio_id": "p-swarm-cohort", "executed_at": "2026-12-26T15:00:00+00:00"},
            ],
            "order_attestations": [],
            "system_audits": [],
        }
    )

    _, portfolios_raw, _ = _load_trust_inputs(db)
    assert [p["portfolio_id"] for p in portfolios_raw] == ["p-bench"]


def test_mirror_alerts_skips_swarm_and_no_mirror_trades():
    db = _StubDB(
        {
            "trades": [
                {
                    "id": "t-swarm",
                    "portfolio_id": "p-swarm",
                    "ticker": "NVDA",
                    "signal": "BUY",
                    "alpaca_status": "NO_MIRROR",
                },
                {
                    "id": "t-swarm-null",
                    "portfolio_id": "p-swarm",
                    "ticker": "AAPL",
                    "signal": "BUY",
                    "alpaca_status": None,
                },
            ],
            "portfolios": [{"id": "p-swarm", "owner_id": "swarm-exp-momentum"}],
        }
    )

    with patch("execution.mirror_alerts.enqueue_mirror_alert", return_value=True) as mock_enq:
        sent = alert_unmirrored_session(db, now=datetime(2026, 12, 26, 16, 0, tzinfo=UTC))

    assert sent == 0
    mock_enq.assert_not_called()


def test_flatten_keep_targets_ignores_swarm_positions():
    db = _StubDB(
        {
            "portfolios": [
                {"id": "p-bench", "owner_id": "gpt-luna"},
                {"id": "p-swarm", "owner_id": "swarm-exp-momentum"},
            ],
            "portfolio_positions": [
                {"portfolio_id": "p-bench", "ticker": "XBI", "quantity": 5},
                {"portfolio_id": "p-swarm", "ticker": "NVDA", "quantity": 10},
            ],
        }
    )
    fake_client = MagicMock()
    with patch("execution.flatten._not_shortable_for_keep", return_value=True):
        targets = keep_targets(db, fake_client)

    assert targets == {"XBI": 1}


def test_cli_wires_all_three_swarm_commands():
    parser = build_parser()
    for cmd in (COMMAND_SWARM_DAILY, COMMAND_SWARM_AUTORESEARCH, COMMAND_SWARM_TRUST):
        assert cmd in DISPATCH_MAP
        parsed = parser.parse_args([cmd, "--dry-run", "--json"])
        assert parsed.command == cmd
        assert parsed.dry_run is True
        assert parsed.json is True

    with patch("cli.swarm.run_swarm_daily", new=AsyncMock(return_value=[])) as mock_daily:
        run_cli(["swarm-daily", "--dry-run", "--swarm-owner", "swarm-exp-momentum"])
    mock_daily.assert_awaited_once_with(dry_run=True, owner_filter="swarm-exp-momentum", max_concurrency=4)


def test_lane_for_trade_and_drain_unattested_trades_block_all_swarm_alpaca_orders():
    import asyncio

    from execution import attestation as att
    from execution.receipt_book import lane_for_trade

    db = _StubDB(
        {
            "portfolios": [
                {"id": "p-bench", "owner_id": "sys-daily-spy-deepseek-flash", "cohort": "benchmark"},
                {"id": "p-swarm-prefix", "owner_id": "swarm-live-spy-vwap", "cohort": "benchmark"},
                {"id": "p-swarm-cohort", "owner_id": "custom-shadow", "cohort": "swarm"},
            ],
            "trades": [
                {
                    "id": "t-bench-1",
                    "portfolio_id": "p-bench",
                    "ticker": "SPY",
                    "signal": "BUY",
                    "executed_at": "2026-12-28T15:00:00+00:00",
                    "alpaca_status": "NO_MIRROR",
                    "reasoning_source": "daily_prediction",
                },
                {
                    "id": "t-swarm-source",
                    "portfolio_id": "p-swarm-prefix",
                    "ticker": "SPY",
                    "signal": "BUY",
                    "executed_at": "2026-12-28T15:00:00+00:00",
                    "alpaca_status": "NO_MIRROR",
                    "reasoning_source": "swarm",
                },
                {
                    "id": "t-swarm-cohort",
                    "portfolio_id": "p-swarm-cohort",
                    "ticker": "TLT",
                    "signal": "SHORT",
                    "executed_at": "2026-12-28T15:00:00+00:00",
                    "alpaca_status": None,
                    "reasoning_source": None,
                },
            ],
            "order_attestations": [],
        }
    )

    # All three isolation axes reject independently: reasoning_source, swarm- prefix, and cohort='swarm'.
    assert lane_for_trade(db, {"portfolio_id": "p-bench", "reasoning_source": "swarm"}) is None
    assert lane_for_trade(db, {"portfolio_id": "p-swarm-prefix", "reasoning_source": None}) is None
    assert lane_for_trade(db, {"portfolio_id": "p-swarm-cohort", "reasoning_source": None}) is None
    assert lane_for_trade(db, {"portfolio_id": "p-bench", "reasoning_source": "daily_prediction"}) == (
        "sys-daily-spy-deepseek-flash"
    )

    with (
        patch("execution.attestation.session_is_open", return_value=True),
        patch(
            "execution.attestation.attest_trade",
            new_callable=AsyncMock,
            return_value={"status": "SUBMITTED", "skipped": False},
        ) as mock_attest,
    ):
        attested = asyncio.run(
            att.drain_unattested_trades(sb=db, broker=MagicMock(), now_utc=datetime(2026, 12, 28, 15, 5, tzinfo=UTC))
        )

    assert attested == 1
    assert mock_attest.await_count == 1
    assert mock_attest.await_args.kwargs["trade_id"] == "t-bench-1"
    assert mock_attest.await_args.kwargs["lane"] == "sys-daily-spy-deepseek-flash"
