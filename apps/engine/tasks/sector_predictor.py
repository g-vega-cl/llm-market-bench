import asyncio
import os
import sys
from datetime import UTC, date, datetime, timedelta
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pydantic import BaseModel

from core.config import DEEPSEEK_FLASH_MODEL, GEMINI_MODEL, MINIMAX_MODEL, OPENAI_MODEL, logger
from core.db import get_db_client
from core.llm.clients import (
    close_client,
    get_deepseek_client,
    get_gemini_client,
    get_openai_client,
)
from core.llm.minimax import MiniMaxClient
from core.llm.predictor_prompts import SECTOR_PREDICTOR_PROMPT
from core.time_utils import EASTERN_TZ


class SectorPredictionResponse(BaseModel):
    predicted_sector: str
    predicted_worst_sector: str = "UNKNOWN"
    predicted_pair: list[str]
    confidence: float = 75.0
    worst_confidence: float | None = None
    reasoning: str


async def fetch_active_prompt(model_name: str | None = None) -> tuple[str, str]:
    """Fetch the active SECTOR_PREDICTOR_PROMPT from the database, or use fallback."""
    client = get_db_client()
    try:
        query = (
            client.table("prompt_experiments")
            .select("variant_tag, prompt_content")
            .eq("prompt_name", "SECTOR_PREDICTOR_PROMPT")
            .eq("status", "active")
        )
        if model_name:
            query = query.eq("track_id", model_name)
        response = query.order("created_at", desc=True).limit(1).execute()

        if response.data:
            return response.data[0]["variant_tag"], response.data[0]["prompt_content"]

        # Check for model track baseline if active was not found
        if model_name:
            base_resp = (
                client.table("prompt_experiments")
                .select("variant_tag, prompt_content")
                .eq("prompt_name", "SECTOR_PREDICTOR_PROMPT")
                .eq("track_id", model_name)
                .eq("status", "baseline")
                .order("created_at", desc=True)
                .limit(1)
                .execute()
            )
            if base_resp.data:
                return base_resp.data[0]["variant_tag"], base_resp.data[0]["prompt_content"]

        # If no active prompt in DB, bootstrap the baseline
        track_label = model_name or "default"
        logger.info(f"No active SECTOR_PREDICTOR_PROMPT found for {track_label}. Bootstrapping baseline...")
        today = datetime.now(UTC).date()
        week_start = today - timedelta(days=7)
        week_end = today
        tag = f"sector-pred-baseline-{model_name}" if model_name else "sector-pred-baseline"

        client.table("prompt_experiments").insert(
            {
                "variant_tag": tag,
                "prompt_name": "SECTOR_PREDICTOR_PROMPT",
                "prompt_content": SECTOR_PREDICTOR_PROMPT,
                "track_id": model_name or "default",
                "week_start": week_start.isoformat(),
                "week_end": week_end.isoformat(),
                "status": "active",
                "experiment_type": "baseline",
                "change_description": f"Initial baseline sector predictor prompt for {track_label}.",
            }
        ).execute()
        return tag, SECTOR_PREDICTOR_PROMPT
    except Exception as e:
        logger.exception(f"Error fetching active predictor prompt: {e}")

    return "fallback-base", SECTOR_PREDICTOR_PROMPT


async def get_predictor_data() -> str:
    """Fetch recent correlation and macro data to feed the predictor."""
    client = get_db_client()
    try:
        # Get latest run
        runs = client.table("correlation_runs").select("id, run_date").order("run_date", desc=True).limit(1).execute()
        if not runs.data:
            return "No historical correlation data available."

        run_id = runs.data[0]["id"]
        run_date = runs.data[0]["run_date"]

        # Get correlation data
        res = client.table("correlation_data").select("*").eq("run_id", run_id).execute()
        if not res.data:
            return f"No correlation data found for run {run_date}."

        # Extract returns and correlations
        assets = {}
        uncorrelated_pairs = []

        for row in res.data:
            a, b = row["ticker_a"], row["ticker_b"]
            ret_a = row.get("returns_a_90d") or 0.0
            ret_b = row.get("returns_b_90d") or 0.0
            corr = row.get("pearson_corr")

            assets[a] = {
                "7d": row.get("returns_a_7d") or 0.0,
                "30d": row.get("returns_a_30d") or 0.0,
                "90d": ret_a,
            }
            assets[b] = {
                "7d": row.get("returns_b_7d") or 0.0,
                "30d": row.get("returns_b_30d") or 0.0,
                "90d": ret_b,
            }

            if corr is not None and abs(corr) < 0.3:
                uncorrelated_pairs.append((a, b, corr, (ret_a + ret_b) / 2))

        # Sort uncorrelated pairs by absolute correlation ascending
        uncorrelated_pairs.sort(key=lambda x: abs(x[2]))

        data_str = f"Market Correlation and Return Data (Run Date: {run_date})\n\n"
        data_str += "Asset Performance:\n"
        for asset, returns in sorted(assets.items()):
            data_str += f"- {asset}: 7d Return: {returns['7d']:.2f}%, 30d Return: {returns['30d']:.2f}%, 90d Return: {returns['90d']:.2f}%\n"

        data_str += "\nTop Uncorrelated Asset Pairs (Correlation < 0.3):\n"
        for a, b, corr, avg_ret in uncorrelated_pairs[:15]:
            data_str += f"- {a} and {b}: Correlation: {corr:.2f}, Average 90d Return: {avg_ret:.2f}%\n"

        return data_str
    except Exception as e:
        logger.exception(f"Error fetching predictor data: {e}")
        return "Error loading market correlation and returns data."


def _build_instructor_kwargs(model: dict[str, Any], prompt_content: str, user_msg: str) -> dict[str, Any]:
    """Helper to assemble kwargs for instructor-based completion."""
    create_kwargs: dict[str, Any] = {
        "model": model["name"],
        "response_model": SectorPredictionResponse,
        "messages": [
            {"role": "system", "content": prompt_content},
            {"role": "user", "content": user_msg},
        ],
    }
    if model.get("provider") == "openai":
        create_kwargs["reasoning_effort"] = "none"
    if model.get("provider") == "deepseek" or "deepseek" in model["name"].lower():
        create_kwargs["extra_body"] = {"thinking": {"type": "enabled"}}
    if model.get("provider") == "gemini":
        from google.genai import types

        if hasattr(types, "ThinkingConfig"):
            create_kwargs["thinking_config"] = types.ThinkingConfig(thinking_level="high")
    if model.get("provider") == "anthropic":
        from core.llm.handlers.anthropic import get_anthropic_thinking_kwargs

        create_kwargs["cache_control"] = {"type": "ephemeral"}
        create_kwargs["system"] = [{"type": "text", "text": prompt_content, "cache_control": {"type": "ephemeral"}}]
        create_kwargs["messages"] = [{"role": "user", "content": user_msg}]
        create_kwargs.update(get_anthropic_thinking_kwargs(model.get("model", ""), budget_tokens=2048, effort="medium"))
        create_kwargs["max_tokens"] = 4000
    return create_kwargs


async def _execute_single_sector_prediction(
    model: dict[str, Any], prompt_content: str, user_msg: str
) -> dict[str, Any]:
    """Executes single sector prediction for given model."""
    if model["type"] == "instructor":
        client_inst = model["client"]
        create_kwargs = _build_instructor_kwargs(model, prompt_content, user_msg)
        resp_awaitable = client_inst.chat.completions.create(**create_kwargs)
        if hasattr(resp_awaitable, "__await__") or asyncio.iscoroutine(resp_awaitable):
            resp = await resp_awaitable
        else:
            resp = resp_awaitable
        return {
            "predicted_sector": resp.predicted_sector,
            "predicted_worst_sector": resp.predicted_worst_sector,
            "predicted_pair": resp.predicted_pair,
            "confidence": resp.confidence,
            "worst_confidence": resp.worst_confidence,
            "reasoning": resp.reasoning,
        }
    if model["type"] == "minimax":
        messages = [
            {"role": "system", "content": prompt_content},
            {"role": "user", "content": user_msg},
        ]
        return await model["client"].chat_with_json_response(
            messages,
            model=model["name"],
            max_completion_tokens=8192,
            reasoning_effort="low",
            required_keys={
                "predicted_sector": str,
                "predicted_worst_sector": str,
                "predicted_pair": list,
                "confidence": float,
            },
        )
    return {}


async def _build_sector_macro_context() -> str:
    """Gather FRED macro benchmarks, yield curve regime, and forward calendar scenarios."""
    sections: list[str] = []

    try:
        from analytics.yield_curve import get_yield_curve_regime_report

        yield_report = await get_yield_curve_regime_report()
        if (
            isinstance(yield_report, dict)
            and yield_report.get("source") != "NONE"
            and yield_report.get("regime") != "UNAVAILABLE"
        ):
            yield_md = yield_report.get("markdown") or ""
            if yield_md:
                sections.append(yield_md)
    except Exception:
        logger.exception("Error fetching yield curve regime for sector predictor")

    try:
        from core.fred import get_curated_macro_dashboard

        fred_dashboard = await get_curated_macro_dashboard()
        if fred_dashboard and not fred_dashboard.startswith("Error"):
            sections.append(fred_dashboard)
    except Exception:
        logger.exception("Error fetching FRED macro dashboard for sector predictor")

    try:
        from core.llm.tools import execute_get_calendar_scenario_analysis_tool

        cal_str = await execute_get_calendar_scenario_analysis_tool(
            timeframe="all_upcoming", min_importance=6, detail=False
        )
        if cal_str and not cal_str.startswith("Error"):
            sections.append(f"Upcoming High-Impact Catalysts & Macro Scenarios:\n{cal_str}")
    except Exception:
        logger.exception("Error fetching forward calendar scenarios for sector predictor")

    return ("\n\n" + "\n\n".join(sections) + "\n") if sections else ""


async def run_sector_predictions(target_model: str | None = None, date_anchor: date | None = None):
    client = get_db_client()
    data_block = await get_predictor_data()

    today = date_anchor or datetime.now(EASTERN_TZ).date()
    from core.time_utils import get_current_day_info

    day_info = get_current_day_info()
    macro_context = await _build_sector_macro_context()

    models = [
        {"name": DEEPSEEK_FLASH_MODEL, "client": get_deepseek_client(), "type": "instructor", "provider": "deepseek"},
        {"name": MINIMAX_MODEL, "client": MiniMaxClient(), "type": "minimax", "provider": "minimax"},
        {"name": GEMINI_MODEL, "client": get_gemini_client(), "type": "instructor", "provider": "gemini"},
        {"name": OPENAI_MODEL, "client": get_openai_client(), "type": "instructor", "provider": "openai"},
    ]

    if target_model:
        models = [m for m in models if m["name"] == target_model or target_model.lower() in m["name"].lower()]

    timeframes = ["7d", "30d", "60d", "90d"]

    for tf in timeframes:
        days = int(tf.replace("d", ""))
        target_date = today + timedelta(days=days)

        for model in models:
            prompt_tag, prompt_content = await fetch_active_prompt(model_name=model["name"])
            success = False
            for attempt in range(3):
                try:
                    user_msg = (
                        f"=== EXACT TEMPORAL CONTEXT ===\n{day_info}\n"
                        f"Target Forecast Horizon: {tf} (from {today.isoformat()} to {target_date.isoformat()})\n"
                        f"==============================\n"
                        f"{macro_context}\n"
                        f"Historical Market Correlation and Return Data:\n{data_block}\n\n"
                        f"Predict the best sector, worst sector, and pair for the next {tf}."
                    )
                    if model["type"] == "minimax":
                        user_msg += (
                            "\nNote: Output only the required JSON object. The `reasoning` field "
                            "must be at most 45 words — longer prose is truncated mid-JSON and "
                            "the prediction is lost."
                        )

                    result = await _execute_single_sector_prediction(model, prompt_content, user_msg)

                    # Upsert prediction to prevent duplicates on the same date/model/timeframe
                    client.table("sector_predictions").upsert(
                        {
                            "prediction_date": today.isoformat(),
                            "target_date": target_date.isoformat(),
                            "timeframe": tf,
                            "model_name": model["name"],
                            "prompt_tag": prompt_tag,
                            "predicted_sector": result.get("predicted_sector", "UNKNOWN"),
                            "predicted_worst_sector": result.get("predicted_worst_sector", "UNKNOWN"),
                            "predicted_pair": result.get("predicted_pair", []),
                            "confidence": float(result.get("confidence", 75.0)),
                            "worst_confidence": (
                                float(result["worst_confidence"])
                                if result.get("worst_confidence") is not None
                                else None
                            ),
                            "reasoning": result.get("reasoning", ""),
                        },
                        on_conflict="prediction_date,model_name,timeframe",
                    ).execute()
                    success = True
                    break
                except Exception as e:
                    logger.exception(f"Prediction attempt {attempt + 1} failed for {model['name']} on {tf}: {e}")
                    if attempt < 2:
                        await asyncio.sleep(2)
            if not success:
                logger.error(f"Prediction failed for {model['name']} on {tf} after 3 attempts.")

    # Close clients
    for model in models:
        if model["type"] == "minimax":
            await model["client"].close()
        elif model["type"] == "instructor":
            await close_client(model["client"], model.get("provider", "instructor"))


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Run sector predictions")
    parser.add_argument("--model", type=str, default=None, help="Filter to specific model name")
    parser.add_argument("--date", type=str, default=None, help="Explicit prediction date (YYYY-MM-DD)")
    args = parser.parse_args()

    pred_date = datetime.strptime(args.date, "%Y-%m-%d").date() if args.date else None
    asyncio.run(run_sector_predictions(target_model=args.model, date_anchor=pred_date))
