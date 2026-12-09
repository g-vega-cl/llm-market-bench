"""Tool enforcement, history scanning, portfolio ownership validation, and attribution tracing vertical slice island."""

import json
import logging
import re
from typing import Any

from core.llm.analysis_pipeline.prompt_assembly import extract_held_tickers

logger = logging.getLogger("engine")

# "BUY CALCULATION COMPLETE for XLB: ... Recommended BUY Quantity: 20 shares ..."
_TOOL_QUANTITY_RE = re.compile(
    r"(BUY|SELL) CALCULATION COMPLETE for ([A-Z][A-Z0-9.\-]*):.*?Recommended \1 Quantity:\s*(\d+)",
    re.S,
)


def _iter_message_text(messages: list) -> list[str]:
    """Yield every string in a provider message history (str content, text blocks, tool results).

    Providers nest tool output differently: OpenAI/DeepSeek use ``{"role": "tool", "content": str}``,
    Anthropic ``{"type": "tool_result", "content": str}``, Gemini ``{"function_response": {...}}``.
    Walking all string leaves covers each shape with one rule.
    """
    texts: list[str] = []

    def walk(value: Any) -> None:
        if isinstance(value, str):
            texts.append(value)
        elif isinstance(value, dict):
            for item in value.values():
                walk(item)
        elif isinstance(value, list | tuple):
            for item in value:
                walk(item)

    for message in messages:
        walk(message)
    return texts


def extract_tool_recommended_quantity(messages: list, ticker: str, signal: str) -> int | None:
    """Return the share count the quantity tool last recommended for ``ticker`` and ``signal``.

    Tool results are not persisted as rows, but they are in the conversation history the model saw.
    """
    ticker = ticker.strip().upper()
    signal = signal.strip().upper()
    found = None
    for text in _iter_message_text(messages):
        for side, call_ticker, quantity in _TOOL_QUANTITY_RE.findall(text):
            if side == signal and call_ticker == ticker:
                found = int(quantity)
    return found


def _extract_dict_tool_calls(tool_calls: list) -> list[tuple[Any, Any]]:
    """Extract (name, arguments) pairs from a list of tool_call dicts or objects."""
    calls = []
    for tc in tool_calls:
        if isinstance(tc, dict):
            func = tc.get("function", {})
            if isinstance(func, dict):
                calls.append((func.get("name"), func.get("arguments", "{}")))
            else:
                calls.append((getattr(func, "name", None), getattr(func, "arguments", "{}")))
        else:
            func = getattr(tc, "function", None)
            if func is not None:
                calls.append((getattr(func, "name", None), getattr(func, "arguments", "{}")))
    return calls


def _extract_calls_from_dict(value: dict) -> list[tuple[Any, Any]]:
    """Extract tool calls from a dict message or content block."""
    calls = []
    tool_calls = value.get("tool_calls")
    if tool_calls:
        calls.extend(_extract_dict_tool_calls(tool_calls))

    for key in ("content", "parts"):
        sub_items = value.get(key)
        if isinstance(sub_items, list):
            for part in sub_items:
                calls.extend(_extract_tool_calls_from_value(part))

    if value.get("type") in {"tool_use", "function_call", "functionCall"}:
        if "name" in value:
            calls.append((value.get("name"), value.get("input", value.get("arguments", {}))))
        elif "function" in value:
            func = value.get("function", {})
            if isinstance(func, dict):
                calls.append((func.get("name"), func.get("arguments", "{}")))

    return calls


def _extract_calls_from_object(value: Any) -> list[tuple[Any, Any]]:
    """Extract tool calls from an SDK message or content object."""
    calls = []
    tool_calls = getattr(value, "tool_calls", None)
    if tool_calls:
        for tc in tool_calls:
            func = getattr(tc, "function", None)
            if func is not None:
                calls.append((getattr(func, "name", None), getattr(func, "arguments", "{}")))

    parts = getattr(value, "parts", None)
    if parts:
        for part in parts:
            for attr in ("function_call", "tool_call"):
                call_obj = getattr(part, attr, None)
                if call_obj is not None:
                    calls.append(
                        (
                            getattr(call_obj, "name", None),
                            getattr(call_obj, "args", getattr(call_obj, "arguments", {})),
                        )
                    )

    content = getattr(value, "content", None)
    if isinstance(content, list):
        for part in content:
            calls.extend(_extract_tool_calls_from_value(part))

    if getattr(value, "type", None) in {"tool_use", "function_call", "functionCall"}:
        name = getattr(value, "name", None)
        args = getattr(value, "input", getattr(value, "arguments", {}))
        if name is not None:
            calls.append((name, args))

    return calls


def _extract_tool_calls_from_value(value: Any) -> list[tuple[Any, Any]]:
    """Extract all (tool_name, args) tuples from a message or content value."""
    if value is None:
        return []
    if isinstance(value, dict):
        return _extract_calls_from_dict(value)
    return _extract_calls_from_object(value)


def _parse_call_args_dict(args: Any) -> dict | None:
    """Parse tool arguments into a dictionary if possible."""
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except Exception:
            return None
    return args if isinstance(args, dict) else None


def scan_history_for_tools(messages: list, ticker: str) -> dict[str, bool]:
    """Scan message history for quantity calculation tool calls related to a specific ticker.

    Supports OpenAI tool_calls, Anthropic content blocks, and Gemini function calls.
    """
    ticker = ticker.strip().upper()
    buy_tool_found = False
    sell_tool_found = False

    for message in messages:
        for name, args in _extract_tool_calls_from_value(message):
            if not name:
                continue
            args_dict = _parse_call_args_dict(args)
            if not args_dict:
                continue
            call_ticker = str(args_dict.get("ticker", "")).strip().upper()
            if call_ticker != ticker:
                continue
            if name == "calculate_buy_quantity":
                buy_tool_found = True
                logger.debug("Confirmed 'calculate_buy_quantity' call for %s in history.", ticker)
            elif name == "calculate_sell_quantity":
                sell_tool_found = True
                logger.debug("Confirmed 'calculate_sell_quantity' call for %s in history.", ticker)

    return {"buy_tool_found": buy_tool_found, "sell_tool_found": sell_tool_found}


def get_history_tool_calls_diagnostic(messages: list) -> list[str]:
    """Extract a diagnostic summary list of all tool calls made in the message history."""
    tool_calls = []
    for message in messages:
        for name, args in _extract_tool_calls_from_value(message):
            if name:
                args_str = str(args).strip().replace("\n", " ")
                tool_calls.append(f"{name}({args_str})")
    return tool_calls


def detect_missing_tool_decisions(final_resp: Any, unflattened_messages: list) -> list:
    """Identify BUY or SELL decisions that are missing required quantity calculation tool calls."""
    if not hasattr(final_resp, "decisions"):
        return []

    missing = []
    for d in final_resp.decisions:
        if d.signal in ["BUY", "SELL"]:
            results = scan_history_for_tools(unflattened_messages, d.ticker)
            if (d.signal == "BUY" and not results["buy_tool_found"]) or (
                d.signal == "SELL" and not results["sell_tool_found"]
            ):
                missing.append(d)

    return missing


def build_tool_correction_message(missing_decisions: list) -> dict[str, str]:
    """Build user correction message prompting the agent to execute missing mandatory tool calls."""
    correction_lines = []
    for d in missing_decisions:
        tool_name = "calculate_buy_quantity" if d.signal == "BUY" else "calculate_sell_quantity"
        correction_lines.append(
            f"- You recommended {d.signal} {d.ticker} but did NOT call `{tool_name}`. "
            f"You MUST call `{tool_name}(ticker='{d.ticker}', percentage=...)` NOW before providing your final response. "
            f"Your trade will be REJECTED if this tool call is missing."
        )

    return {
        "role": "user",
        "content": (
            "CORRECTION REQUIRED: The following trades are missing mandatory tool calls:\n"
            + "\n".join(correction_lines)
            + "\nPlease execute the required tool calls NOW, then re-output your complete decisions JSON."
        ),
    }


def enforce_tool_call_history(
    final_resp: Any,
    unflattened_messages: list,
    provider: str,
    model_name: str,
) -> None:
    """Audit decisions against actual message history and override self-reported tool calls."""
    if not hasattr(final_resp, "decisions"):
        return

    for decision in final_resp.decisions:
        if decision.signal in ["BUY", "SELL"]:
            results = scan_history_for_tools(unflattened_messages, decision.ticker)
            calls_found = get_history_tool_calls_diagnostic(unflattened_messages)

            if decision.signal == "BUY":
                was_self_reported = decision.buy_tool_called
                decision.buy_tool_called = results["buy_tool_found"]

                if was_self_reported and not results["buy_tool_found"]:
                    logger.warning(
                        "[%s/%s] HARD ENFORCEMENT: Agent claimed buy tool was called for %s but it was NOT found in history. "
                        "Total messages in history: %d. Tools called: %s. Rejecting trade.",
                        provider,
                        model_name,
                        decision.ticker,
                        len(unflattened_messages),
                        calls_found,
                    )
                elif not results["buy_tool_found"]:
                    logger.warning(
                        "[%s/%s] HARD ENFORCEMENT: Agent recommended BUY for %s without executing 'calculate_buy_quantity' tool. "
                        "Total messages in history: %d. Tools called: %s. Rejecting trade.",
                        provider,
                        model_name,
                        decision.ticker,
                        len(unflattened_messages),
                        calls_found,
                    )

            elif decision.signal == "SELL":
                was_self_reported = decision.sell_tool_called
                decision.sell_tool_called = results["sell_tool_found"]

                if was_self_reported and not results["sell_tool_found"]:
                    logger.warning(
                        "[%s/%s] HARD ENFORCEMENT: Agent claimed sell tool was called for %s but it was NOT found in history. "
                        "Total messages in history: %d. Tools called: %s. Rejecting trade.",
                        provider,
                        model_name,
                        decision.ticker,
                        len(unflattened_messages),
                        calls_found,
                    )
                elif not results["sell_tool_found"]:
                    logger.warning(
                        "[%s/%s] HARD ENFORCEMENT: Agent recommended SELL for %s without executing 'calculate_sell_quantity' tool. "
                        "Total messages in history: %d. Tools called: %s. Rejecting trade.",
                        provider,
                        model_name,
                        decision.ticker,
                        len(unflattened_messages),
                        calls_found,
                    )

            # Capture what the tool actually recommended so execution can size from it and
            # report any diff against the fill (tool results live only in message history).
            decision._tool_quantity = extract_tool_recommended_quantity(
                unflattened_messages, decision.ticker, decision.signal
            )


def validate_portfolio_holdings(
    final_resp: Any,
    portfolio_context: str,
    provider: str,
    model_name: str,
) -> None:
    """Pre-analysis portfolio validation: convert SELL signals for non-held tickers to HOLD."""
    if not hasattr(final_resp, "decisions"):
        return

    held_tickers = extract_held_tickers(portfolio_context)
    held_tickers_upper = [t.upper() for t in held_tickers]
    validated_decisions = []

    for decision in final_resp.decisions:
        if decision.signal == "SELL" and decision.ticker.upper() not in held_tickers_upper:
            logger.warning(
                "[%s/%s] PRE-ANALYSIS VALIDATION: SELL signal for %s rejected - ticker not in portfolio. Held: %s",
                provider,
                model_name,
                decision.ticker,
                held_tickers,
            )
            decision.signal = "HOLD"
            decision.reasoning = (
                f"REJECTED_OWNERSHIP: Attempted to sell {decision.ticker} but ticker is not held. "
                f"Original reasoning: {decision.reasoning[:200]}"
            )
        validated_decisions.append(decision)

    final_resp.decisions = validated_decisions


def attach_attribution_trace(final_resp: Any, chunks: list[dict], unflattened_messages: list) -> None:
    """Attach execution trace to decisions for factual attribution logging."""
    if hasattr(final_resp, "decisions") and final_resp.decisions:
        from attribution.trace import attach_trace_to_decisions, build_execution_trace

        trace = build_execution_trace(chunks, unflattened_messages)
        attach_trace_to_decisions(final_resp.decisions, trace)
