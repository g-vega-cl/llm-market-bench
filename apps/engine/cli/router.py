"""Command dispatcher routing CLI subcommands to domain handlers."""

import argparse
from collections.abc import Callable

from cli.audit import (
    handle_audit,
    handle_audit_alpaca,
    handle_audit_portfolios,
    handle_audit_trust,
    handle_cleanup,
    handle_model_epoch,
)
from cli.autoresearch import (
    handle_autoresearch,
    handle_backtest_daily_autoresearch,
    handle_bootstrap_autoresearch,
    handle_daily_autoresearch,
    handle_live_trader_autoresearch,
    handle_stock_picker_autoresearch,
)
from cli.etoro import handle_etoro_smoke, handle_etoro_status, handle_etoro_sync_initial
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
    handle_earnings_predictor,
    handle_evaluate_daily_predictions,
    handle_evaluate_earnings_predictions,
    handle_evaluate_stock_picks,
    handle_gainers_postmortem,
    handle_generate_newsletter,
    handle_historical_analog,
    handle_research_company,
    handle_seed_daily_predictor,
    handle_stock_picker,
)
from cli.recap import COMMAND_DAILY_RECAP, handle_daily_recap
from cli.swarm import (
    COMMAND_SWARM_LIVE,
    COMMAND_SWARM_PREDICT,
    COMMAND_SWARM_PREDICT_ENTRY,
    COMMAND_SWARM_PREDICT_EXIT,
    handle_swarm_autoresearch,
    handle_swarm_daily,
    handle_swarm_live,
    handle_swarm_predict,
    handle_swarm_predict_entry,
    handle_swarm_predict_exit,
    handle_swarm_trust,
)
from cli.trading import (
    handle_allocation_books,
    handle_daily_trade,
    handle_frontier_tech,
    handle_future_forces,
    handle_picks_trade,
    handle_sector_trade,
    handle_tail_risk,
)
from core.config import (
    COMMAND_ALLOCATION_BOOKS,
    COMMAND_AUDIT,
    COMMAND_AUDIT_ALPACA,
    COMMAND_AUDIT_PORTFOLIOS,
    COMMAND_AUDIT_TRUST,
    COMMAND_AUTORESEARCH,
    COMMAND_BACKTEST_DAILY_AUTORESEARCH,
    COMMAND_BOOTSTRAP_AUTORESEARCH,
    COMMAND_CALENDAR,
    COMMAND_CAUSE_AND_EFFECT,
    COMMAND_CLEANUP,
    COMMAND_DAILY_AUTORESEARCH,
    COMMAND_DAILY_POSTMORTEM,
    COMMAND_DAILY_PREDICTOR,
    COMMAND_DAILY_TRADE,
    COMMAND_EARNINGS_PREDICTOR,
    COMMAND_ETORO_SMOKE,
    COMMAND_ETORO_STATUS,
    COMMAND_ETORO_SYNC_INITIAL,
    COMMAND_EVALUATE_DAILY_PREDICTIONS,
    COMMAND_EVALUATE_EARNINGS_PREDICTIONS,
    COMMAND_EVALUATE_STOCK_PICKS,
    COMMAND_FRONTIER_TECH,
    COMMAND_FUTURE_FORCES,
    COMMAND_GAINERS_POSTMORTEM,
    COMMAND_GENERATE_NEWSLETTER,
    COMMAND_GOVERNMENT,
    COMMAND_HISTORICAL_ANALOG,
    COMMAND_INGEST,
    COMMAND_LIN_RENKO,
    COMMAND_LIVE_TRADER_AUTORESEARCH,
    COMMAND_MODEL_EPOCH,
    COMMAND_PICKS_TRADE,
    COMMAND_POST_ANALYSIS,
    COMMAND_RESEARCH_COMPANY,
    COMMAND_SECTOR_TRADE,
    COMMAND_SEED_DAILY_PREDICTOR,
    COMMAND_STOCK_PICKER,
    COMMAND_STOCK_PICKER_AUTORESEARCH,
    COMMAND_SWARM_AUTORESEARCH,
    COMMAND_SWARM_DAILY,
    COMMAND_SWARM_TRUST,
    COMMAND_TAIL_RISK,
    COMMAND_WEEKEND_INGEST,
)

DISPATCH_MAP: dict[str, Callable[[argparse.Namespace], None]] = {
    COMMAND_INGEST: handle_ingest,
    COMMAND_WEEKEND_INGEST: handle_weekend_ingest,
    COMMAND_POST_ANALYSIS: handle_post_analysis,
    COMMAND_GOVERNMENT: handle_government,
    COMMAND_CALENDAR: handle_calendar,
    COMMAND_CAUSE_AND_EFFECT: handle_cause_and_effect,
    COMMAND_AUDIT: handle_audit,
    COMMAND_AUTORESEARCH: handle_autoresearch,
    COMMAND_BOOTSTRAP_AUTORESEARCH: handle_bootstrap_autoresearch,
    COMMAND_CLEANUP: handle_cleanup,
    COMMAND_DAILY_PREDICTOR: handle_daily_predictor,
    COMMAND_EVALUATE_DAILY_PREDICTIONS: handle_evaluate_daily_predictions,
    COMMAND_EARNINGS_PREDICTOR: handle_earnings_predictor,
    COMMAND_EVALUATE_EARNINGS_PREDICTIONS: handle_evaluate_earnings_predictions,
    COMMAND_STOCK_PICKER: handle_stock_picker,
    COMMAND_EVALUATE_STOCK_PICKS: handle_evaluate_stock_picks,
    COMMAND_STOCK_PICKER_AUTORESEARCH: handle_stock_picker_autoresearch,
    COMMAND_LIVE_TRADER_AUTORESEARCH: handle_live_trader_autoresearch,
    COMMAND_DAILY_AUTORESEARCH: handle_daily_autoresearch,
    COMMAND_DAILY_POSTMORTEM: handle_daily_postmortem,
    COMMAND_BACKTEST_DAILY_AUTORESEARCH: handle_backtest_daily_autoresearch,
    COMMAND_SEED_DAILY_PREDICTOR: handle_seed_daily_predictor,
    COMMAND_GENERATE_NEWSLETTER: handle_generate_newsletter,
    COMMAND_RESEARCH_COMPANY: handle_research_company,
    COMMAND_LIN_RENKO: handle_lin_renko,
    COMMAND_AUDIT_ALPACA: handle_audit_alpaca,
    COMMAND_ALLOCATION_BOOKS: handle_allocation_books,
    COMMAND_FRONTIER_TECH: handle_frontier_tech,
    COMMAND_FUTURE_FORCES: handle_future_forces,
    COMMAND_TAIL_RISK: handle_tail_risk,
    COMMAND_SECTOR_TRADE: handle_sector_trade,
    COMMAND_DAILY_TRADE: handle_daily_trade,
    COMMAND_PICKS_TRADE: handle_picks_trade,
    COMMAND_GAINERS_POSTMORTEM: handle_gainers_postmortem,
    COMMAND_HISTORICAL_ANALOG: handle_historical_analog,
    COMMAND_AUDIT_PORTFOLIOS: handle_audit_portfolios,
    COMMAND_AUDIT_TRUST: handle_audit_trust,
    COMMAND_MODEL_EPOCH: handle_model_epoch,
    COMMAND_DAILY_RECAP: handle_daily_recap,
    COMMAND_ETORO_STATUS: handle_etoro_status,
    COMMAND_ETORO_SMOKE: handle_etoro_smoke,
    COMMAND_ETORO_SYNC_INITIAL: handle_etoro_sync_initial,
    COMMAND_SWARM_DAILY: handle_swarm_daily,
    COMMAND_SWARM_LIVE: handle_swarm_live,
    COMMAND_SWARM_PREDICT: handle_swarm_predict,
    COMMAND_SWARM_PREDICT_ENTRY: handle_swarm_predict_entry,
    COMMAND_SWARM_PREDICT_EXIT: handle_swarm_predict_exit,
    COMMAND_SWARM_AUTORESEARCH: handle_swarm_autoresearch,
    COMMAND_SWARM_TRUST: handle_swarm_trust,
}


def dispatch(args: argparse.Namespace) -> None:
    """Dispatches parsed arguments to the registered subcommand handler."""
    handler = DISPATCH_MAP.get(args.command)
    if handler:
        handler(args)
    else:
        raise ValueError(f"Unknown command: {args.command}")


def run_cli(args_list: list[str] | None = None) -> None:
    """Main CLI entry point function."""
    parser = build_parser()
    args = parser.parse_args(args_list)
    dispatch(args)
