"""Linde plc (LIN) Hyper-Focused Single-Stock Agent.

Uses DeepSeek Flash (deepseek-flash) to evaluate LIN price action via Renko state
and specialized Chemical Engineering / Industrial Gas sector context.
"""

import json
import logging
from dataclasses import dataclass
from typing import Any

from analysis.renko import RenkoState
from core.llm.clients import get_deepseek_client
from core.llm.handlers import deepseek

logger = logging.getLogger("engine")


@dataclass
class LinAgentContext:
    """Specialized Chemical Engineering & Industrial Gas context payload for LIN."""

    fab_gas_demand: str = "NEUTRAL"
    industrial_pmi: float = 50.0
    take_or_pay_backlog_billions: float = 4.0
    recent_news_summary: str = "No major catalysts reported."
    equity: float = 0.0
    price: float = 0.0
    held_qty: int = 0


class LinAgent:
    """Hyper-focused single-stock LLM agent for Linde plc."""

    def __init__(self, model_name: str = "deepseek-flash"):
        self.symbol = "LIN"
        self.model_name = model_name

    async def fetch_lin_fundamentals(self, fmp_provider: Any) -> dict[str, Any]:
        """Queries FMP tools specifically for LIN financial metrics and estimates."""
        metrics: dict[str, Any] = {
            "roic": 0.15,
            "freeCashFlowYield": 0.04,
            "estimated_revenue": 34000000000,
            "earnings_surprise_pct": 2.0,
        }
        try:
            estimates = await fmp_provider.get_analyst_estimates("LIN")
            if estimates and isinstance(estimates, list) and len(estimates) > 0:
                metrics["estimated_revenue"] = estimates[0].get("estimatedRevenueAvg", 34000000000)

            key_m = await fmp_provider.get_key_metrics("LIN")
            if key_m and isinstance(key_m, list) and len(key_m) > 0:
                metrics["roic"] = key_m[0].get("roic", 0.15)
                metrics["freeCashFlowYield"] = key_m[0].get("freeCashFlowYield", 0.04)

            earnings = await fmp_provider.get_earnings_history("LIN")
            if earnings and isinstance(earnings, list) and len(earnings) > 0:
                metrics["earnings_surprise_pct"] = earnings[0].get("epsSurprisePercent", 2.0)
        except Exception as e:
            logger.warning(f"Failed to fetch LIN fundamental metrics: {e}")

        return metrics

    def reachable_targets(self, context: LinAgentContext) -> list[float]:
        """Whole-share weights this book can actually express, 0% through the 25% cap."""
        if context.equity <= 0 or context.price <= 0:
            return []
        cap_shares = int((0.25 * context.equity) / context.price)
        return [n * context.price / context.equity for n in range(cap_shares + 1)]

    def build_prompt(self, renko_state: RenkoState, context: LinAgentContext) -> str:
        """Constructs a hyper-focused prompt combining Renko state and ChemEng domain context."""
        targets = self.reachable_targets(context)
        if targets:
            grid = ", ".join(f"{t:.3f}" for t in targets)
            pct = ", ".join(f"{t * 100:.1f}%" for t in targets)
            sizing_lines = (
                f"- One share is {context.price / context.equity:.1%} of book equity "
                f"(${context.equity:,.0f} at ${context.price:.2f}).\n"
                f"- Only these weights are reachable: {pct} ({grid}).\n"
                "- Anything between rungs rounds to the nearer one; a target below half a share buys nothing."
            )
            target_field = "<one of the reachable weights above; 0.0 means flat>"
        else:
            sizing_lines = "- target_position_pct: 0.0 to 0.25 (hard equity cap)."
            target_field = "0.0 to 0.25"

        # The model cannot size a book it cannot see: without this block a flat book and an
        # over-cap one produced byte-identical prompts, and the grid's top rung (the cap) sits
        # below the held weight, so "trim" had no expressible answer.
        position_lines = ""
        if context.held_qty > 0 and context.equity > 0:
            weight = context.held_qty * context.price / context.equity
            position_lines = (
                f"\n[ CURRENT POSITION ]\n- Held: {context.held_qty} shares of LIN = {weight:.1%} of book equity.\n"
            )
            if weight > 0.25:
                position_lines += (
                    "- The book is above the 25% cap: a target below the held weight sells the difference, "
                    "and HOLD_LONG changes nothing.\n"
                )

        return f"""You are a specialized single-stock quantitative analyst for Linde plc (LIN), focusing on Industrial Gases, Process Engineering, and Renko Technicals.

[ RENKO CHART STATE ]
- Symbol: LIN
- Active Trend: {renko_state.trend_direction}
- Last Brick Close: ${renko_state.last_brick_price:.2f}
- Reversal Threshold (2 Bricks): ${renko_state.reversal_threshold:.2f}
- Consecutive Bricks in Trend: {renko_state.consecutive_bricks}
- ATR Brick Size: ${renko_state.brick_size:.2f}

[ CHEMICAL ENGINEERING & SECTOR CONTEXT ]
- Semiconductor Fab Gas Demand: {context.fab_gas_demand}
- Industrial PMI (Manufacturing): {context.industrial_pmi:.1f}
- Take-or-Pay Contract Backlog: ${context.take_or_pay_backlog_billions:.2f}B
- Company News & Catalysts: {context.recent_news_summary}
{position_lines}
[ STRATEGY MANDATE ]
Evaluate if the current Renko brick trend is supported by underlying industrial gas backlog & fab demand.
Determine position sizing and action: BUY_LONG, HOLD_LONG, EXIT_LONG, or SHORT.
{sizing_lines}
Respond in valid JSON:
{{
  "decision": "BUY_LONG" | "HOLD_LONG" | "EXIT_LONG" | "SHORT",
  "target_position_pct": {target_field},
  "reasoning": "Brief technical & fundamental synthesis"
}}
"""

    async def query_llm(self, prompt: str) -> dict[str, Any]:
        """Queries the DeepSeek LLM provider with web search tool loop and JSON parsing."""
        logger.info(f"Querying {self.model_name} for LIN analysis...")
        fallback_result = {
            "decision": "HOLD_LONG",
            "target_position_pct": 0.10,
            "reasoning": "Fallback response due to LLM parsing or connectivity issue.",
        }

        try:
            client = get_deepseek_client()
            raw_client = client.client

            messages = [
                {
                    "role": "system",
                    "content": (
                        "You are a quantitative single-stock analyst for Linde plc (LIN). "
                        "You have access to the web_search tool to check breaking news, earnings catalysts, "
                        "or industrial gas demand before issuing your trade decision."
                    ),
                },
                {"role": "user", "content": prompt},
            ]

            # Run DeepSeek tool loop with web search enabled
            await deepseek.run_tool_loop(
                raw_client=raw_client,
                model_name=self.model_name,
                messages=messages,
                enable_web_search=True,
            )

            # Final extraction call
            clean_msgs = deepseek.prepare_messages_for_instructor(messages)
            completion = await raw_client.chat.completions.create(
                model=self.model_name,
                messages=clean_msgs,
                response_format={"type": "json_object"},
            )

            content = completion.choices[0].message.content or ""
            parsed = json.loads(content)
            return {
                "decision": parsed.get("decision", "HOLD_LONG"),
                "target_position_pct": float(parsed.get("target_position_pct", 0.15)),
                "reasoning": str(parsed.get("reasoning", "Renko and fundamentals support position.")),
            }
        except Exception as e:
            logger.warning(f"Error querying DeepSeek for LIN agent: {e}")
            return fallback_result

    async def analyze(self, renko_state: RenkoState, context: LinAgentContext) -> dict[str, Any]:
        """Executes full LIN analysis loop."""
        prompt = self.build_prompt(renko_state, context)
        return await self.query_llm(prompt)
