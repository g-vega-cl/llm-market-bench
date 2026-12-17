"""Auto-research LLM interface.

Calls DeepSeek v4 Flash (configurable via AUTORESEARCH_MODEL) to evaluate
trading performance and propose prompt improvements. Uses Instructor
for structured output, following the same pattern as the analysis extraction loop.
"""

import asyncio
import copy
import logging
from pathlib import Path

from pydantic import BaseModel, Field

from core.config import AUTORESEARCH_MODEL, AUTORESEARCH_TRACK_MODELS
from core.llm.clients import (
    get_anthropic_client,
    get_deepseek_client,
    get_gemini_client,
    get_minimax_client,
    get_openai_client,
)

logger = logging.getLogger("engine")

_PROGRAM_PATH = Path(__file__).parent / "program.md"


def _load_research_program() -> str:
    """Read program.md lazily so import doesn't fail if the file is missing."""
    return _PROGRAM_PATH.read_text()


def _get_client_and_provider_for_model(model_name: str):
    """Resolve instructor client factory and provider name for a given model."""
    name_lower = model_name.lower()
    if "minimax" in name_lower:
        return get_minimax_client(), "minimax"
    elif "deepseek" in name_lower:
        return get_deepseek_client(), "deepseek"
    elif "gpt" in name_lower or "openai" in name_lower:
        return get_openai_client(), "openai"
    elif "claude" in name_lower or "anthropic" in name_lower:
        return get_anthropic_client(), "anthropic"
    elif "gemini" in name_lower:
        return get_gemini_client(), "gemini"
    else:
        return get_deepseek_client(), "deepseek"


class PromptResearchResult(BaseModel):
    new_prompt_text: str = Field(..., description="The complete modified prompt text")
    selected_tools: list[str] = Field(
        ...,
        description=(
            "List of allowed tool names for the trading agent, chosen from: "
            "'get_stock_quote', 'get_price_history', 'get_position_pnl', 'get_volatility_metrics', "
            "'get_sector_alternatives', 'search_related_tickers', 'run_stock_screener', "
            "'find_uncorrelated_assets', 'get_key_metrics', 'get_market_health_barometer', "
            "'get_sector_fundamentals', 'get_earnings_history', 'search_prediction_markets', 'get_prediction_market_odds', "
            "'audit_financial_valuation', 'fetch_newsletter_content', 'search_past_memories', "
            "'get_thematic_flows', 'add_thematic_flow', "
            "'get_portfolio_ledger', 'get_todays_news_menu', 'get_market_feeling', "
            "'get_global_macro_context', 'get_volatility_index_details', 'get_trade_rejections', "
            "'get_macro_economic_series', 'get_options_sentiment', 'get_macro_options_sentiment', 'get_option_chain', "
            "'get_pead_candidates', 'get_earnings_revisions', 'get_sector_bellwethers', "
            "'get_yield_curve_regime', 'get_options_vol_surface', 'track_thesis_pillars', 'get_catalyst_radar', "
            "'get_calendar_scenario_analysis', 'get_barrier_touch_probabilities', 'get_ticker_news', "
            "'get_congress_trades', 'get_insider_trades', 'get_whale_holdings', 'analyze_thematic_beneficiaries', 'get_today_economic_releases', 'call_warren_buffett', 'get_intraday_movement_profile', 'research_historical_market_analog', 'get_future_forces', 'research_future_force', 'get_system_portfolios', 'get_market_moving_news', 'get_government_fiscal_and_spending', 'get_corporate_spending', 'audit_price_overreaction', 'get_high_iv_ratio_watchlist', 'get_technical_indicators', 'web_search', 'get_treasury_yield_curve'. "
            "Do NOT include execution tools ('calculate_buy_quantity', 'calculate_sell_quantity') "
            "as they are automatically force-injected by the system."
        ),
    )
    selected_prompt_blocks: list[str] = Field(
        default_factory=list,
        description=(
            "List of modular prompt block IDs to enable for the trading agent, chosen from: "
            "'let_winners_run', 'cut_losers_fast', 'catalyst_expiry_timer', 'five_whys_causal', 'mece_risk_partition', "
            "'options_vol_discipline', 'macro_regime_routing', 'disconfirming_evidence_gate', 'catalyst_radar_discipline', "
            "'ticker_news_verification', 'sovereign_fiscal_and_capex_alignment', 'overreaction_mean_reversion', 'iv_hist_iv_ratio_coiled_springs'."
        ),
    )
    change_description: str = Field(..., description="One sentence explaining what was changed and why")
    experiment_type: str = Field(..., description="'incremental' or 'radical'")
    research_reasoning: str = Field(..., description="Detailed reasoning for this change")
    confidence: int = Field(ge=0, le=100, description="Confidence in this change (0-100)")
    research_insight: str | None = Field(
        default=None,
        description=(
            "A concise, durable strategic takeaway, hypothesis outcome, or postmortem lesson from this week's trading performance "
            "to store in long-term memory for this portfolio track."
        ),
    )


async def _build_research_context(report: str, cold_start: bool, track_id: str) -> tuple[str, str]:
    try:
        from autoresearch.tools import query_trade_postmortems

        db_context = await query_trade_postmortems(track_id=track_id, limit=20)
        if db_context:
            report += f"\n\n{db_context}"
    except Exception as e:
        logger.warning("Failed to pre-query DB trade postmortems for autoresearcher: %s", e)

    system_program = _load_research_program()
    try:
        from autoresearch.meta_autoresearch import get_active_meta_directives_sync, splice_research_program

        meta_directives = get_active_meta_directives_sync()
        if meta_directives:
            system_program = splice_research_program(system_program, meta_directives)
    except Exception:
        logger.exception("Failed to load monthly meta-autoresearch directives in run_research.")

    if cold_start:
        system_program += (
            "\n\n=== COLD START RESET ===\n"
            "This cycle is a COLD START RESET (1-in-6 stochastic exploration to avoid local optima).\n"
            "DO NOT anchor on or adapt the prior system prompt strategy.\n"
            "Generate a novel, high-conviction trading strategy and analytical reasoning framework for the mutable section from scratch using the multi-week performance context and trade postmortems.\n"
            "Remember that engine constraints, pricing rules, and the JSON output schema are FROZEN and managed automatically by the engine.\n"
            "Output ONLY the new strategy and analysis section in new_prompt_text."
        )

    if track_id == "track_claude":
        system_program += (
            "\n\n=== TRACK NOTE: DETERMINISTIC GUARDRAILS ===\n"
            "This portfolio track (track_claude) executes under the same deterministic guardrails as every other "
            "track: pre-market validation, a 2% stale-quote drift guard, the 24h semantic-overlap gate, the 22% "
            "position cap, and Reg T cash capacity with a $1,000 minimum position floor. "
            "You have access to the tool 'inspect_trade_rejections'. "
            "You may optionally call it to read the guardrail rules and recent REJECTED_* trades before "
            "proposing prompt updates."
        )

    return system_program, report


async def _run_track_claude_tool_loop(
    client, model_name: str, provider: str, messages: list[dict], track_id: str
) -> list[dict]:
    from core.llm import tools

    override_tools = [tools.INSPECT_TRADE_REJECTIONS_TOOL]
    max_tool_steps = 3

    try:
        if provider == "openai":
            from core.llm.handlers.openai import run_tool_loop

            await run_tool_loop(
                client.client,
                model_name,
                messages,
                provider=provider,
                max_tool_steps=max_tool_steps,
                override_tools=override_tools,
                enable_web_search=False,
            )
        elif provider == "deepseek":
            from core.llm.handlers.deepseek import run_tool_loop

            await run_tool_loop(
                client.client,
                model_name,
                messages,
                provider=provider,
                max_tool_steps=max_tool_steps,
                override_tools=override_tools,
                enable_web_search=False,
            )
        elif provider == "anthropic":
            from core.llm.handlers.anthropic import run_tool_loop

            await run_tool_loop(
                client.client,
                model_name,
                messages,
                max_tool_steps=max_tool_steps,
                override_tools=override_tools,
                thinking_budget=4096,
            )
        elif provider == "gemini":
            from core.llm.handlers.gemini import run_tool_loop

            await run_tool_loop(
                client.client,
                model_name,
                messages,
                max_tool_steps=max_tool_steps,
                override_tools=override_tools,
            )
    except Exception as e:
        logger.warning("Tool execution loop failed in autoresearcher for %s: %s", track_id, e)

    if provider == "deepseek":
        from core.llm.handlers import deepseek as deepseek_handler

        messages = deepseek_handler.prepare_messages_for_instructor(messages)

    return messages


def _build_instructor_create_args(model_name: str, provider: str, messages: list[dict]) -> dict:
    create_args = {
        "model": model_name,
        "response_model": PromptResearchResult,
        "messages": messages,
        "max_tokens": 64000,
        "max_retries": 2,
    }
    if provider == "openai":
        create_args["reasoning_effort"] = "none"
    if provider == "deepseek" or "deepseek" in model_name.lower():
        create_args["extra_body"] = {"thinking": {"type": "enabled"}}
    if provider == "anthropic":
        from core.llm.handlers.anthropic import get_anthropic_thinking_kwargs

        create_args["cache_control"] = {"type": "ephemeral"}
        create_args.update(get_anthropic_thinking_kwargs(model_name, budget_tokens=4096, effort="high"))
    if provider == "gemini":
        from google.genai import types

        if hasattr(types, "ThinkingConfig"):
            create_args["thinking_config"] = types.ThinkingConfig(thinking_level="high")
    return create_args


async def _execute_instructor_attempts(
    client,
    create_args: dict,
    messages: list[dict],
    baseline_prompt: str | None,
    provider: str,
    model_name: str,
) -> PromptResearchResult | None:
    wrapper = None
    last_error = None
    instructor_messages = list(messages)

    for attempt in range(3):
        try:
            resp_awaitable = client.chat.completions.create(**create_args)
            if hasattr(resp_awaitable, "__await__") or asyncio.iscoroutine(resp_awaitable):
                wrapper = await resp_awaitable
            else:
                wrapper = resp_awaitable

            if wrapper is not None:
                if baseline_prompt and wrapper.new_prompt_text.strip() == baseline_prompt.strip():
                    logger.warning(
                        "[%s/%s] Auto-research proposed prompt identical to baseline (attempt %d/3). Retrying...",
                        provider,
                        model_name,
                        attempt + 1,
                    )
                    instructor_messages.append(
                        {
                            "role": "user",
                            "content": (
                                "Your proposed new_prompt_text is 100% identical to the Baseline Prompt. "
                                "You MUST propose a NEW modification or refined strategy built on top of the baseline, "
                                "or a RADICAL alternative. Do NOT return identical text to the baseline."
                            ),
                        }
                    )
                    create_args["messages"] = copy.deepcopy(instructor_messages)
                    wrapper = None
                    continue

                break

            logger.warning(
                "[%s/%s] Auto-research empty response (attempt %d/3). Retrying...",
                provider,
                model_name,
                attempt + 1,
            )
            instructor_messages.append(
                {
                    "role": "user",
                    "content": (
                        "Your response was empty. You MUST output a valid JSON object with "
                        "new_prompt_text, change_description, experiment_type, research_reasoning, "
                        "and confidence fields. No other text."
                    ),
                }
            )
            create_args["messages"] = copy.deepcopy(instructor_messages)
        except Exception as e:
            last_error = e
            error_str = str(e).lower()
            if "validation error" in error_str or "input should be a valid" in error_str:
                logger.warning(
                    "[%s/%s] Auto-research validation error (attempt %d/3): %s",
                    provider,
                    model_name,
                    attempt + 1,
                    str(e)[:200],
                )
                instructor_messages.append(
                    {
                        "role": "user",
                        "content": (
                            "Your response must be valid JSON matching the schema exactly. "
                            "Ensure new_prompt_text is the complete prompt, experiment_type is "
                            "'incremental' or 'radical', and confidence is 0-100."
                        ),
                    }
                )
                create_args["messages"] = copy.deepcopy(instructor_messages)
            else:
                logger.error(
                    "[%s/%s] Auto-research non-retryable error: %s",
                    provider,
                    model_name,
                    str(e),
                )
                raise

    if wrapper is None:
        logger.error(
            "[%s/%s] All auto-research attempts failed. Last error: %s",
            provider,
            model_name,
            last_error or "empty response or duplicate baseline",
        )
        return None

    return wrapper


async def run_research(
    report: str,
    current_prompt: str | None = None,
    cold_start: bool = False,
    baseline_prompt: str | None = None,
    track_id: str = "track_default",
    model_name: str | None = None,
) -> PromptResearchResult | None:
    """Run the auto-research evaluation and return proposed prompt changes.

    Args:
        report: The formatted report with all metrics, samples, and context.
        current_prompt: Optional current system prompt text.
        cold_start: If True, instructs the meta-researcher to ignore prior prompt history and build from scratch.
        baseline_prompt: Optional baseline mutable strategy text to ensure new_prompt_text is not a duplicate.
        track_id: The research track ID being evaluated.
        model_name: Optional explicit model override for the meta-researcher.

    Returns:
        A PromptResearchResult with the new prompt and reasoning, or None on failure.
    """
    if model_name is None:
        model_name = AUTORESEARCH_TRACK_MODELS.get(track_id, AUTORESEARCH_MODEL)

    client, provider = _get_client_and_provider_for_model(model_name)
    system_program, user_content = await _build_research_context(report, cold_start, track_id)

    try:
        messages = [
            {"role": "system", "content": system_program},
            {"role": "user", "content": user_content},
        ]

        if track_id == "track_claude":
            messages = await _run_track_claude_tool_loop(client, model_name, provider, messages, track_id)

        create_args = _build_instructor_create_args(model_name, provider, messages)
        return await _execute_instructor_attempts(
            client=client,
            create_args=create_args,
            messages=messages,
            baseline_prompt=baseline_prompt,
            provider=provider,
            model_name=model_name,
        )

    except Exception as e:
        logger.error("Auto-research failed: %s", e)
        return None
