"""OpenAI-compatible tool loop handler for free-llm-proxy (auto-go) swarm agents."""

from __future__ import annotations

import json
import logging
from typing import Any

from core.llm import tools
from core.llm.handlers import base
from core.llm.handlers.openai import DEFAULT_OPENAI_TOOLS

logger = logging.getLogger("engine")


def _build_auto_go_tool_list(enable_web_search: bool = False, override_tools: list | None = None) -> list:
    """Build function-calling tool list compatible with heterogeneous auto-go providers."""
    if override_tools is not None:
        tool_list = list(override_tools)
        if enable_web_search and tools.WEB_SEARCH_TOOL not in tool_list:
            tool_list.append(tools.WEB_SEARCH_TOOL)
        return tool_list

    base_tools = list(DEFAULT_OPENAI_TOOLS)
    if enable_web_search and tools.WEB_SEARCH_TOOL not in base_tools:
        base_tools.append(tools.WEB_SEARCH_TOOL)
    return base_tools


def _serialize_assistant_message(msg: Any) -> dict[str, Any]:
    """Serialize an OpenAI ChatCompletionMessage into a clean assistant turn dict."""
    if isinstance(msg, dict):
        return dict(msg)
    if hasattr(msg, "model_dump"):
        dumped = msg.model_dump(exclude_none=True)
        dumped.setdefault("role", "assistant")
        dumped.setdefault("content", "")
        return dumped
    return {
        "role": "assistant",
        "content": getattr(msg, "content", "") or "",
        "tool_calls": getattr(msg, "tool_calls", None),
    }


def _parse_tool_args(raw_args: Any) -> tuple[dict[str, Any] | None, str | None]:
    """Parse tool-call JSON arguments safely without crashing the turn."""
    if isinstance(raw_args, dict):
        return raw_args, None
    if not isinstance(raw_args, str) or not raw_args.strip():
        return {}, None
    try:
        parsed = json.loads(raw_args)
    except json.JSONDecodeError as exc:
        return None, f"Invalid JSON tool arguments: {exc}"
    if not isinstance(parsed, dict):
        return None, "Tool arguments must decode to a JSON object."
    return parsed, None


async def run_tool_loop(
    raw_client: Any,
    model_name: str,
    messages: list,
    provider: str = "auto_go",
    max_tool_steps: int = 5,
    override_tools: list | None = None,
    enable_web_search: bool = False,
    owner_id: str | None = None,
    tool_stats: dict[str, int] | None = None,
) -> dict[str, int]:
    """Run an OpenAI-compatible function-calling loop through free-llm-proxy (auto-go).

    Routes portfolio tool lookups (`calculate_buy_quantity`, `get_position_pnl`, etc.)
    to `owner_id` so multiple swarm portfolios sharing `model_name="auto-go"` never
    collide on portfolio lookup.
    """
    stats = tool_stats if tool_stats is not None else {"tool_calls": 0, "tool_failures": 0}
    stats.setdefault("tool_calls", 0)
    stats.setdefault("tool_failures", 0)

    tool_list = _build_auto_go_tool_list(enable_web_search=enable_web_search, override_tools=override_tools)
    tool_owner = owner_id or model_name

    for _ in range(max_tool_steps):
        args: dict[str, Any] = {
            "model": model_name,
            "messages": messages,
            "tools": tool_list,
        }

        try:
            resp = await raw_client.chat.completions.create(**args)
        except Exception:
            logger.exception("Tool execution request failed for %s/%s (owner=%s)", provider, model_name, tool_owner)
            stats["tool_failures"] += 1
            break

        choices = getattr(resp, "choices", None) or []
        if not choices:
            logger.warning("Empty choices returned in auto-go tool loop for owner=%s", tool_owner)
            break

        msg = choices[0].message
        messages.append(_serialize_assistant_message(msg))

        tool_calls = getattr(msg, "tool_calls", None)
        if not tool_calls:
            break

        for tool_call in tool_calls:
            stats["tool_calls"] += 1
            fn_name = getattr(tool_call.function, "name", "")
            raw_args = getattr(tool_call.function, "arguments", "")
            parsed_args, parse_err = _parse_tool_args(raw_args)
            if parse_err is not None or parsed_args is None:
                stats["tool_failures"] += 1
                result = f"Error: {parse_err}"
            else:
                try:
                    result = await base.execute_tool(fn_name, parsed_args, tool_owner)
                    if isinstance(result, str) and result.startswith("Error"):
                        stats["tool_failures"] += 1
                except Exception as exc:
                    logger.exception("Tool %s crashed for owner=%s", fn_name, tool_owner)
                    stats["tool_failures"] += 1
                    result = f"Error executing tool {fn_name}: {exc}"

            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": str(result),
                }
            )

    return stats
