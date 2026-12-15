"""Continuous model portfolios: epoch sync command + migration contracts.

Spec: specs/continuous-model-portfolios/SPEC.md. Portfolios are version-free
(family slot owner ids); the model version lives in `trades.model_version` and
`portfolio_model_epochs`. Bumping a model version is a config edit plus an
idempotent `main.py model-epoch --slot <slot>` run.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from cli.audit import sync_model_epochs
from core.config import PORTFOLIO_MODELS

REPO_ROOT = Path(__file__).resolve().parents[3]
MIGRATION_DIR = REPO_ROOT / "db" / "migrations"
RENAME_SQL = MIGRATION_DIR / "20261215130000_rename_model_portfolios.sql"
EPOCH_SQL = MIGRATION_DIR / "20261215140000_model_epochs_and_trade_version.sql"
BOARD_SQL = MIGRATION_DIR / "20261215150000_leaderboard_metrics_portfolio_slots.sql"
REVISION_SQL = MIGRATION_DIR / "20261215160000_portfolio_epoch_provider_revision.sql"


class _FakeTable:
    """Minimal PostgREST-ish table honouring the chain calls sync_model_epochs uses."""

    def __init__(self, rows: list[dict]) -> None:
        self.rows = rows
        self.action = "select"
        self.filters: dict[str, object] = {}
        self.payload: dict | None = None
        self.order_by: tuple[str, bool] | None = None
        self.update_id: str | None = None

    def select(self, *_args, **_kwargs):
        self.action = "select"
        return self

    def order(self, column: str, desc: bool = False):
        self.order_by = (column, desc)
        return self

    def eq(self, column: str, value):
        if self.action == "update":
            self.update_id = str(value)
        else:
            self.filters[column] = value
        return self

    def update(self, payload: dict):
        self.action = "update"
        self.payload = payload
        return self

    def insert(self, payload: dict):
        self.action = "insert"
        self.payload = payload
        return self

    def execute(self):
        if self.action == "select":
            rows = [dict(r) for r in self.rows if all(r.get(k) == v for k, v in self.filters.items())]
            if self.order_by:
                column, desc = self.order_by
                rows.sort(key=lambda r: r[column], reverse=desc)
            return SimpleNamespace(data=rows)
        if self.action == "insert":
            assert self.payload is not None
            row = dict(self.payload)
            row.setdefault("id", f"e-{len(self.rows) + 1}")
            row.setdefault("ended_at", None)
            self.rows.append(row)
            return SimpleNamespace(data=[row])
        if self.action == "update":
            assert self.payload is not None
            for row in self.rows:
                if row["id"] == self.update_id:
                    row.update(self.payload)
            return SimpleNamespace(data=[])
        raise AssertionError(self.action)


class _FakeClient:
    def __init__(self, portfolios: list[dict], epochs: list[dict]) -> None:
        self.tables = {"portfolios": portfolios, "portfolio_model_epochs": epochs}

    def table(self, name: str) -> _FakeTable:
        return _FakeTable(self.tables[name])


def test_rename_migration_renames_only_the_versioned_active_owners():
    sql = RENAME_SQL.read_text(encoding="utf-8")
    pairs = dict(re.findall(r"\('([^']+)', '([^']+)'\)", sql))
    assert pairs == {
        "claude-haiku-5-5": "claude-haiku",
        "gpt-6-luna": "gpt-luna",
        "gemini-3.5-flash-lite": "gemini-flash-lite",
        "MiniMax-M3.1-Flash": "minimax-flash",
        "sys-daily-spy-MiniMax-M3.1-Flash": "sys-daily-spy-minimax-flash",
        "sys-daily-spy-close-MiniMax-M3.1-Flash": "sys-daily-spy-close-minimax-flash",
        "sys-picks-MiniMax-M3.1-Flash": "sys-picks-minimax-flash",
        "sys-picks-gpt-6-luna": "sys-picks-gpt-luna",
        "sys-daily-tlt-close-gpt-6-luna": "sys-daily-tlt-close-gpt-luna",
    }
    assert "UPDATE public.portfolios" in sql
    upper = sql.upper()
    for forbidden in ("DELETE FROM", "INSERT INTO", "CREATE TABLE", "TRUNCATE"):
        assert forbidden not in upper


def test_epoch_migration_inlines_portfolio_models_map():
    sql = EPOCH_SQL.read_text(encoding="utf-8")
    for slot, model in PORTFOLIO_MODELS.items():
        assert f"'{slot}', '{model}'" in sql, (slot, model)
    assert "CREATE TABLE IF NOT EXISTS public.portfolio_model_epochs" in sql
    assert "create unique index if not exists uq_portfolio_model_epochs_one_open" in sql.lower()
    assert "where ended_at is null" in sql.lower()
    assert "ALTER TABLE public.portfolio_model_epochs ENABLE ROW LEVEL SECURITY" in sql
    assert "ALTER TABLE public.trades ADD COLUMN IF NOT EXISTS model_version TEXT" in sql
    assert "TRIGGER trg_fill_trade_model_version" in sql
    for archived_jev in (
        "sys-daily-spy-close-jev-local-autoresearched",
        "sys-daily-spy-close-jev-four-regime-champion",
    ):
        assert f"('{archived_jev}', '~typesafe/jev-latest', TRUE)" in sql, archived_jev


def test_trade_stamp_trigger_prefers_decision_then_epoch():
    sql = EPOCH_SQL.read_text(encoding="utf-8")
    fn_start = sql.index("CREATE OR REPLACE FUNCTION public.fill_trade_model_version")
    fn_end = sql.index("DROP TRIGGER IF EXISTS trg_fill_trade_model_version")
    fn = sql[fn_start:fn_end]
    assert fn.index("FROM public.decisions d") < fn.index("FROM public.portfolio_model_epochs e")
    assert "IF v_model IS NULL THEN" in fn
    assert "IF NEW.model_version IS NOT NULL AND btrim(NEW.model_version) <> ''" in fn
    trigger = sql[sql.index("CREATE TRIGGER trg_fill_trade_model_version") :]
    assert "BEFORE INSERT ON public.trades" in trigger
    assert "EXECUTE FUNCTION public.fill_trade_model_version()" in trigger


def test_metrics_rpc_maps_slots_to_model_versions():
    sql = BOARD_SQL.read_text(encoding="utf-8")
    assert "portfolio_models(slot, model_id) AS (" in sql
    for slot, model in PORTFOLIO_MODELS.items():
        assert f"('{slot}', '{model}')" in sql, (slot, model)
    assert "d.model_name IN (SELECT model_id FROM portfolio_models)" in sql
    assert "dp.model_name IN (SELECT model_id FROM portfolio_models)" in sql
    assert "LEFT JOIN portfolio_models pm ON pm.slot = ap.owner_id" in sql
    assert "LEFT JOIN model_decisions mdec ON mdec.m_name = pm.model_id" in sql
    assert "LEFT JOIN model_conviction mconv ON mconv.m_name = pm.model_id" in sql


def test_bump_command_opens_epoch_for_missing_and_is_idempotent():
    portfolios = [
        {"id": "p-llm", "owner_id": "deepseek-flash"},
        {"id": "p-spy", "owner_id": "sys-daily-spy-deepseek-flash"},
        {"id": "p-unrelated", "owner_id": "sys-max-pain"},
    ]
    epochs: list[dict] = []
    client = _FakeClient(portfolios, epochs)

    first = sync_model_epochs("deepseek-flash", client=client, now="2026-12-15T12:00:00+00:00")
    assert set(first["opened"]) == {"deepseek-flash", "sys-daily-spy-deepseek-flash"}
    assert first["closed"] == []
    assert len(epochs) == 2
    assert {e["portfolio_id"] for e in epochs} == {"p-llm", "p-spy"}
    assert all(e["model_id"] == "deepseek-flash" and e["ended_at"] is None for e in epochs)

    snapshot = json.dumps(epochs, sort_keys=True)
    portfolios_snapshot = json.dumps(portfolios, sort_keys=True)
    second = sync_model_epochs("deepseek-flash", client=client, now="2026-12-15T13:00:00+00:00")
    assert second["opened"] == [] and second["closed"] == []
    assert set(second["unchanged"]) == {"deepseek-flash", "sys-daily-spy-deepseek-flash"}
    assert json.dumps(epochs, sort_keys=True) == snapshot
    assert json.dumps(portfolios, sort_keys=True) == portfolios_snapshot


def test_bump_command_closes_old_epoch_and_opens_new_without_touching_portfolios(monkeypatch):
    portfolios = [{"id": "p-llm", "owner_id": "minimax-flash"}]
    epochs = [
        {
            "id": "e1",
            "portfolio_id": "p-llm",
            "model_id": "MiniMax-M3.1-Flash",
            "started_at": "2026-12-01T00:00:00+00:00",
            "ended_at": None,
        }
    ]
    client = _FakeClient(portfolios, epochs)
    import core.config as engine_config

    monkeypatch.setitem(engine_config.PORTFOLIO_MODELS, "minimax-flash", "MiniMax-M4-Flash")

    summary = sync_model_epochs("minimax-flash", client=client, now="2026-12-20T00:00:00+00:00")
    assert summary["closed"] == ["minimax-flash"]
    assert summary["opened"] == ["minimax-flash"]
    assert epochs[0]["ended_at"] == "2026-12-20T00:00:00+00:00"
    opened = [e for e in epochs if e["id"] != "e1"]
    assert len(opened) == 1
    assert opened[0]["model_id"] == "MiniMax-M4-Flash"
    assert opened[0]["ended_at"] is None
    assert portfolios == [{"id": "p-llm", "owner_id": "minimax-flash"}]


def test_revision_migration_adds_nullable_column_and_backfills_open_epochs():
    sql = REVISION_SQL.read_text(encoding="utf-8")
    assert "ADD COLUMN IF NOT EXISTS provider_revision TEXT" in sql
    assert "gemini-3.5-flash-lite" in sql and "3.5-flash-lite-07-2026" in sql
    assert "deepseek-flash" in sql and "DeepSeek-V4.1-Flash" in sql
    normalized = " ".join(sql.lower().split())
    assert normalized.count("and ended_at is null") == 2
    assert "notify pgrst, 'reload schema'" in normalized


def test_bump_command_reopens_epoch_when_provider_revision_changes():
    portfolios = [{"id": "p-gem", "owner_id": "gemini-flash-lite"}]
    epochs = [
        {
            "id": "e1",
            "portfolio_id": "p-gem",
            "model_id": "gemini-3.5-flash-lite",
            "started_at": "2026-10-26T00:00:00+00:00",
            "ended_at": None,
            "provider_revision": "3.5-flash-lite-07-2026",
        }
    ]
    client = _FakeClient(portfolios, epochs)

    same = sync_model_epochs(
        "gemini-flash-lite",
        client=client,
        now="2026-12-15T12:00:00+00:00",
        provider_revision="3.5-flash-lite-07-2026",
    )
    assert same["unchanged"] == ["gemini-flash-lite"]
    assert len(epochs) == 1

    bumped = sync_model_epochs(
        "gemini-flash-lite",
        client=client,
        now="2026-12-20T00:00:00+00:00",
        provider_revision="3.5-flash-lite-08-2026",
    )
    assert bumped["closed"] == ["gemini-flash-lite"]
    assert bumped["opened"] == ["gemini-flash-lite"]
    assert epochs[0]["ended_at"] == "2026-12-20T00:00:00+00:00"
    opened = [e for e in epochs if e["id"] != "e1"]
    assert len(opened) == 1
    assert opened[0]["model_id"] == "gemini-3.5-flash-lite"
    assert opened[0]["provider_revision"] == "3.5-flash-lite-08-2026"
    assert opened[0]["ended_at"] is None


def test_bump_command_stores_provider_revision_on_new_epoch():
    client = _FakeClient(
        [{"id": "p-ds", "owner_id": "deepseek-flash"}],
        [],
    )
    sync_model_epochs(
        "deepseek-flash",
        client=client,
        now="2026-12-15T12:00:00+00:00",
        provider_revision="DeepSeek-V4.1-Flash",
    )
    epochs = client.tables["portfolio_model_epochs"]
    assert len(epochs) == 1
    assert epochs[0]["provider_revision"] == "DeepSeek-V4.1-Flash"


def test_bump_command_ignores_absent_provider_revision():
    epochs = [
        {
            "id": "e1",
            "portfolio_id": "p-gem",
            "model_id": "gemini-3.5-flash-lite",
            "started_at": "2026-10-26T00:00:00+00:00",
            "ended_at": None,
            "provider_revision": "3.5-flash-lite-07-2026",
        }
    ]
    client = _FakeClient([{"id": "p-gem", "owner_id": "gemini-flash-lite"}], epochs)

    summary = sync_model_epochs(
        "gemini-flash-lite",
        client=client,
        now="2026-12-20T00:00:00+00:00",
        provider_revision=None,
    )

    assert summary["unchanged"] == ["gemini-flash-lite"]
    assert len(epochs) == 1
    assert epochs[0]["ended_at"] is None


def test_handle_model_epoch_resolves_provider_revision(monkeypatch, capsys):
    import cli.audit as audit

    captured: dict[str, object] = {}

    def fake_sync(slot, *, provider_revision=None, **_kwargs):
        captured["slot"] = slot
        captured["provider_revision"] = provider_revision
        return {"slot": slot, "provider_revision": provider_revision}

    monkeypatch.setattr(
        "core.llm.model_catalog.resolve_provider_revision",
        lambda model_id: "3.5-flash-lite-07-2026" if model_id == "gemini-3.5-flash-lite" else None,
    )
    monkeypatch.setattr(audit, "sync_model_epochs", fake_sync)

    audit.handle_model_epoch(argparse.Namespace(slot="gemini-flash-lite"))

    assert captured == {"slot": "gemini-flash-lite", "provider_revision": "3.5-flash-lite-07-2026"}
    assert '"provider_revision": "3.5-flash-lite-07-2026"' in capsys.readouterr().out


def test_bump_command_rejects_unknown_slot():
    with pytest.raises(ValueError, match="Unknown model slot"):
        sync_model_epochs("not-a-slot", client=object(), now="2026-12-15T12:00:00+00:00")


def test_picks_model_tracks_resolve_from_portfolio_models(monkeypatch):
    import core.config as engine_config
    from execution import picks_legs

    monkeypatch.setitem(engine_config.PORTFOLIO_MODELS, "minimax-flash", "MiniMax-M4-Flash")
    monkeypatch.setitem(engine_config.MODEL_TO_PORTFOLIO_OWNER, "MiniMax-M4-Flash", "minimax-flash")
    monkeypatch.delitem(engine_config.MODEL_TO_PORTFOLIO_OWNER, "MiniMax-M3.1-Flash", raising=False)
    assert picks_legs.picks_model_tracks() == (
        "deepseek-flash",
        "MiniMax-M4-Flash",
        "gpt-6-luna",
        "consensus",
    )
    assert picks_legs.picks_owner_id("MiniMax-M4-Flash") == "sys-picks-minimax-flash"
    source = Path(picks_legs.__file__).read_text(encoding="utf-8")
    assert "MiniMax-M3.1-Flash" not in source
    assert "gpt-6-luna" not in source


@pytest.mark.asyncio
async def test_autoresearch_filters_portfolios_by_slot_and_decisions_by_model():
    from datetime import date

    from autoresearch.metrics import _daily_returns
    from autoresearch.runner import _check_safety

    log: list[tuple[str, list[tuple[str, list]]]] = []

    class _Q:
        def __init__(self, table: str) -> None:
            self.table = table
            self.filters: list[tuple[str, list]] = []

        def select(self, *_args, **_kwargs):
            return self

        def in_(self, field: str, values):
            self.filters.append((field, list(values)))
            return self

        def gte(self, *_args):
            return self

        def lte(self, *_args):
            return self

        def order(self, *_args, **_kwargs):
            return self

        async def execute(self):
            log.append((self.table, self.filters))
            return SimpleNamespace(data=[])

    class _Client:
        def table(self, name: str) -> _Q:
            return _Q(name)

    client = _Client()
    await _daily_returns(client, {"gpt-6-luna"}, date(2026, 12, 1), date(2026, 12, 5))
    assert log[-1][0] == "portfolio_performance"
    assert ("portfolios.owner_id", ["gpt-luna"]) in log[-1][1]

    log.clear()
    with patch("autoresearch.runner.get_async_db_client", new=AsyncMock(return_value=client)):
        crashed, _reason = await _check_safety(date(2026, 12, 1), date(2026, 12, 5), owner_list=["gpt-6-luna"])
    assert crashed is True
    trade_filters = [filters for table, filters in log if table == "trades"][0]
    assert ("portfolios.owner_id", ["gpt-luna"]) in trade_filters
    decision_filters = [filters for table, filters in log if table == "decisions"][0]
    assert ("model_name", ["gpt-6-luna"]) in decision_filters
