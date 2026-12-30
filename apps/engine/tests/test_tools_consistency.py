"""Drift prevention tests ensuring parity across shared tools.json, engine schemas, and prompt specs."""

import json
from pathlib import Path

from autoresearch.researcher import PromptResearchResult
from core.llm.tools import (
    ADD_THEMATIC_FLOW_TOOL,
    ANALYZE_THEMATIC_BENEFICIARIES_TOOL,
    AUDIT_FINANCIAL_VALUATION_TOOL,
    AUDIT_PRICE_OVERREACTION_TOOL,
    CALL_WARREN_BUFFETT_TOOL,
    FETCH_DAILY_NEWSLETTER_TOOL,
    FETCH_NEWSLETTER_CONTENT_TOOL,
    FIND_UNCORRELATED_ASSETS_TOOL,
    GET_BARRIER_TOUCH_PROBABILITIES_TOOL,
    GET_CALENDAR_SCENARIO_ANALYSIS_TOOL,
    GET_CATALYST_RADAR_TOOL,
    GET_CONGRESS_TRADES_TOOL,
    GET_CORPORATE_SPENDING_TOOL,
    GET_EARNINGS_HISTORY_TOOL,
    GET_EARNINGS_REVISIONS_TOOL,
    GET_FUTURE_FORCES_TOOL,
    GET_GLOBAL_MACRO_CONTEXT_TOOL,
    GET_GOVERNMENT_FISCAL_AND_SPENDING_TOOL,
    GET_HIGH_IV_RATIO_WATCHLIST_TOOL,
    GET_INSIDER_TRADES_TOOL,
    GET_INTRADAY_MOVEMENT_PROFILE_TOOL,
    GET_KEY_METRICS_TOOL,
    GET_MACRO_ECONOMIC_SERIES_TOOL,
    GET_MACRO_OPTIONS_SENTIMENT_TOOL,
    GET_MARKET_FEELING_TOOL,
    GET_MARKET_HEALTH_BAROMETER_TOOL,
    GET_MARKET_MOVING_NEWS_TOOL,
    GET_OPTION_CHAIN_TOOL,
    GET_OPTIONS_SENTIMENT_TOOL,
    GET_OPTIONS_VOL_SURFACE_TOOL,
    GET_PEAD_CANDIDATES_TOOL,
    GET_PORTFOLIO_LEDGER_TOOL,
    GET_PREDICTION_MARKET_ODDS_TOOL,
    GET_SECTOR_BELLWETHERS_TOOL,
    GET_SECTOR_FUNDAMENTALS_TOOL,
    GET_SYSTEM_PORTFOLIOS_TOOL,
    GET_TECHNICAL_INDICATORS_TOOL,
    GET_THEMATIC_FLOWS_TOOL,
    GET_TICKER_NEWS_TOOL,
    GET_TODAY_ECONOMIC_RELEASES_TOOL,
    GET_TODAYS_NEWS_MENU_TOOL,
    GET_TRADE_REJECTIONS_TOOL,
    GET_TREASURY_YIELD_CURVE_TOOL,
    GET_VOLATILITY_INDEX_DETAILS_TOOL,
    GET_WHALE_HOLDINGS_TOOL,
    GET_YIELD_CURVE_REGIME_TOOL,
    POSITION_PNL_TOOL,
    PRICE_HISTORY_TOOL,
    RESEARCH_FUTURE_FORCE_TOOL,
    RESEARCH_HISTORICAL_MARKET_ANALOG_TOOL,
    RUN_STOCK_SCREENER_TOOL,
    SEARCH_PAST_MEMORIES_TOOL,
    SEARCH_PREDICTION_MARKETS_TOOL,
    SEARCH_RELATED_TICKERS_TOOL,
    SECTOR_ALTERNATIVES_TOOL,
    STOCK_TOOL,
    TRACK_THESIS_PILLARS_TOOL,
    VOLATILITY_METRICS_TOOL,
    WEB_SEARCH_TOOL,
)


def _get_root_dir() -> Path:
    return Path(__file__).resolve().parent.parent.parent.parent


def test_tools_json_is_valid_and_non_empty():
    """Verify packages/config/tools.json exists, parses, and contains expected tool structure."""
    tools_json_path = _get_root_dir() / "packages" / "config" / "tools.json"
    assert tools_json_path.is_file(), f"Missing tools.json at {tools_json_path}"

    with open(tools_json_path, encoding="utf-8") as f:
        tools_data = json.load(f)

    assert isinstance(tools_data, list)
    assert len(tools_data) >= 26

    names = set()
    for item in tools_data:
        assert "name" in item
        assert "desc" in item
        assert item["name"] not in names, f"Duplicate tool {item['name']} in tools.json"
        names.add(item["name"])


def test_tools_json_matches_engine_tool_definitions():
    """Verify every tool in tools.json has a matching canonical definition in core/llm/tools.py."""
    tools_json_path = _get_root_dir() / "packages" / "config" / "tools.json"
    with open(tools_json_path, encoding="utf-8") as f:
        tools_data = json.load(f)

    registered_canonical_tools = [
        STOCK_TOOL,
        PRICE_HISTORY_TOOL,
        POSITION_PNL_TOOL,
        VOLATILITY_METRICS_TOOL,
        SECTOR_ALTERNATIVES_TOOL,
        RUN_STOCK_SCREENER_TOOL,
        SEARCH_RELATED_TICKERS_TOOL,
        FIND_UNCORRELATED_ASSETS_TOOL,
        GET_KEY_METRICS_TOOL,
        AUDIT_FINANCIAL_VALUATION_TOOL,
        GET_MARKET_HEALTH_BAROMETER_TOOL,
        GET_SECTOR_FUNDAMENTALS_TOOL,
        GET_EARNINGS_HISTORY_TOOL,
        SEARCH_PREDICTION_MARKETS_TOOL,
        GET_PREDICTION_MARKET_ODDS_TOOL,
        FETCH_DAILY_NEWSLETTER_TOOL,
        FETCH_NEWSLETTER_CONTENT_TOOL,
        SEARCH_PAST_MEMORIES_TOOL,
        GET_THEMATIC_FLOWS_TOOL,
        ADD_THEMATIC_FLOW_TOOL,
        WEB_SEARCH_TOOL,
        GET_PORTFOLIO_LEDGER_TOOL,
        GET_TODAYS_NEWS_MENU_TOOL,
        GET_MARKET_FEELING_TOOL,
        GET_GLOBAL_MACRO_CONTEXT_TOOL,
        GET_VOLATILITY_INDEX_DETAILS_TOOL,
        GET_TRADE_REJECTIONS_TOOL,
        GET_MACRO_ECONOMIC_SERIES_TOOL,
        GET_MACRO_OPTIONS_SENTIMENT_TOOL,
        GET_OPTIONS_SENTIMENT_TOOL,
        GET_OPTION_CHAIN_TOOL,
        GET_PEAD_CANDIDATES_TOOL,
        GET_EARNINGS_REVISIONS_TOOL,
        GET_SECTOR_BELLWETHERS_TOOL,
        GET_YIELD_CURVE_REGIME_TOOL,
        GET_OPTIONS_VOL_SURFACE_TOOL,
        TRACK_THESIS_PILLARS_TOOL,
        GET_CATALYST_RADAR_TOOL,
        GET_CALENDAR_SCENARIO_ANALYSIS_TOOL,
        GET_BARRIER_TOUCH_PROBABILITIES_TOOL,
        GET_TICKER_NEWS_TOOL,
        GET_CONGRESS_TRADES_TOOL,
        GET_INSIDER_TRADES_TOOL,
        GET_WHALE_HOLDINGS_TOOL,
        ANALYZE_THEMATIC_BENEFICIARIES_TOOL,
        GET_TODAY_ECONOMIC_RELEASES_TOOL,
        CALL_WARREN_BUFFETT_TOOL,
        GET_INTRADAY_MOVEMENT_PROFILE_TOOL,
        RESEARCH_HISTORICAL_MARKET_ANALOG_TOOL,
        GET_FUTURE_FORCES_TOOL,
        RESEARCH_FUTURE_FORCE_TOOL,
        GET_SYSTEM_PORTFOLIOS_TOOL,
        GET_MARKET_MOVING_NEWS_TOOL,
        GET_TREASURY_YIELD_CURVE_TOOL,
        GET_GOVERNMENT_FISCAL_AND_SPENDING_TOOL,
        GET_CORPORATE_SPENDING_TOOL,
        AUDIT_PRICE_OVERREACTION_TOOL,
        GET_HIGH_IV_RATIO_WATCHLIST_TOOL,
        GET_TECHNICAL_INDICATORS_TOOL,
        GET_MACRO_OPTIONS_SENTIMENT_TOOL,
    ]

    registered_names = {t["function"]["name"] for t in registered_canonical_tools}

    for item in tools_data:
        tool_name = item["name"]
        assert tool_name in registered_names, (
            f"Tool '{tool_name}' in tools.json missing from core/llm/tools.py. "
            "REMEDIATION: Sync every tool across packages/config/tools.json, apps/engine/core/llm/tools.py, "
            "apps/engine/autoresearch/program.md, and apps/engine/tests/test_tools_consistency.py."
        )


def test_tools_json_matches_researcher_schema_description():
    """Verify every tool in tools.json is documented in PromptResearchResult.selected_tools description."""
    tools_json_path = _get_root_dir() / "packages" / "config" / "tools.json"
    with open(tools_json_path, encoding="utf-8") as f:
        tools_data = json.load(f)

    field_info = PromptResearchResult.model_fields["selected_tools"]
    description = field_info.description or ""

    for item in tools_data:
        tool_name = item["name"]
        assert f"'{tool_name}'" in description or f'"{tool_name}"' in description, (
            f"Tool '{tool_name}' in tools.json missing from PromptResearchResult selected_tools description in researcher.py"
        )


def test_tools_json_matches_program_md_spec():
    """Verify every tool in tools.json is documented in autoresearch/program.md."""
    tools_json_path = _get_root_dir() / "packages" / "config" / "tools.json"
    with open(tools_json_path, encoding="utf-8") as f:
        tools_data = json.load(f)

    program_md_path = _get_root_dir() / "apps" / "engine" / "autoresearch" / "program.md"
    assert program_md_path.is_file()
    program_text = program_md_path.read_text(encoding="utf-8")

    for item in tools_data:
        tool_name = item["name"]
        assert tool_name in program_text, (
            f"Tool '{tool_name}' in tools.json missing from autoresearch/program.md toolbox documentation. "
            "REMEDIATION: Sync every tool across packages/config/tools.json, apps/engine/core/llm/tools.py, "
            "apps/engine/autoresearch/program.md, and apps/engine/tests/test_tools_consistency.py."
        )


def test_all_canonical_tools_have_dispatch_handlers():
    """Every tool exposed in CANONICAL_TOOLS_REGISTRY must have an active handler in TOOL_DISPATCH_TABLE."""
    from core.llm.handlers.base import TOOL_DISPATCH_TABLE
    from core.llm.tools import CANONICAL_TOOLS_REGISTRY

    missing = sorted(name for name in CANONICAL_TOOLS_REGISTRY if name not in TOOL_DISPATCH_TABLE)
    assert not missing, f"Canonical tools missing from TOOL_DISPATCH_TABLE: {missing}"


def test_bond_toolbox_tools_are_registered():
    """Every tool in BOND_TOOLBOX must exist in CANONICAL_TOOLS_REGISTRY and tools.json."""
    from core.llm.tools import CANONICAL_TOOLS_REGISTRY
    from tasks.bond_predictor import BOND_TOOLBOX

    tools_json_path = _get_root_dir() / "packages" / "config" / "tools.json"
    tools_json_names = {t["name"] for t in json.loads(tools_json_path.read_text(encoding="utf-8"))}

    missing_registry = [t for t in BOND_TOOLBOX if t not in CANONICAL_TOOLS_REGISTRY]
    missing_json = [t for t in BOND_TOOLBOX if t not in tools_json_names]
    assert not missing_registry, f"BOND_TOOLBOX tools missing from CANONICAL_TOOLS_REGISTRY: {missing_registry}"
    assert not missing_json, f"BOND_TOOLBOX tools missing from tools.json: {missing_json}"
