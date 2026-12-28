"""Unit tests for the decomposed CLI parser and subcommand routers."""

import argparse
from unittest.mock import AsyncMock, patch

import pytest

from cli.audit import handle_audit, handle_audit_alpaca, handle_audit_portfolios, handle_audit_trust, handle_cleanup
from cli.autoresearch import (
    handle_autoresearch,
    handle_backtest_daily_autoresearch,
    handle_bootstrap_autoresearch,
    handle_daily_autoresearch,
    handle_live_trader_autoresearch,
)
from cli.ingest import (
    handle_calendar,
    handle_cause_and_effect,
    handle_government,
    handle_ingest,
    handle_lin_renko,
    handle_post_analysis,
    handle_weekend_ingest,
)
from cli.parser import build_parser
from cli.predictions import (
    handle_daily_postmortem,
    handle_daily_predictor,
    handle_evaluate_daily_predictions,
    handle_gainers_postmortem,
    handle_generate_newsletter,
    handle_historical_analog,
    handle_research_company,
    handle_seed_daily_predictor,
)
from cli.router import dispatch, run_cli
from cli.trading import (
    handle_daily_trade,
    handle_frontier_tech,
    handle_future_forces,
    handle_sector_trade,
)
from execution.daily_session_orders import SPY_LANE, TLT_LANE


def test_parser_defaults_and_choices():
    """Verify parser registers expected arguments with correct defaults."""
    parser = build_parser()
    args = parser.parse_args(["ingest"])
    assert args.command == "ingest"
    assert args.force is False
    assert args.dry_run is False
    assert args.ticker == "SPY"
    assert args.model == "MiniMax-M3.1-Flash"
    assert args.days == 7


def test_parser_custom_flags():
    """Verify parser correctly reads custom CLI flags."""
    parser = build_parser()
    args = parser.parse_args(
        [
            "gainers-postmortem",
            "--timeframe",
            "weekly",
            "--limit",
            "5",
            "--no-save-memory",
        ]
    )
    assert args.command == "gainers-postmortem"
    assert args.timeframe == "weekly"
    assert args.limit == 5
    assert args.no_save_memory is True


def test_dispatch_unknown_command_raises():
    """Verify dispatch raises ValueError for unrecognized commands."""
    args = argparse.Namespace(command="unknown-cmd")
    with pytest.raises(ValueError, match="Unknown command: unknown-cmd"):
        dispatch(args)


def test_handle_ingest_dispatches():
    """Verify handle_ingest invokes run_ingest with arguments."""
    with patch("cli.ingest.run_ingest", new_callable=AsyncMock) as mock_ingest:
        args = argparse.Namespace(force=True, dry_run=True)
        handle_ingest(args)
        mock_ingest.assert_awaited_once_with(force=True, dry_run=True)


def test_handle_weekend_ingest_dispatches():
    """Verify handle_weekend_ingest invokes run_weekend_ingest."""
    with patch("cli.ingest.run_weekend_ingest", new_callable=AsyncMock) as mock_run:
        args = argparse.Namespace()
        handle_weekend_ingest(args)
        mock_run.assert_awaited_once()


def test_handle_post_analysis_dispatches():
    """Verify handle_post_analysis invokes run_post_analysis."""
    with patch("cli.ingest.run_post_analysis", new_callable=AsyncMock) as mock_run:
        args = argparse.Namespace()
        handle_post_analysis(args)
        mock_run.assert_awaited_once()


def test_handle_government_dispatches():
    """Verify handle_government invokes run_government_pipeline."""
    with patch("cli.ingest.run_government_pipeline", new_callable=AsyncMock) as mock_run:
        args = argparse.Namespace()
        handle_government(args)
        mock_run.assert_awaited_once()


def test_handle_calendar_dispatches():
    """Verify handle_calendar invokes run_calendar_pipeline and catalyst radar."""
    with (
        patch("cli.ingest.run_calendar_pipeline", new_callable=AsyncMock) as mock_cal,
        patch("analysis.catalyst_radar.compute_and_store_catalyst_radar") as mock_radar,
    ):
        args = argparse.Namespace()
        handle_calendar(args)
        mock_cal.assert_awaited_once()
        mock_radar.assert_called_once()


def test_handle_cause_and_effect_dispatches():
    """Verify handle_cause_and_effect invokes run_cause_and_effect."""
    with patch("cli.ingest.run_cause_and_effect", new_callable=AsyncMock) as mock_run:
        args = argparse.Namespace()
        handle_cause_and_effect(args)
        mock_run.assert_awaited_once()


def test_handle_lin_renko_dispatches():
    """Verify handle_lin_renko invokes run_lin_renko_flow."""
    with patch("cli.ingest.run_lin_renko_flow", new_callable=AsyncMock) as mock_run:
        args = argparse.Namespace()
        handle_lin_renko(args)
        mock_run.assert_awaited_once()


def test_handle_daily_predictor_dispatches():
    """Verify handle_daily_predictor invokes run_daily_prediction."""
    with patch("tasks.daily_predictor.run_daily_prediction", new_callable=AsyncMock) as mock_run:
        args = argparse.Namespace(ticker="QQQ", force=True)
        handle_daily_predictor(args)
        mock_run.assert_awaited_once_with(ticker="QQQ", force=True)


def test_handle_daily_predictor_dispatches_tlt():
    """Verify handle_daily_predictor invokes run_daily_bond_prediction when ticker is TLT."""
    with patch("tasks.bond_predictor.run_daily_bond_prediction", new_callable=AsyncMock) as mock_run:
        args = argparse.Namespace(ticker="TLT", force=True)
        handle_daily_predictor(args)
        mock_run.assert_awaited_once_with(ticker="TLT", force=True)


def test_handle_evaluate_daily_predictions_dispatches():
    """Verify handle_evaluate_daily_predictions invokes evaluate_daily_predictions."""
    with patch("tasks.evaluate_daily_predictions.evaluate_daily_predictions", new_callable=AsyncMock) as mock_run:
        args = argparse.Namespace(target_date="2026-09-01", force=True)
        handle_evaluate_daily_predictions(args)
        mock_run.assert_awaited_once_with(target_date="2026-09-01", force_recalc=True)


def test_handle_seed_daily_predictor_dispatches():
    """Verify handle_seed_daily_predictor invokes seed_daily_predictor_prompt."""
    with patch("tasks.daily_predictor.seed_daily_predictor_prompt", new_callable=AsyncMock) as mock_run:
        args = argparse.Namespace()
        handle_seed_daily_predictor(args)
        mock_run.assert_awaited_once()


def test_handle_daily_postmortem_dispatches():
    """Verify handle_daily_postmortem invokes run_daily_postmortem."""
    with patch("analysis.daily_postmortem.run_daily_postmortem", new_callable=AsyncMock) as mock_run:
        args = argparse.Namespace(target_date="2026-09-24", force=True)
        handle_daily_postmortem(args)
        mock_run.assert_awaited_once_with(target_date="2026-09-24", force=True)


def test_handle_gainers_postmortem_dispatches():
    """Verify handle_gainers_postmortem invokes run_gainers_postmortem."""
    with patch("analysis.gainers_postmortem.run_gainers_postmortem", new_callable=AsyncMock) as mock_run:
        args = argparse.Namespace(timeframe="weekly", limit=2, no_save_memory=True)
        handle_gainers_postmortem(args)
        mock_run.assert_awaited_once_with(timeframe="weekly", limit=2, save_memory=False)


def test_handle_historical_analog_dispatches():
    """Verify handle_historical_analog invokes research_historical_market_analog."""
    with (
        patch(
            "analysis.historical_analogs.research_historical_market_analog",
            new_callable=AsyncMock,
            return_value="Analog Report",
        ) as mock_run,
        patch("builtins.print") as mock_print,
    ):
        args = argparse.Namespace(situation="Inflation shock", assets="TLT,GLD", horizon="1m")
        handle_historical_analog(args)
        mock_run.assert_awaited_once_with(
            situation="Inflation shock",
            focus_assets=["TLT", "GLD"],
            horizon="1m",
        )
        mock_print.assert_called_with("Analog Report")


def test_handle_generate_newsletter_dispatches():
    """Verify handle_generate_newsletter invokes generate_daily_newsletter."""
    with patch("tasks.newsletter_generator.generate_daily_newsletter", new_callable=AsyncMock) as mock_run:
        args = argparse.Namespace(session="close")
        handle_generate_newsletter(args)
        mock_run.assert_awaited_once_with(session="close", target_date=None, dispatch_research=False)


def test_handle_research_company_dispatches():
    """Verify handle_research_company invokes research_single_target."""
    with patch("tasks.research_newsletter_tickers.research_single_target", new_callable=AsyncMock) as mock_run:
        mock_run.return_value = {"verdict": "bullish", "conviction_score": 90}
        args = argparse.Namespace(
            ticker="NVDA", name="NVIDIA Corp", sector="Semiconductors", force=True, from_newsletter=False
        )
        handle_research_company(args)
        mock_run.assert_awaited_once()


def test_handle_research_company_from_newsletter_dispatches():
    """Verify handle_research_company invokes research_latest_newsletter when from_newsletter is True."""
    with patch("tasks.research_newsletter_tickers.research_latest_newsletter", new_callable=AsyncMock) as mock_run:
        mock_run.return_value = [{"ticker": "NVDA", "verdict": "bullish"}]
        args = argparse.Namespace(from_newsletter=True, session="close", target_date="2026-11-10", force=True)
        handle_research_company(args)
        mock_run.assert_awaited_once_with(session="close", target_date="2026-11-10", force_refresh=True)


def test_handle_sector_trade_dispatches():
    """Verify handle_sector_trade invokes run_sector_trade."""
    with patch("execution.sector_trading.run_sector_trade", new_callable=AsyncMock) as mock_run:
        args = argparse.Namespace(action="entry", target_date="2026-09-01", dry_run=True)
        handle_sector_trade(args)
        mock_run.assert_awaited_once_with(action="entry", target_date_str="2026-09-01", dry_run=True)


def test_handle_daily_trade_actions_dispatches():
    """Verify handle_daily_trade routes SPY to the 09:31/15:57 session lane."""
    with (
        patch("execution.daily_session_orders.execute_daily_session_entry", new_callable=AsyncMock) as mock_entry,
        patch("execution.daily_session_orders.execute_daily_session_exit", new_callable=AsyncMock) as mock_exit,
    ):
        handle_daily_trade(argparse.Namespace(action="entry", target_date=None, dry_run=False))
        mock_entry.assert_awaited_once_with(dry_run=False, lane=SPY_LANE)

        handle_daily_trade(argparse.Namespace(action="exit", target_date=None, dry_run=False))
        mock_exit.assert_awaited_once_with(dry_run=False, lane=SPY_LANE)


def test_handle_daily_trade_tlt_dispatches_to_its_lane():
    """TLT runs through the same session lane, not a bond-specific code path."""
    with (
        patch("execution.daily_session_orders.execute_daily_session_entry", new_callable=AsyncMock) as mock_entry,
        patch("execution.daily_session_orders.execute_daily_session_exit", new_callable=AsyncMock) as mock_exit,
    ):
        handle_daily_trade(argparse.Namespace(action="entry", target_date=None, dry_run=False, ticker="TLT"))
        mock_entry.assert_awaited_once_with(dry_run=False, lane=TLT_LANE)

        handle_daily_trade(argparse.Namespace(action="exit", target_date=None, dry_run=False, ticker="TLT"))
        mock_exit.assert_awaited_once_with(dry_run=False, lane=TLT_LANE)


def test_handle_daily_trade_refuses_a_target_date():
    """Neither lane can replay a past session, so --target-date must not trade today."""
    with (
        patch("execution.daily_session_orders.execute_daily_session_entry", new_callable=AsyncMock) as mock_entry,
        patch("execution.daily_session_orders.execute_daily_session_exit", new_callable=AsyncMock) as mock_exit,
    ):
        handle_daily_trade(argparse.Namespace(action="entry", target_date="2026-10-07", dry_run=False, ticker="TLT"))
        handle_daily_trade(argparse.Namespace(action="exit", target_date="2026-10-07", dry_run=False, ticker="SPY"))
        mock_entry.assert_not_awaited()
        mock_exit.assert_not_awaited()


def test_handle_frontier_tech_dispatches():
    """Verify handle_frontier_tech invokes run_frontier_tech_task."""
    with patch("tasks.frontier_tech_task.run_frontier_tech_task", new_callable=AsyncMock) as mock_run:
        args = argparse.Namespace(mode="auto", dry_run=True, target_weight=0.05)
        handle_frontier_tech(args)
        mock_run.assert_awaited_once_with(mode="auto", dry_run=True, target_weight=0.05)


def test_handle_future_forces_dispatches():
    """Verify handle_future_forces invokes run_future_forces_task."""
    with patch("tasks.future_forces_task.run_future_forces_task", new_callable=AsyncMock) as mock_run:
        args = argparse.Namespace(mode="sentinel", dry_run=True, force_market=True, target_weight=0.04)
        handle_future_forces(args)
        mock_run.assert_awaited_once_with(
            mode="sentinel",
            dry_run=True,
            force_market=True,
            target_weight=0.04,
        )


def test_handle_autoresearch_dispatches():
    """Verify handle_autoresearch invokes run or run_all based on track_id."""
    with (
        patch("autoresearch.runner.run_all", new_callable=AsyncMock) as mock_run_all,
        patch("autoresearch.runner.run", new_callable=AsyncMock) as mock_run,
    ):
        handle_autoresearch(argparse.Namespace(track_id="all", dry_run=True, cold_start=True))
        mock_run_all.assert_awaited_once_with(dry_run=True, cold_start=True)

        handle_autoresearch(argparse.Namespace(track_id="track_a", dry_run=False, cold_start=False))
        mock_run.assert_awaited_once_with(dry_run=False, track_id="track_a", cold_start=None)


def test_handle_bootstrap_autoresearch_dispatches():
    """Verify handle_bootstrap_autoresearch invokes bootstrap."""
    with patch("autoresearch.bootstrap.bootstrap", new_callable=AsyncMock) as mock_boot:
        args = argparse.Namespace()
        handle_bootstrap_autoresearch(args)
        mock_boot.assert_awaited_once()


def test_handle_daily_autoresearch_dispatches():
    """Verify handle_daily_autoresearch invokes the daily and bond autoresearch loops."""
    with (
        patch("tasks.daily_autoresearch.run_daily_autoresearch", new_callable=AsyncMock) as mock_run,
        patch("tasks.bond_autoresearch.run_bond_autoresearch", new_callable=AsyncMock) as mock_bond,
    ):
        args = argparse.Namespace(dry_run=True, cold_start=True)
        handle_daily_autoresearch(args)
        mock_run.assert_awaited_once_with(dry_run=True, cold_start=True)
        mock_bond.assert_awaited_once_with(dry_run=True, cold_start=True)


def test_handle_backtest_daily_autoresearch_dispatches():
    """Verify handle_backtest_daily_autoresearch invokes run_backtest_daily_autoresearch."""
    with patch("tasks.backtest_daily_autoresearch.run_backtest_daily_autoresearch", new_callable=AsyncMock) as mock_run:
        args = argparse.Namespace(start_date="2026-05-01", weeks=2)
        handle_backtest_daily_autoresearch(args)
        mock_run.assert_awaited_once_with(start_date_str="2026-05-01", weeks=2)


def test_handle_live_trader_autoresearch_dispatches():
    """Verify parser accepts live-trader-autoresearch --mode auto/weekly/health_check and dispatches cleanly."""
    parser = build_parser()
    for mode in ("weekly", "health_check"):
        parsed = parser.parse_args(
            ["live-trader-autoresearch", "--mode", mode, "--track-id", "live-btc-jev", "--dry-run", "--force"]
        )
        with patch(
            "autoresearch.live_trader_autoresearch.run_all_live_trader_autoresearch",
            new_callable=AsyncMock,
            return_value={"live-btc-jev": {"action": "kept", "reason": "within_bounds"}},
        ) as mock_run:
            handle_live_trader_autoresearch(parsed)
            mock_run.assert_awaited_once_with(
                mode=mode,
                track_id="live-btc-jev",
                dry_run=True,
                force=True,
                cold_start=None,
            )

    bad_mode = argparse.Namespace(mode="rebalance", track_id="all", dry_run=True, force=False, cold_start=False)
    with pytest.raises(ValueError, match="Invalid mode 'rebalance'"):
        handle_live_trader_autoresearch(bad_mode)


def test_handle_audit_dispatches():
    """Verify handle_audit configures analyzer and invokes run_audit."""
    with (
        patch("core.audit.runner.configure") as mock_cfg_audit,
        patch("core.audit.analyzer.configure") as mock_cfg_analyzer,
        patch("core.audit.run_audit", new_callable=AsyncMock) as mock_run,
    ):
        args = argparse.Namespace(dry_run=True)
        handle_audit(args)
        mock_cfg_audit.assert_called_once()
        mock_cfg_analyzer.assert_called_once()
        mock_run.assert_awaited_once_with(dry_run=True)


def test_handle_audit_alpaca_dispatches():
    """Verify handle_audit_alpaca invokes run_alpaca_audit."""
    with patch("audit.alpaca_audit.run_alpaca_audit", new_callable=AsyncMock) as mock_run:
        args = argparse.Namespace(model="GPT-4o", days=14, json=True)
        handle_audit_alpaca(args)
        mock_run.assert_awaited_once_with(model_name="GPT-4o", days=14, json_output=True)


def test_handle_audit_portfolios_dispatches():
    """Verify handle_audit_portfolios invokes run_portfolio_auditor_cli."""
    with patch("audit.portfolio_auditor.run_portfolio_auditor_cli", new_callable=AsyncMock) as mock_run:
        args = argparse.Namespace(target_date="2026-09-01", lookback_days=10)
        handle_audit_portfolios(args)
        mock_run.assert_awaited_once_with(target_date="2026-09-01", lookback_days=10)


def test_handle_audit_trust_dispatches():
    """Verify handle_audit_trust invokes run_strategy_trust_audit."""
    with patch("audit.strategy_trust.run_strategy_trust_audit") as mock_run:
        args = argparse.Namespace()
        handle_audit_trust(args)
        mock_run.assert_called_once_with()


def test_handle_audit_trust_backfill_days_dispatches():
    """Verify handle_audit_trust dispatches backfill_trust_history when --backfill-days > 0."""
    with (
        patch("audit.strategy_trust.run_strategy_trust_audit") as mock_run,
        patch("audit.strategy_trust.backfill_trust_history") as mock_backfill,
    ):
        args = argparse.Namespace(backfill_days=90)
        handle_audit_trust(args)
        mock_run.assert_called_once_with()
        mock_backfill.assert_called_once_with(days=90)


def test_handle_cleanup_dispatches():
    """Verify handle_cleanup invokes run_cleanup."""
    with patch("core.cleanup.run_cleanup", new_callable=AsyncMock) as mock_run:
        args = argparse.Namespace()
        handle_cleanup(args)
        mock_run.assert_awaited_once()


def test_run_cli_entry_point():
    """Verify run_cli parses provided arg list and dispatches."""
    with patch("cli.ingest.run_weekend_ingest", new_callable=AsyncMock) as mock_run:
        run_cli(["weekend-ingest"])
        mock_run.assert_awaited_once()


def test_parser_accepts_picks_trade():
    """picks-trade is a first-class CLI command."""
    parser = build_parser()
    args = parser.parse_args(["picks-trade", "--action", "status", "--dry-run"])
    assert args.command == "picks-trade"
    assert args.action == "status"
    assert args.dry_run is True


def test_picks_trade_exits_non_zero_when_a_lane_is_blocked(monkeypatch):
    """A blocked lane must not report success to the scheduler or a manual run."""
    import pytest as _pytest

    from cli.trading import handle_picks_trade

    async def _blocked(*_args, **_kwargs):
        return {"status": "success", "settlement_blocked": ["sys-picks-consensus"], "skipped": {}}

    monkeypatch.setattr("execution.stock_picks_trading.run_picks_trade", _blocked)
    args = argparse.Namespace(action="entry", target_date=None, dry_run=False)
    with _pytest.raises(SystemExit):
        handle_picks_trade(args)


def test_handle_picks_trade_dispatches():
    """handle_picks_trade forwards action, date, and dry-run to the runner."""
    from cli.trading import handle_picks_trade

    with patch("execution.stock_picks_trading.run_picks_trade", new_callable=AsyncMock) as mock_run:
        handle_picks_trade(argparse.Namespace(action="exit", target_date="2026-11-19", dry_run=True))
        mock_run.assert_awaited_once_with(action="exit", target_date="2026-11-19", dry_run=True)


def test_handle_daily_trade_refuses_a_spy_replay_date():
    """The session lane trades its own window; a silent date mismatch looks like success."""
    with patch("execution.daily_session_orders.execute_daily_session_entry", new_callable=AsyncMock) as mock_entry:
        handle_daily_trade(argparse.Namespace(action="entry", target_date="2026-12-03", dry_run=False))
        handle_daily_trade(argparse.Namespace(action="exit", target_date="2026-12-03", dry_run=False))

    mock_entry.assert_not_awaited()


def test_parser_and_dispatch_etoro_commands():
    """Verify eToro CLI subcommands parse cleanly and dispatch to handlers."""
    parser = build_parser()
    assert parser.parse_args(["etoro-status"]).command == "etoro-status"
    assert parser.parse_args(["etoro-smoke"]).command == "etoro-smoke"
    sync_args = parser.parse_args(["etoro-sync-initial", "--owner", "gemini-flash-lite", "--confirm"])
    assert sync_args.command == "etoro-sync-initial"
    assert sync_args.owner == "gemini-flash-lite"
    assert sync_args.confirm is True

    with patch("cli.etoro.build_etoro_client") as mock_build, patch("cli.etoro.run_demo_smoke") as mock_smoke:
        fake_client = mock_build.return_value
        fake_client.__enter__.return_value = fake_client
        mock_smoke.return_value = {
            "mode": "demo",
            "legs": [
                {"label": "AAPL_LONG", "status": "FILLED", "close_order_id": 1},
                {"label": "SPY_SHORT_PROXY_SH", "status": "FILLED", "close_order_id": 2},
            ],
        }
        run_cli(["etoro-smoke"])
        mock_build.assert_called_once_with(mode="demo")
        mock_smoke.assert_called_once_with(fake_client)


def test_swarm_phase2_cli_commands_dispatch():
    with (
        patch("cli.swarm.run_swarm_live_once", new_callable=AsyncMock, return_value=[]) as mock_live,
        patch("cli.swarm.run_swarm_predictions", new_callable=AsyncMock, return_value=[]) as mock_pred,
        patch("cli.swarm.run_swarm_predictor_entry", new_callable=AsyncMock, return_value=[]) as mock_entry,
        patch("cli.swarm.run_swarm_predictor_exit", new_callable=AsyncMock, return_value=[]) as mock_exit,
    ):
        run_cli(["swarm-live", "--dry-run", "--once", "--swarm-lane", "live_btc"])
        mock_live.assert_awaited_once_with(lane_filter="live_btc", dry_run=True, force_open=False)

        run_cli(["swarm-predict", "--dry-run", "--include-weekly"])
        mock_pred.assert_awaited_once_with(
            include_weekly=True, owner_filter=None, dry_run=True, force=False, max_concurrency=4
        )

        run_cli(["swarm-predict-entry", "--dry-run"])
        mock_entry.assert_awaited_once_with(dry_run=True, force=False)

        run_cli(["swarm-predict-exit", "--dry-run", "--include-weekly"])
        mock_exit.assert_awaited_once_with(include_weekly=True, dry_run=True, force=False)
