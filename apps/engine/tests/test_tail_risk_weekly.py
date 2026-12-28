"""Hermetic tests for weekly tail risks, storage, CLI, and workflow-facing behavior."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pydantic import ValidationError


@pytest.mark.asyncio
async def test_run_weekly_tail_risks_stores_five_memories():
    from tasks import tail_risk_task as task

    now = datetime(2026, 12, 27, 22, 0, tzinfo=UTC)
    db = MagicMock()
    db.table.return_value.select.return_value.eq.return_value.gte.return_value.order.return_value.limit.return_value.execute.return_value = MagicMock(
        data=[]
    )
    report = task.WeeklyTailRiskReport(summary="Elevated geopolitical risk.", risks=[_sample_risk(i) for i in range(5)])

    with (
        patch.object(task, "fetch_weekly_inputs", return_value=(_newsletter_rows(), _wire_rows())),
        patch.object(task, "generate_tail_risks", new_callable=AsyncMock, return_value=report) as mock_gen,
        patch.object(task, "add_memory", return_value="mem-1") as mock_add,
    ):
        result = await task.run_weekly_tail_risks(now=now, db=db)

    assert result["status"] == "ok"
    assert result["week_of"] == "2026-12-27"
    assert len(result["memory_ids"]) == 5
    assert mock_gen.await_count == 1
    assert mock_add.call_count == 5
    kwargs = mock_add.call_args.kwargs
    assert kwargs["memory_type"] == "TAIL_RISK"
    assert kwargs["metadata"]["week_of"] == "2026-12-27"
    assert kwargs["metadata"]["probability_pct"] == 35
    assert kwargs["importance_score"] == 8


@pytest.mark.asyncio
async def test_run_weekly_tail_risks_skips_when_week_exists():
    from tasks import tail_risk_task as task

    now = datetime(2026, 12, 27, 22, 0, tzinfo=UTC)
    db = MagicMock()
    db.table.return_value.select.return_value.eq.return_value.gte.return_value.order.return_value.limit.return_value.execute.return_value = MagicMock(
        data=[{"id": f"existing-{i}", "metadata": {"week_of": "2026-12-27"}} for i in range(5)]
    )

    with (
        patch.object(task, "fetch_weekly_inputs") as mock_fetch,
        patch.object(task, "generate_tail_risks", new_callable=AsyncMock) as mock_gen,
    ):
        result = await task.run_weekly_tail_risks(now=now, db=db)

    assert result["status"] == "skipped"
    assert result["reason"] == "already_generated"
    mock_fetch.assert_not_called()
    mock_gen.assert_not_called()


@pytest.mark.asyncio
async def test_run_weekly_tail_risks_replaces_incomplete_week():
    from tasks import tail_risk_task as task

    now = datetime(2026, 12, 27, 22, 0, tzinfo=UTC)
    db = MagicMock()
    memories_table = db.table.return_value
    memories_table.select.return_value.eq.return_value.gte.return_value.order.return_value.limit.return_value.execute.side_effect = [
        MagicMock(
            data=[
                {"id": "old-1", "metadata": {"week_of": "2026-12-27"}},
                {"id": "old-2", "metadata": {"week_of": "2026-12-27"}},
            ]
        ),
        MagicMock(
            data=[
                {"id": "old-1", "metadata": {"week_of": "2026-12-27"}},
                {"id": "old-2", "metadata": {"week_of": "2026-12-27"}},
            ]
        ),
        MagicMock(data=[]),
    ]
    report = task.WeeklyTailRiskReport(summary="Summary.", risks=[_sample_risk(i) for i in range(5)])

    with (
        patch.object(task, "fetch_weekly_inputs", return_value=(_newsletter_rows(), _wire_rows())),
        patch.object(task, "generate_tail_risks", new_callable=AsyncMock, return_value=report),
        patch.object(task, "add_memory", return_value="new-mem"),
    ):
        result = await task.run_weekly_tail_risks(now=now, db=db)

    assert result["status"] == "ok"
    memories_table.delete.return_value.in_.assert_called_once_with("id", ["old-1", "old-2"])
    assert result["memory_ids"] == ["new-mem"] * 5


@pytest.mark.asyncio
async def test_generate_tail_risks_builds_prompt_and_closes_client():
    from tasks import tail_risk_task as task

    captured: dict = {}
    report = task.WeeklyTailRiskReport(summary="Summary.", risks=[_sample_risk(i) for i in range(5)])

    class FakeCompletions:
        async def create(self, **kwargs):
            captured.update(kwargs)
            return report

    fake_client = SimpleNamespace(chat=SimpleNamespace(completions=FakeCompletions()))
    raw_client = MagicMock()
    raw_client.close = AsyncMock()
    with (
        patch.object(task, "AsyncOpenAI", return_value=raw_client) as mock_openai,
        patch.object(task, "instructor") as mock_instructor,
    ):
        mock_instructor.from_openai.return_value = fake_client
        result = await task.generate_tail_risks("NEWSLETTER CONTEXT", model="gpt-6-luna")

    assert result == report
    mock_openai.assert_called_once()
    assert mock_openai.call_args.kwargs["timeout"] == 300.0
    assert mock_instructor.from_openai.call_args.kwargs["mode"] == mock_instructor.Mode.JSON
    assert captured["model"] == "gpt-6-luna"
    assert captured["response_model"] is task.WeeklyTailRiskReport
    assert captured["reasoning_effort"] == "medium"
    assert captured["max_retries"] == 2
    assert "NEWSLETTER CONTEXT" in captured["messages"][1]["content"]
    raw_client.close.assert_awaited_once()


@pytest.mark.asyncio
async def test_generate_tail_risks_closes_client_if_instructor_wraps_fails():
    from tasks import tail_risk_task as task

    raw_client = MagicMock()
    raw_client.close = AsyncMock()
    with (
        patch.object(task, "AsyncOpenAI", return_value=raw_client),
        patch.object(task, "instructor") as mock_instructor,
        pytest.raises(RuntimeError, match="wrap failed"),
    ):
        mock_instructor.from_openai.side_effect = RuntimeError("wrap failed")
        await task.generate_tail_risks("CTX", model="gpt-6-luna")
    raw_client.close.assert_awaited_once()


@pytest.mark.asyncio
async def test_run_weekly_tail_risks_replaces_duplicate_week_rows():
    from tasks import tail_risk_task as task

    now = datetime(2026, 12, 27, 22, 0, tzinfo=UTC)
    db = MagicMock()
    six = [{"id": f"old{i}", "metadata": {"week_of": "2026-12-27"}} for i in range(6)]
    memories_table = db.table.return_value
    memories_table.select.return_value.eq.return_value.gte.return_value.order.return_value.limit.return_value.execute.side_effect = [
        MagicMock(data=six),
        MagicMock(data=six),
        MagicMock(data=[]),
    ]
    report = task.WeeklyTailRiskReport(summary="Summary.", risks=[_sample_risk(i) for i in range(5)])
    with (
        patch.object(task, "fetch_weekly_inputs", return_value=(_newsletter_rows(), _wire_rows())),
        patch.object(task, "generate_tail_risks", new_callable=AsyncMock, return_value=report),
        patch.object(task, "add_memory", return_value="new-mem"),
    ):
        result = await task.run_weekly_tail_risks(now=now, db=db)

    assert result["status"] == "ok"
    memories_table.delete.return_value.in_.assert_called_once_with("id", [f"old{i}" for i in range(6)])
    assert len(result["memory_ids"]) == 5


@pytest.mark.asyncio
async def test_run_weekly_tail_risks_skips_when_recheck_finds_complete_week():
    from tasks import tail_risk_task as task

    now = datetime(2026, 12, 27, 22, 0, tzinfo=UTC)
    db = MagicMock()
    five = [{"id": f"m{i}", "metadata": {"week_of": "2026-12-27"}} for i in range(5)]
    db.table.return_value.select.return_value.eq.return_value.gte.return_value.order.return_value.limit.return_value.execute.side_effect = [
        MagicMock(data=[]),
        MagicMock(data=five),
    ]
    report = task.WeeklyTailRiskReport(summary="Summary.", risks=[_sample_risk(i) for i in range(5)])
    with (
        patch.object(task, "fetch_weekly_inputs", return_value=(_newsletter_rows(), _wire_rows())),
        patch.object(task, "generate_tail_risks", new_callable=AsyncMock, return_value=report),
        patch.object(task, "add_memory") as mock_add,
    ):
        result = await task.run_weekly_tail_risks(now=now, db=db)

    assert result["status"] == "skipped"
    assert result["reason"] == "already_generated"
    mock_add.assert_not_called()


@pytest.mark.asyncio
async def test_run_weekly_tail_risks_raises_when_cleanup_incomplete():
    from tasks import tail_risk_task as task

    now = datetime(2026, 12, 27, 22, 0, tzinfo=UTC)
    db = MagicMock()
    memories_table = db.table.return_value
    old_rows = MagicMock(data=[{"id": "old-1", "metadata": {"week_of": "2026-12-27"}}])
    memories_table.select.return_value.eq.return_value.gte.return_value.order.return_value.limit.return_value.execute.side_effect = [
        old_rows,
        old_rows,
        old_rows,
    ]
    report = task.WeeklyTailRiskReport(summary="Summary.", risks=[_sample_risk(i) for i in range(5)])
    with (
        patch.object(task, "fetch_weekly_inputs", return_value=(_newsletter_rows(), _wire_rows())),
        patch.object(task, "generate_tail_risks", new_callable=AsyncMock, return_value=report),
        pytest.raises(RuntimeError, match="1 rows remain"),
    ):
        await task.run_weekly_tail_risks(now=now, db=db)


@pytest.mark.asyncio
async def test_run_weekly_tail_risks_reports_partial_writes():
    from tasks import tail_risk_task as task

    now = datetime(2026, 12, 27, 22, 0, tzinfo=UTC)
    db = MagicMock()
    db.table.return_value.select.return_value.eq.return_value.gte.return_value.order.return_value.limit.return_value.execute.return_value = MagicMock(
        data=[]
    )
    report = task.WeeklyTailRiskReport(summary="Summary.", risks=[_sample_risk(i) for i in range(5)])

    with (
        patch.object(task, "fetch_weekly_inputs", return_value=(_newsletter_rows(), _wire_rows())),
        patch.object(task, "generate_tail_risks", new_callable=AsyncMock, return_value=report),
        patch.object(task, "add_memory", side_effect=["m1", "m2", None, None, None]),
    ):
        result = await task.run_weekly_tail_risks(now=now, db=db)

    assert result["status"] == "partial"
    assert result["memory_ids"] == ["m1", "m2"]


@pytest.mark.asyncio
async def test_run_weekly_tail_risks_skips_without_context():
    from tasks import tail_risk_task as task

    now = datetime(2026, 12, 27, 22, 0, tzinfo=UTC)
    db = MagicMock()
    db.table.return_value.select.return_value.eq.return_value.gte.return_value.order.return_value.limit.return_value.execute.return_value = MagicMock(
        data=[]
    )
    with (
        patch.object(task, "fetch_weekly_inputs", return_value=([], [])) as mock_fetch,
        patch.object(task, "generate_tail_risks", new_callable=AsyncMock) as mock_gen,
    ):
        result = await task.run_weekly_tail_risks(now=now, db=db)

    assert result == {"status": "skipped", "reason": "no_context", "week_of": "2026-12-27"}
    mock_fetch.assert_called_once()
    mock_gen.assert_not_called()


def test_latest_sunday_maps_monday_to_previous_sunday():
    from tasks.tail_risk_task import _latest_sunday

    assert _latest_sunday(datetime(2026, 12, 27, 22, 0, tzinfo=UTC)) == "2026-12-27"
    assert _latest_sunday(datetime(2026, 12, 28, 11, 0, tzinfo=UTC)) == "2026-12-27"


def test_handle_tail_risk_passes_days_and_checks_partial():
    from cli.parser import build_parser
    from cli.trading import handle_tail_risk

    args = build_parser().parse_args(["tail-risk", "--dry-run"])
    assert args.days == 7
    assert args.dry_run is True
    with patch("tasks.tail_risk_task.run_weekly_tail_risks", new_callable=AsyncMock) as mock_run:
        mock_run.return_value = {"status": "dry-run", "week_of": "2026-12-27"}
        handle_tail_risk(args)
    mock_run.assert_awaited_once_with(dry_run=True, days=7)

    with patch(
        "tasks.tail_risk_task.run_weekly_tail_risks", new_callable=AsyncMock, return_value={"status": "partial"}
    ):
        with pytest.raises(SystemExit, match="stored only part"):
            handle_tail_risk(args)


@pytest.mark.asyncio
async def test_fetch_weekly_inputs_propagates_db_errors():
    from tasks import tail_risk_task as task

    db = MagicMock()
    db.table.side_effect = RuntimeError("database unavailable")
    with pytest.raises(RuntimeError, match="database unavailable"):
        task.fetch_weekly_inputs(db, end_time=datetime(2026, 12, 27, 22, 0, tzinfo=UTC))


def test_tail_risk_models_enforce_cardinality_and_bounds():
    from tasks.tail_risk_task import TailRisk, WeeklyTailRiskReport

    with pytest.raises(ValidationError):
        WeeklyTailRiskReport(summary="Too few.", risks=[_sample_risk(0)])
    with pytest.raises(ValidationError):
        TailRisk(
            title="Bad triggers",
            probability_pct=20,
            horizon_days=14,
            market_impact="SPY down",
            thesis="Thesis.",
            triggers=["only one"],
            tickers=["SPY"],
        )
    with pytest.raises(ValidationError):
        TailRisk(
            title="Too many tickers",
            probability_pct=20,
            horizon_days=14,
            market_impact="SPY down",
            thesis="Thesis.",
            triggers=["one", "two"],
            tickers=[f"T{i}" for i in range(7)],
        )
    with pytest.raises(ValidationError):
        TailRisk(
            title="Too long thesis",
            probability_pct=20,
            horizon_days=14,
            market_impact="SPY down",
            thesis=" ".join(["word"] * 91),
            triggers=["one", "two"],
            tickers=["SPY"],
        )
    base = {
        "title": "Valid title",
        "probability_pct": 20,
        "horizon_days": 14,
        "market_impact": "SPY down 2%",
        "thesis": "Valid thesis.",
        "triggers": ["one trigger", "two trigger"],
        "tickers": ["SPY"],
    }
    for override in (
        {"title": "T" * 121},
        {"market_impact": "M" * 301},
        {"triggers": ["x" * 161, "two trigger"]},
        {"tickers": ["T" * 13]},
        {"thesis": "short"},
        {"thesis": "x" * 1201},
    ):
        with pytest.raises(ValidationError):
            TailRisk(**{**base, **override})


@pytest.mark.asyncio
async def test_run_weekly_tail_risks_dry_run_writes_nothing():
    from tasks import tail_risk_task as task

    now = datetime(2026, 12, 27, 22, 0, tzinfo=UTC)
    db = MagicMock()
    report = task.WeeklyTailRiskReport(summary="Summary.", risks=[_sample_risk(i) for i in range(5)])
    with (
        patch.object(task, "fetch_weekly_inputs", return_value=(_newsletter_rows(), _wire_rows())),
        patch.object(task, "generate_tail_risks", new_callable=AsyncMock, return_value=report),
        patch.object(task, "add_memory") as mock_add,
    ):
        result = await task.run_weekly_tail_risks(now=now, db=db, dry_run=True)

    assert result["status"] == "dry-run"
    mock_add.assert_not_called()


def test_retrieve_context_labels_tail_risk_memories():
    from memory import store

    db = MagicMock()

    def fake_rpc(name, _params):
        response = MagicMock()
        if name == "match_memories":
            response.execute.return_value.data = [
                {
                    "content": "[TAIL RISK | week_of=2026-12-27] Cuba escalation",
                    "importance_score": 8,
                    "memory_type": "TAIL_RISK",
                }
            ]
        else:
            response.execute.return_value.data = []
        return response

    db.rpc.side_effect = fake_rpc
    with (
        patch.object(store, "get_embeddings_batch", return_value=[[0.1, 0.2]]),
        patch.object(store, "get_db_client", return_value=db),
    ):
        result = store.retrieve_context_batch(["geopolitical risk"], model_name="test-model", limit=3)

    assert result and "[TAIL RISK]" in result[0]
    assert "Cuba escalation" in result[0]


def test_retrieve_top_memories_labels_tail_risk():
    from memory import store

    db = MagicMock()
    (
        db.table.return_value.select.return_value.eq.return_value.gte.return_value.order.return_value.limit.return_value.execute.return_value
    ) = MagicMock(
        data=[
            {
                "content": "[TAIL RISK | week_of=2026-12-27] Cuba escalation",
                "importance_score": 8,
                "memory_type": "TAIL_RISK",
            }
        ]
    )
    with patch.object(store, "get_db_client", return_value=db):
        text = store.retrieve_top_memories()

    assert "[TAIL RISK]" in text


@pytest.mark.asyncio
async def test_fetch_weekly_inputs_propagates_wire_query_error():
    from tasks import tail_risk_task as task

    newsletter_table = MagicMock()
    newsletter_table.select.return_value.gte.return_value.lte.return_value.order.return_value.limit.return_value.execute.return_value = MagicMock(
        data=_newsletter_rows()
    )
    db = MagicMock()
    db.table.side_effect = [newsletter_table, RuntimeError("wire query failed")]
    with pytest.raises(RuntimeError, match="wire query failed"):
        task.fetch_weekly_inputs(db, end_time=datetime(2026, 12, 27, 22, 0, tzinfo=UTC))


@pytest.mark.asyncio
async def test_generation_failure_keeps_partial_week_rows():
    from tasks import tail_risk_task as task

    now = datetime(2026, 12, 27, 22, 0, tzinfo=UTC)
    db = MagicMock()
    memories_table = db.table.return_value
    memories_table.select.return_value.eq.return_value.gte.return_value.order.return_value.limit.return_value.execute.return_value = MagicMock(
        data=[{"id": "old-1", "metadata": {"week_of": "2026-12-27"}}]
    )
    with (
        patch.object(task, "fetch_weekly_inputs", return_value=(_newsletter_rows(), _wire_rows())),
        patch.object(task, "generate_tail_risks", new_callable=AsyncMock, side_effect=RuntimeError("llm down")),
        pytest.raises(RuntimeError, match="llm down"),
    ):
        await task.run_weekly_tail_risks(now=now, db=db)
    memories_table.delete.assert_not_called()


def test_add_memory_accepts_tail_risk_payload():
    from memory import store

    db = MagicMock()
    db.table.return_value.insert.return_value.execute.return_value = MagicMock(data=[{"id": "mem-tail"}])
    with (
        patch.object(store, "get_embedding", return_value=[0.1, 0.2]),
        patch.object(store, "get_db_client", return_value=db),
    ):
        memory_id = store.add_memory(
            "[TAIL RISK | week_of=2026-12-27] Cuba escalation",
            metadata={"source": "weekly_tail_risk", "week_of": "2026-12-27"},
            memory_type="TAIL_RISK",
            importance_score=8,
        )

    assert memory_id == "mem-tail"
    payload = db.table.return_value.insert.call_args.args[0]
    assert payload["memory_type"] == "TAIL_RISK"
    assert payload["metadata"]["week_of"] == "2026-12-27"
    assert payload["importance_score"] == 8


def test_retrieve_for_decision_labels_tail_risk():
    from memory import store

    def fake_rpc(name, _params):
        response = MagicMock()
        response.execute.return_value = MagicMock(
            data=(
                [{"content": "[TAIL RISK] Cuba escalation", "importance_score": 8, "memory_type": "TAIL_RISK"}]
                if name == "match_memories"
                else []
            )
        )
        return response

    db = MagicMock()
    db.rpc.side_effect = fake_rpc
    with (
        patch.object(store, "get_embedding", return_value=[0.1, 0.2]),
        patch.object(store, "get_db_client", return_value=db),
    ):
        text = store.retrieve_for_decision("SPY", "caribbean risk")

    assert "[TAIL RISK]" in text


def test_fetch_weekly_inputs_applies_filters_and_limits():
    from tasks import tail_risk_task as task

    db = MagicMock()
    newsletter_table = MagicMock()
    wire_table = MagicMock()
    db.table.side_effect = [newsletter_table, wire_table]
    newsletter_table.select.return_value.gte.return_value.lte.return_value.order.return_value.limit.return_value.execute.return_value = MagicMock(
        data=[]
    )
    (
        wire_table.select.return_value.eq.return_value.gte.return_value.lte.return_value
    ).order.return_value.limit.return_value.execute.return_value = MagicMock(data=[])

    end = datetime(2026, 12, 27, 22, 0, tzinfo=UTC)
    task.fetch_weekly_inputs(db, end_time=end)

    assert db.table.call_args_list[0].args == ("newsletter_snapshots",)
    assert db.table.call_args_list[1].args == ("intraday_market_news",)
    newsletter_table.select.assert_called_once_with("date,sender,subject,content")
    newsletter_table.select.return_value.gte.assert_called_once_with("date", (end - timedelta(days=7)).isoformat())
    newsletter_table.select.return_value.gte.return_value.lte.assert_called_once_with("date", end.isoformat())
    newsletter_table.select.return_value.gte.return_value.lte.return_value.order.assert_called_once_with(
        "date", desc=True
    )
    newsletter_table.select.return_value.gte.return_value.lte.return_value.order.return_value.limit.assert_called_once_with(
        200
    )
    wire_table.select.return_value.eq.assert_called_once_with("jev_choice", "MARKET_MOVING")
    wire_table.select.return_value.eq.return_value.gte.assert_called_once_with(
        "event_timestamp", (end - timedelta(days=7)).isoformat()
    )
    wire_table.select.return_value.eq.return_value.gte.return_value.lte.assert_called_once_with(
        "event_timestamp", end.isoformat()
    )
    wire_table.select.return_value.eq.return_value.gte.return_value.lte.return_value.order.return_value.limit.assert_called_once_with(
        80
    )


@pytest.mark.asyncio
async def test_tail_risk_command_registered():
    from cli.parser import build_parser
    from cli.router import DISPATCH_MAP
    from core.config import COMMAND_TAIL_RISK

    assert COMMAND_TAIL_RISK in DISPATCH_MAP
    args = build_parser().parse_args([COMMAND_TAIL_RISK, "--dry-run"])
    assert args.command == COMMAND_TAIL_RISK
    assert args.dry_run is True


def _sample_risk(index: int):
    from tasks.tail_risk_task import TailRisk

    return TailRisk(
        title=f"Risk {index}",
        probability_pct=35,
        horizon_days=30,
        market_impact="SPY down 2-4%; energy up",
        thesis="A causal chain from a stated fact to an equity impact.",
        triggers=["observable trigger one", "observable trigger two"],
        tickers=["SPY", "XOM"],
    )


def _newsletter_rows():
    return [
        {
            "date": "2026-12-27T10:00:00+00:00",
            "sender": "Morning Brew",
            "subject": "Week ahead",
            "content": "Cuba pressure builds; " + "x" * 100,
        }
    ]


def _wire_rows():
    return [
        {
            "event_timestamp": "2026-12-27T12:00:00+00:00",
            "source": "Alpaca Benzinga",
            "headline": "Pentagon sends troops to Guantanamo",
            "summary": "Military deployment raises regional risk.",
            "tickers": ["SPY"],
        }
    ]
