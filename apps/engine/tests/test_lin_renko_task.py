"""TDD Unit Tests for LIN Hyper-Focused Dedicated Flow."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from analysis.lin_agent import LinAgent, LinAgentContext
from analysis.renko import RenkoState
from execution.portfolio import Position
from tasks.lin_renko_task import execute_lin_trade_decision, run_lin_renko_flow


def test_renko_state_serialization():
    """Verify RenkoState serializes to dict and restores accurately."""
    state = RenkoState(
        trend_direction="BULLISH",
        last_brick_price=490.61,
        reversal_threshold=480.87,
        consecutive_bricks=2,
        brick_size=4.87,
    )
    data = {
        "trend_direction": state.trend_direction,
        "last_brick_price": state.last_brick_price,
        "reversal_threshold": state.reversal_threshold,
        "consecutive_bricks": state.consecutive_bricks,
        "brick_size": state.brick_size,
    }
    restored = RenkoState(**data)
    assert restored.trend_direction == "BULLISH"
    assert restored.last_brick_price == 490.61
    assert restored.reversal_threshold == 480.87
    assert restored.consecutive_bricks == 2
    assert restored.brick_size == 4.87


@pytest.mark.asyncio
async def test_lin_agent_specialized_fmp_tools():
    """Verify LinAgent can fetch LIN-specific financial metrics via FMP provider."""
    agent = LinAgent(model_name="deepseek-flash")

    mock_provider = MagicMock()
    mock_provider.get_analyst_estimates = AsyncMock(return_value=[{"estimatedRevenueAvg": 35000000000}])
    mock_provider.get_key_metrics = AsyncMock(return_value=[{"roic": 0.165, "freeCashFlowYield": 0.042}])
    mock_provider.get_earnings_history = AsyncMock(return_value=[{"epsSurprisePercent": 2.5}])

    metrics = await agent.fetch_lin_fundamentals(mock_provider)
    assert metrics["roic"] == 0.165
    assert metrics["freeCashFlowYield"] == 0.042
    assert metrics["estimated_revenue"] == 35000000000
    assert metrics["earnings_surprise_pct"] == 2.5


@pytest.mark.asyncio
async def test_lin_agent_query_llm_with_deepseek_and_tools():
    """Verify LinAgent queries DeepSeek with web_search enabled."""
    agent = LinAgent(model_name="deepseek-flash")
    state = RenkoState(
        trend_direction="BULLISH",
        last_brick_price=490.61,
        reversal_threshold=480.87,
        consecutive_bricks=2,
        brick_size=4.87,
    )
    context = LinAgentContext()

    mock_instructor_client = MagicMock()
    mock_raw_client = MagicMock()
    mock_instructor_client.client = mock_raw_client

    with (
        patch("analysis.lin_agent.get_deepseek_client", return_value=mock_instructor_client),
        patch("analysis.lin_agent.deepseek.run_tool_loop", new_callable=AsyncMock) as mock_loop,
    ):
        mock_response = MagicMock()
        mock_response.choices = [
            MagicMock(
                message=MagicMock(
                    content='{"decision": "BUY_LONG", "confidence": 0.92, "target_position_pct": 0.20, "reasoning": "Strong backlog"}'
                )
            )
        ]
        mock_raw_client.chat.completions.create = AsyncMock(return_value=mock_response)

        res = await agent.analyze(state, context)
        assert res["decision"] == "BUY_LONG"
        # `confidence` is no longer part of the contract: nothing consulted it, and a null value
        # crashed the flow. The model may still emit it; the parser drops it.
        assert "confidence" not in res
        assert res["target_position_pct"] == 0.20
        mock_loop.assert_awaited_once()


@pytest.mark.asyncio
async def test_execute_lin_trade_decision_buy():
    """Verify execute_lin_trade_decision executes BUY order for LIN."""
    mock_portfolio = AsyncMock()
    mock_portfolio.owner_id = "lin-renko-agent-deepseek-flash"
    mock_portfolio.cash_balance = 10000.0
    mock_portfolio.positions = {}
    mock_trade_id = uuid4()
    mock_portfolio.execute_trade = AsyncMock(return_value=mock_trade_id)

    decision = {
        "decision": "BUY_LONG",
        "confidence": 0.88,
        "target_position_pct": 0.20,
        "reasoning": "Renko continuation",
    }

    trade_id = await execute_lin_trade_decision(mock_portfolio, decision, current_price=500.0)

    assert trade_id == mock_trade_id
    # 20% of $10,000 = $2,000 / $500 = 4 shares
    mock_portfolio.execute_trade.assert_awaited_once_with(
        ticker="LIN",
        quantity=4,
        price=500.0,
        signal="BUY",
        skip_alpaca_mirror=True,
        reason="Renko continuation",
        reasoning_source="decision",
    )


@pytest.mark.asyncio
async def test_execute_lin_trade_decision_buy_idempotent_when_target_met():
    """Verify repeated BUY_LONG signals do not buy extra shares if target position is already held."""
    mock_portfolio = AsyncMock()
    mock_portfolio.owner_id = "lin-renko-agent-deepseek-flash"
    mock_portfolio.cash_balance = 8000.0
    mock_portfolio.positions = {"LIN": Position(ticker="LIN", quantity=4, average_cost_basis=500.0)}
    mock_portfolio.execute_trade = AsyncMock()

    decision = {
        "decision": "BUY_LONG",
        "confidence": 0.90,
        "target_position_pct": 0.20,
        "reasoning": "Continuing bullish trend",
    }

    # Total equity = $8,000 cash + (4 * $500) = $10,000.
    # Target 20% = $2,000 / $500 = 4 shares. Already hold 4 shares -> shares_to_buy = 0.
    trade_id = await execute_lin_trade_decision(mock_portfolio, decision, current_price=500.0)

    assert trade_id is None
    mock_portfolio.execute_trade.assert_not_called()


@pytest.mark.asyncio
async def test_execute_lin_trade_decision_buy_incremental_upsize():
    """Verify BUY_LONG with increased target_position_pct only buys the delta shares."""
    mock_portfolio = AsyncMock()
    mock_portfolio.owner_id = "lin-renko-agent-deepseek-flash"
    mock_portfolio.cash_balance = 8000.0
    mock_portfolio.positions = {"LIN": Position(ticker="LIN", quantity=4, average_cost_basis=500.0)}
    mock_trade_id = uuid4()
    mock_portfolio.execute_trade = AsyncMock(return_value=mock_trade_id)

    decision = {
        "decision": "BUY_LONG",
        "confidence": 0.95,
        "target_position_pct": 0.25,
        "reasoning": "Strong catalyst, increasing target allocation to 25%",
    }

    # Total equity = $8,000 cash + (4 * $500) = $10,000.
    # Target 25% = $2,500 / $500 = 5 shares. Already hold 4 shares -> shares_to_buy = 1.
    trade_id = await execute_lin_trade_decision(mock_portfolio, decision, current_price=500.0)

    assert trade_id == mock_trade_id
    mock_portfolio.execute_trade.assert_awaited_once_with(
        ticker="LIN",
        quantity=1,
        price=500.0,
        signal="BUY",
        skip_alpaca_mirror=True,
        reason="Strong catalyst, increasing target allocation to 25%",
        reasoning_source="decision",
    )


@pytest.mark.asyncio
async def test_execute_lin_trade_decision_sell():
    """Verify execute_lin_trade_decision executes SELL order when holding LIN."""
    mock_portfolio = AsyncMock()
    mock_portfolio.owner_id = "lin-renko-agent-deepseek-flash"
    mock_portfolio.cash_balance = 5000.0
    mock_portfolio.positions = {"LIN": Position(ticker="LIN", quantity=10, average_cost_basis=480.0)}
    mock_trade_id = uuid4()
    mock_portfolio.execute_trade = AsyncMock(return_value=mock_trade_id)

    decision = {
        "decision": "EXIT_LONG",
        "confidence": 0.85,
        "target_position_pct": 0.0,
        "reasoning": "2-brick downward reversal triggered",
    }

    trade_id = await execute_lin_trade_decision(mock_portfolio, decision, current_price=475.0)

    assert trade_id == mock_trade_id
    mock_portfolio.execute_trade.assert_awaited_once_with(
        ticker="LIN",
        quantity=10,
        price=475.0,
        signal="SELL",
        skip_alpaca_mirror=True,
        reason="2-brick downward reversal triggered",
        reasoning_source="decision",
    )


@pytest.mark.asyncio
async def test_execute_lin_trade_decision_strict_single_ticker_guard():
    """Verify execute_lin_trade_decision rejects non-LIN tickers."""
    mock_portfolio = AsyncMock()
    decision = {"decision": "BUY_LONG", "confidence": 0.9}

    with pytest.raises(ValueError, match="LIN only"):
        await execute_lin_trade_decision(mock_portfolio, decision, current_price=100.0, symbol="NVDA")


@pytest.mark.asyncio
async def test_execute_lin_trade_decision_fractional_target_tops_up():
    """A 15% target is 2.886 shares on the live book; it must round to 3, not floor to 2.

    Flooring made `int(2.886) - 2 == 0` read as "target already met" on every
    tick, which is how the lane sat at 2 shares from 2026-11-24 onward.
    """
    mock_portfolio = AsyncMock()
    mock_portfolio.owner_id = "lin-renko-agent-deepseek-flash"
    mock_portfolio.cash_balance = 8947.33
    mock_portfolio.positions = {"LIN": Position(ticker="LIN", quantity=2, average_cost_basis=515.03)}
    mock_trade_id = uuid4()
    mock_portfolio.execute_trade = AsyncMock(return_value=mock_trade_id)

    decision = {
        "decision": "BUY_LONG",
        "confidence": 0.75,
        "target_position_pct": 0.15,
        "reasoning": "Renko continuation",
    }

    # Equity = 8,947.33 + 2 * 518.99 = 9,985.31; 15% = 1,497.80 = 2.886 shares.
    trade_id = await execute_lin_trade_decision(mock_portfolio, decision, current_price=518.99)

    assert trade_id == mock_trade_id
    mock_portfolio.execute_trade.assert_awaited_once_with(
        ticker="LIN",
        quantity=1,
        price=518.99,
        signal="BUY",
        skip_alpaca_mirror=True,
        reason="Renko continuation",
        reasoning_source="decision",
    )


@pytest.mark.asyncio
async def test_execute_lin_trade_decision_fractional_target_trims():
    """A lower fractional target must sell the excess, not report "already met"."""
    mock_portfolio = AsyncMock()
    mock_portfolio.owner_id = "lin-renko-agent-deepseek-flash"
    mock_portfolio.cash_balance = 7428.00
    mock_portfolio.positions = {"LIN": Position(ticker="LIN", quantity=3, average_cost_basis=511.20)}
    mock_trade_id = uuid4()
    mock_portfolio.execute_trade = AsyncMock(return_value=mock_trade_id)

    decision = {
        "decision": "BUY_LONG",
        "confidence": 0.55,
        "target_position_pct": 0.10,
        "reasoning": "Trend weakening, cutting exposure",
    }

    # Equity = 7,428.00 + 3 * 518.99 = 8,984.97; 10% = 898.50 = 1.731 shares -> 2.
    trade_id = await execute_lin_trade_decision(mock_portfolio, decision, current_price=518.99)

    assert trade_id == mock_trade_id
    mock_portfolio.execute_trade.assert_awaited_once_with(
        ticker="LIN",
        quantity=1,
        price=518.99,
        signal="SELL",
        skip_alpaca_mirror=True,
        reason="Trend weakening, cutting exposure",
        reasoning_source="decision",
    )


@pytest.mark.asyncio
async def test_execute_lin_trade_decision_fractional_target_is_idempotent():
    """Once the rounded target is held, the same signal must not trade again."""
    mock_portfolio = AsyncMock()
    mock_portfolio.owner_id = "lin-renko-agent-deepseek-flash"
    mock_portfolio.cash_balance = 8428.34
    mock_portfolio.positions = {"LIN": Position(ticker="LIN", quantity=3, average_cost_basis=515.03)}
    mock_portfolio.execute_trade = AsyncMock()

    decision = {
        "decision": "BUY_LONG",
        "confidence": 0.80,
        "target_position_pct": 0.15,
        "reasoning": "Holding the line",
    }

    # Same equity as the top-up case, but 3 shares held: 2.886 rounds to 3, gap 0.
    trade_id = await execute_lin_trade_decision(mock_portfolio, decision, current_price=518.99)

    assert trade_id is None
    mock_portfolio.execute_trade.assert_not_called()


@pytest.mark.asyncio
async def test_execute_lin_trade_decision_zero_target_flattens():
    """BUY_LONG with a 0% target means flat; a negative target cannot invert the side."""
    for target_pct in (0.0, -0.10):
        mock_portfolio = AsyncMock()
        mock_portfolio.owner_id = "lin-renko-agent-deepseek-flash"
        mock_portfolio.cash_balance = 8947.33
        mock_portfolio.positions = {"LIN": Position(ticker="LIN", quantity=2, average_cost_basis=515.03)}
        mock_trade_id = uuid4()
        mock_portfolio.execute_trade = AsyncMock(return_value=mock_trade_id)

        decision = {
            "decision": "BUY_LONG",
            "confidence": 0.30,
            "target_position_pct": target_pct,
            "reasoning": "No conviction",
        }

        trade_id = await execute_lin_trade_decision(mock_portfolio, decision, current_price=518.99)

        assert trade_id == mock_trade_id, f"target {target_pct} should flatten"
        mock_portfolio.execute_trade.assert_awaited_once_with(
            ticker="LIN",
            quantity=2,
            price=518.99,
            signal="SELL",
            skip_alpaca_mirror=True,
            reason="No conviction",
            reasoning_source="decision",
        )


@pytest.mark.asyncio
async def test_execute_lin_trade_decision_never_breaches_the_equity_cap():
    """A 25% ask must land on the largest whole-share count that stays under the cap."""
    for price, expected_qty in ((518.99, 4), (700.0, 3)):
        mock_portfolio = AsyncMock()
        mock_portfolio.owner_id = "lin-renko-agent-deepseek-flash"
        mock_portfolio.cash_balance = 9985.31
        mock_portfolio.positions = {}
        mock_portfolio.execute_trade = AsyncMock(return_value=uuid4())

        decision = {
            "decision": "BUY_LONG",
            "confidence": 0.99,
            "target_position_pct": 0.25,
            "reasoning": "Maximum conviction",
        }

        # Nearest-share would say 5 @ 518.99 (26.0%) and 4 @ 700 (28.0%).
        await execute_lin_trade_decision(mock_portfolio, decision, current_price=price)

        kwargs = mock_portfolio.execute_trade.await_args.kwargs
        assert kwargs["quantity"] == expected_qty
        assert expected_qty * price <= 0.25 * 9985.31, f"{expected_qty} @ {price} breaches the cap"


@pytest.mark.asyncio
async def test_execute_lin_trade_decision_trim_never_exceeds_holding():
    """A 0% target on a flat book must not emit a zero or negative SELL."""
    mock_portfolio = AsyncMock()
    mock_portfolio.owner_id = "lin-renko-agent-deepseek-flash"
    mock_portfolio.cash_balance = 10000.0
    mock_portfolio.positions = {}
    mock_portfolio.execute_trade = AsyncMock()

    decision = {"decision": "BUY_LONG", "confidence": 0.1, "target_position_pct": 0.0}

    trade_id = await execute_lin_trade_decision(mock_portfolio, decision, current_price=518.99)

    assert trade_id is None
    mock_portfolio.execute_trade.assert_not_called()


@pytest.mark.asyncio
async def test_lin_renko_flow_execution_mocked():
    """Verify full LIN Renko dedicated flow runs and executes trade on isolated portfolio."""
    mock_sb = MagicMock()
    mock_portfolio = AsyncMock()
    mock_portfolio.owner_id = "lin-renko-agent-deepseek-flash"
    mock_portfolio.cash_balance = 10000.0
    mock_portfolio.positions = {}
    mock_portfolio.execute_trade = AsyncMock(return_value=uuid4())

    with (
        patch("execution.portfolio.get_db_client", return_value=mock_sb),
        patch("tasks.lin_renko_task.Portfolio", return_value=mock_portfolio),
        patch("tasks.lin_renko_task.FMPProvider") as mock_fmp_cls,
        patch("tasks.lin_renko_task.LinAgent") as mock_agent_cls,
    ):
        mock_fmp_inst = mock_fmp_cls.return_value
        mock_fmp_inst.get_history = AsyncMock(
            return_value=[
                {"fetched_at": "2026-08-01", "price": 485.0},
                {"fetched_at": "2026-08-05", "price": 490.61},
            ]
        )
        mock_fmp_inst.get_analyst_estimates = AsyncMock(return_value=[{"estimatedRevenueAvg": 35000000000}])
        mock_fmp_inst.get_key_metrics = AsyncMock(return_value=[{"roic": 0.165, "freeCashFlowYield": 0.042}])
        mock_fmp_inst.get_earnings_history = AsyncMock(return_value=[{"epsSurprisePercent": 2.5}])

        mock_agent_inst = mock_agent_cls.return_value
        mock_agent_inst.model_name = "deepseek-flash"
        mock_agent_inst.fetch_lin_fundamentals = AsyncMock(return_value={"roic": 0.165})
        mock_agent_inst.analyze = AsyncMock(
            return_value={
                "decision": "BUY_LONG",
                "confidence": 0.90,
                "target_position_pct": 0.20,
                "reasoning": "Breakout confirmed",
            }
        )

        result = await run_lin_renko_flow()
        assert result["symbol"] == "LIN"
        assert result["portfolio_owner"] == "lin-renko-agent-deepseek-flash"
        assert "decision" in result
        assert result["trade_executed"] is True


def test_reachable_targets_are_whole_shares_under_the_cap():
    """The grid is one rung per whole share, 0% through the 25% cap."""
    agent = LinAgent(model_name="deepseek-flash")
    context = LinAgentContext(equity=9985.31, price=518.99)

    targets = agent.reachable_targets(context)

    # 0.25 * 9,985.31 / 518.99 = 4.81, so 4 shares is the largest count under the cap.
    assert len(targets) == 5
    assert targets[0] == 0.0
    assert all(t * 9985.31 <= 0.25 * 9985.31 for t in targets)
    assert targets[-1] == pytest.approx(4 * 518.99 / 9985.31)


def test_prompt_offers_only_reachable_weights():
    """The prompt must list the rungs the book can hold, not a continuous 0-25%."""
    agent = LinAgent(model_name="deepseek-flash")
    state = RenkoState(
        trend_direction="BULLISH",
        last_brick_price=518.99,
        reversal_threshold=505.0,
        consecutive_bricks=2,
        brick_size=4.87,
    )

    prompt = agent.build_prompt(state, LinAgentContext(equity=9985.31, price=518.99))

    assert "20.8%" in prompt and "0.208" in prompt
    assert "26.0%" not in prompt  # above the cap, so not offered
    assert "0.0 to 0.25" not in prompt
    assert "Anything between rungs rounds to the nearer one" in prompt


def test_prompt_falls_back_without_book_context():
    """A caller that passes no book still gets a usable prompt, not a crash."""
    agent = LinAgent(model_name="deepseek-flash")
    state = RenkoState(
        trend_direction="BEARISH",
        last_brick_price=490.0,
        reversal_threshold=500.0,
        consecutive_bricks=1,
        brick_size=4.87,
    )

    prompt = agent.build_prompt(state, LinAgentContext())

    assert "0.0 to 0.25" in prompt
    assert "reachable weights" not in prompt


class _Recorder:
    """A portfolio stand-in that records what the executor asks for, never reaching a venue."""

    def __init__(self, cash: float, held: int, price: float) -> None:
        self.cash_balance = cash
        self.positions = {"LIN": SimpleNamespace(quantity=held, average_cost_basis=price)} if held else {}
        self.orders: list[dict] = []

    async def execute_trade(self, **kwargs):
        self.orders.append(kwargs)
        return uuid4()


@pytest.mark.asyncio
async def test_rung_matches_executor():
    """Each weight the prompt offers must produce the share move that weight implies.

    With 8 shares of a $9,000 book (44.4%) the grid tops out at 4 shares (22.2%), so answering at
    the top rung has to trim 4 shares — otherwise the prompt promises a rung the executor cannot honour.
    """
    agent = LinAgent(model_name="deepseek-flash")
    context = LinAgentContext(equity=9_000.0, price=500.0, held_qty=8)
    rungs = agent.reachable_targets(context)

    assert rungs, "a held book must still expose rungs"
    assert max(rungs) <= 0.25

    for rung in rungs:
        recorder = _Recorder(cash=5_000.0, held=8, price=500.0)
        await execute_lin_trade_decision(
            portfolio=recorder,
            decision={"decision": "BUY_LONG", "target_position_pct": rung},
            current_price=500.0,
        )
        expected_shares = round(rung * 9_000.0 / 500.0)
        expected_gap = expected_shares - 8
        got = [(o.get("signal"), o.get("quantity")) for o in recorder.orders]
        if expected_gap == 0:
            assert got == []
        elif expected_gap > 0:
            assert got == [("BUY", expected_gap)]
        else:
            assert got == [("SELL", -expected_gap)]


@pytest.mark.asyncio
async def test_confidence_absent_or_invalid_does_not_change_the_decision():
    """A missing, null or garbled `confidence` must not crash the lane or move the order."""
    baseline = _Recorder(cash=5_000.0, held=0, price=500.0)
    await execute_lin_trade_decision(
        portfolio=baseline,
        decision={"decision": "BUY_LONG", "target_position_pct": 0.15, "confidence": 0.62},
        current_price=500.0,
    )

    for variant in (
        {"decision": "BUY_LONG", "target_position_pct": 0.15},
        {"decision": "BUY_LONG", "target_position_pct": 0.15, "confidence": None},
        {"decision": "BUY_LONG", "target_position_pct": 0.15, "confidence": "high"},
    ):
        recorder = _Recorder(cash=5_000.0, held=0, price=500.0)
        await execute_lin_trade_decision(portfolio=recorder, decision=variant, current_price=500.0)
        assert [(o.get("signal"), o.get("quantity")) for o in recorder.orders] == [
            (o.get("signal"), o.get("quantity")) for o in baseline.orders
        ]


def test_context_helper_carries_the_holding():
    """The flow must hand the agent the holding it already computes (wiring, not the constructor)."""
    from tasks.lin_renko_task import _build_lin_context

    portfolio = _Recorder(cash=5_000.0, held=8, price=500.0)
    context = _build_lin_context(portfolio, current_price=500.0, lin_metrics={"roic": 0.15})

    assert context.held_qty == 8
    assert context.equity == pytest.approx(5_000.0 + 8 * 500.0)
    assert context.price == 500.0


def test_context_helper_logs_the_holding_and_rungs(caplog):
    """One INFO line is the only production observable the prompt change has."""
    import logging

    from tasks.lin_renko_task import _build_lin_context

    portfolio = _Recorder(cash=5_000.0, held=8, price=500.0)
    with caplog.at_level(logging.INFO, logger="engine"):
        context = _build_lin_context(portfolio, current_price=500.0, lin_metrics={})

    line = " ".join(caplog.messages).lower()
    assert "held 8" in line
    assert "44.4%" in line
    assert context.held_qty == 8
