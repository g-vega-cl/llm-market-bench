"""MiniMax LLM client for market sentiment analysis."""

import json
import logging
import re
import time
from collections.abc import Mapping
from typing import Any, Literal

import httpx

from core import config

logger = logging.getLogger("engine")


def _closing_suffix(text: str) -> str:
    """Return the characters required to close a truncated JSON fragment.

    Walks the fragment with a minimal tokenizer (escaped quotes included) and
    returns the quote + closing brackets needed to make it syntactically
    complete. An empty string means the fragment is already balanced.
    """
    in_string = False
    escaped = False
    stack: list[str] = []
    for ch in text:
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch in "{[":
            stack.append("}" if ch == "{" else "]")
        elif ch in "}]" and stack:
            stack.pop()
    if not in_string and not stack:
        return ""
    return ('"' if in_string else "") + "".join(reversed(stack))


def _last_comma_outside_string(text: str) -> int:
    """Index of the last comma at the top level of the object, or -1."""
    in_string = False
    escaped = False
    depth = 0
    last = -1
    for index, ch in enumerate(text):
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch in "{[":
            depth += 1
        elif ch in "}]":
            depth -= 1
        elif ch == "," and depth == 1:
            last = index
    return last


def _value_matches(value: Any, expected: type) -> bool:
    """Type check that treats JSON numbers as int-or-float (never bool)."""
    if expected in (int, float):
        return isinstance(value, int | float) and not isinstance(value, bool)
    return isinstance(value, expected)


def _has_required_members(parsed: Mapping[str, Any], required: Mapping[str, type]) -> bool:
    """True when every required key is present with its expected type."""
    return all(key in parsed and _value_matches(parsed[key], expected) for key, expected in required.items())


def _salvage_truncated_json_object(text: str, required: Mapping[str, type]) -> dict[str, Any] | None:
    """Recover the leading members of a response cut off by the completion ceiling.

    The member the cut landed in is always discarded before the fragment is
    closed, so a truncated number or ticker can never be read as a complete
    value. The survivors must also carry every key in ``required`` with the
    expected Python type; anything less returns None so the caller fails loudly
    instead of persisting a prediction built from defaults.
    """
    body = text.strip()
    if not body.startswith("{"):
        return None
    if not _closing_suffix(body):
        return None  # balanced fragment: not a truncation, not ours to repair

    for _ in range(3):
        cut = _last_comma_outside_string(body)
        if cut <= 1:
            return None
        body = body[:cut]
        suffix = _closing_suffix(body)
        if not suffix:
            return None
        try:
            parsed = json.loads(body + suffix, strict=False)
        except json.JSONDecodeError:
            continue
        if not isinstance(parsed, dict):
            return None
        complete = _has_required_members(parsed, required)
        return parsed if complete else None
    return None


class MiniMaxClient:
    """Async client for MiniMax Text Chat API.

    API Docs: https://platform.minimax.io/docs/llms.txt
    Endpoint: POST https://api.minimax.io/v1/text/chatcompletion_v2
    """

    BASE_URL = "https://api.minimax.io/v1/text/chatcompletion_v2"
    TIMEOUT = 120.0

    def __init__(self, api_key: str | None = None):
        """Initialize MiniMax client.

        Args:
            api_key: MiniMax API key. Defaults to MINIMAX_API_KEY from config.
        """
        self.api_key = api_key or config.MINIMAX_API_KEY
        if not self.api_key:
            raise ValueError("MINIMAX_API_KEY is required")
        self._client: httpx.AsyncClient | None = None

    async def _get_client(self) -> httpx.AsyncClient:
        """Get or create HTTP client."""
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                timeout=self.TIMEOUT,
            )
        return self._client

    async def close(self):
        """Close the HTTP client."""
        if self._client and not self._client.is_closed:
            await self._client.aclose()
            self._client = None

    async def chat(
        self,
        messages: list[dict[str, str]],
        model: str | None = None,
        temperature: float = 0.7,
        max_completion_tokens: int = 4096,
        stream: bool = False,
        response_format: dict[str, Any] | None = None,
        reasoning_effort: str | None = None,
    ) -> dict[str, Any]:
        """Send a chat completion request to MiniMax.

        Args:
            messages: List of message dicts with 'role' and 'content'.
            model: Model ID (defaults to MINIMAX_MODEL from config).
            temperature: Randomness (0, 1].
            max_completion_tokens: Max response length, thinking tokens included.
            stream: Whether to use streaming.
            response_format: Optional structured-output hint.
            reasoning_effort: Thinking depth for reasoning models ('low' to 'max').
                The API defaults to 'max', and those tokens count toward
                ``max_completion_tokens`` — an unbounded default is what makes an
                8192 ceiling return ``finish_reason: length`` with empty content.

        Returns:
            Parsed JSON response from MiniMax API.

        Raises:
            httpx.HTTPStatusError: On API errors.
            ValueError: On malformed responses.
        """
        client = await self._get_client()
        if model is None:
            model = config.MINIMAX_MODEL

        payload = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_completion_tokens,
            "max_completion_tokens": max_completion_tokens,
            "stream": stream,
        }
        if response_format:
            payload["response_format"] = response_format
        if reasoning_effort:
            payload["reasoning_effort"] = reasoning_effort

        start_time = time.time()
        try:
            response = await client.post(self.BASE_URL, json=payload)
            response.raise_for_status()
        except httpx.HTTPStatusError as e:
            try:
                error_body = e.response.json()
            except Exception:
                error_body = e.response.text
            logger.error(
                "MiniMax API HTTP error %d: %s",
                e.response.status_code,
                error_body,
            )
            raise e

        elapsed_ms = int((time.time() - start_time) * 1000)

        data = response.json()

        # Check for MiniMax specific API error in base_resp or error
        if "base_resp" in data:
            base_resp = data["base_resp"]
            status_code = base_resp.get("status_code")
            status_msg = base_resp.get("status_msg")
            if status_code is not None and status_code != 0:
                err_msg = f"MiniMax API error in base_resp: status_code={status_code}, status_msg='{status_msg}'"
                logger.error(err_msg)
                raise ValueError(err_msg)

        if "error" in data:
            error_data = data["error"]
            err_msg = f"MiniMax API error: {error_data}"
            logger.error(err_msg)
            raise ValueError(err_msg)

        # Extract usage info if available
        usage = data.get("usage", {})
        input_tokens = usage.get("prompt_tokens")
        output_tokens = usage.get("completion_tokens")

        choices = data.get("choices", [])
        if not choices:
            logger.warning(
                "MiniMax API returned response with empty choices. Full response: %s",
                data,
            )
        message = (choices[0].get("message") or {}) if choices else {}

        return {
            "content": message.get("content", ""),
            "model": data.get("model"),
            "finish_reason": choices[0].get("finish_reason") if choices else None,
            "reasoning_chars": len(message.get("reasoning_content") or ""),
            "usage": {
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
            },
            "processing_time_ms": elapsed_ms,
            "raw_response": data,
        }

    async def chat_with_json_response(
        self,
        messages: list[dict[str, str]],
        model: str | None = None,
        temperature: float = 0.3,
        max_completion_tokens: int = 8192,
        reasoning_effort: Literal["low", "medium", "high", "xhigh", "max"] | None = None,
        required_keys: Mapping[str, type] | None = None,
    ) -> dict[str, Any]:
        """Send a chat request and parse JSON from the response content.

        This method extracts the JSON from the model's text response,
        making it easier to get structured data without requiring
        function calling / structured output modes.

        Args:
            messages: List of message dicts with 'role' and 'content'.
            model: Model ID (defaults to MINIMAX_MODEL from config).
            temperature: Lower temperature for more deterministic output.
            max_completion_tokens: Max response length, thinking tokens included.
            reasoning_effort: Thinking depth; the API default is 'max', whose
                tokens are billed against ``max_completion_tokens``.
            required_keys: Mapping of key name to expected Python type for the
                schema the caller needs. A response cut off by the completion
                ceiling is only salvaged when this is supplied, and only if every
                listed key survives with the right type — otherwise it raises.
                Callers that pass nothing keep the strict original behaviour.

        Returns:
            Parsed JSON as a dictionary.

        Raises:
            ValueError: If response content is not valid JSON.
        """
        response = await self.chat(
            messages=messages,
            model=model,
            temperature=temperature,
            max_completion_tokens=max_completion_tokens,
            response_format={"type": "json_object"},
            reasoning_effort=reasoning_effort,
        )

        content = response.get("content") or ""
        content = content.strip()

        finish_reason = response.get("finish_reason")
        output_tokens = (response.get("usage") or {}).get("output_tokens")
        reasoning_chars = response.get("reasoning_chars", 0)

        if not content:
            raise ValueError(
                f"MiniMax returned empty content (finish_reason={finish_reason}, "
                f"output_tokens={output_tokens}, reasoning_chars={reasoning_chars})"
            )

        # Strip internal thinking tags if present (<think>...</think>)
        if "<think>" in content and "</think>" in content:
            content = re.sub(r"<think>.*?</think>", "", content, flags=re.DOTALL).strip()
        elif "<think>" in content:
            content = re.sub(r"^<think>.*?(?=\{)", "", content, flags=re.DOTALL).strip()

        # Try to extract JSON from markdown code blocks if present
        if "```" in content:
            match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", content, re.DOTALL)
            if match:
                content = match.group(1).strip()
            else:
                lines = content.split("\n")
                code_lines = [line for line in lines if not line.strip().startswith("```")]
                content = "\n".join(code_lines).strip()
        elif "{" in content and "}" in content:
            start = content.find("{")
            end = content.rfind("}") + 1
            content = content[start:end]

        try:
            parsed = json.loads(content, strict=False)
            return parsed
        except json.JSONDecodeError as e:
            # Only a response the completion ceiling actually cut is repaired, and
            # only for a caller that told us which schema it cannot do without.
            if finish_reason == "length" and required_keys:
                salvaged = _salvage_truncated_json_object(content, required_keys)
                if salvaged is not None:
                    logger.warning(
                        "Salvaged truncated MiniMax JSON (output_tokens=%s, reasoning_chars=%s): recovered keys=%s",
                        output_tokens,
                        reasoning_chars,
                        sorted(salvaged),
                    )
                    return salvaged

            yaml_parsed: dict[str, Any] | None = None
            try:
                import yaml

                candidate = yaml.safe_load(content)
                if isinstance(candidate, dict) and candidate:
                    yaml_parsed = candidate
            except Exception:
                yaml_parsed = None

            # A caller that supplied a schema must not have it satisfied by guessing.
            if yaml_parsed is not None and (not required_keys or _has_required_members(yaml_parsed, required_keys)):
                logger.info("Successfully recovered MiniMax response using YAML fallback parser.")
                return yaml_parsed

            logger.exception("Failed to parse JSON from MiniMax response: %s\nContent: %s", e, content[:500])
            raise ValueError(f"Invalid JSON response from MiniMax: {e}") from e

    async def __aenter__(self) -> "MiniMaxClient":
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        await self.close()
