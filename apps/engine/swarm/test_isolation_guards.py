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

    def eq(self, *_args, **_kwargs):
        return self

    def gte(self, *_args, **_kwargs):
        return self

    def is_(self, *_args, **_kwargs):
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
