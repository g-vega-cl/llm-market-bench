"""Subprocess runner for the Grok Build CLI.

One request is one ``grok`` process: the CLI has no chat endpoint, so the
gateway owns process lifetime, the deadline, and the error mapping that the
proxy's circuit breaker reads (HTTP status codes, never free-form text).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import re
import shutil
import tempfile
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from apps.grok_cli_gateway.settings import Settings, child_env

# The CLI reports quota problems on stderr and exits nonzero. These markers map
# that to 429 so the proxy cools the provider down instead of retrying a paid,
# pool-draining call.
RATE_LIMIT_MARKERS = (
    "rate limit",
    "rate-limit",
    "usage limit",
    "quota",
    "too many requests",
    "resets at",
    "out of usage",
)
# A bare "429" substring appears in ordinary log noise, so the numeric status
# only counts when it sits next to a word that means throttling.
RATE_LIMIT_STATUS = re.compile(r"\b429\b")
RATE_LIMIT_CONTEXT = ("rate", "limit", "quota", "retry", "throttl")

MODEL_LINE = re.compile(r"^\s*[*+-]\s+([A-Za-z0-9][A-Za-z0-9._:-]+)")
STOP_REASONS = {
    "end_turn": "stop",
    "stop": "stop",
    "stop_sequence": "stop",
    "max_tokens": "length",
    "max_output_tokens": "length",
    "length": "length",
    "refusal": "content_filter",
    "content_filter": "content_filter",
}
STDERR_TAIL_CHARS = 600


class GatewayError(Exception):
    """An error that becomes a specific HTTP status at the gateway boundary."""

    def __init__(self, status: int, message: str, code: str = "upstream_error"):
        super().__init__(message)
        self.status = status
        self.message = message
        self.code = code


@dataclass
class Usage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    reasoning_tokens: int | None = None

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    def as_openai(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
        }
        if self.reasoning_tokens is not None:
            payload["completion_tokens_details"] = {"reasoning_tokens": self.reasoning_tokens}
        return payload


@dataclass
class RunResult:
    text: str = ""
    thinking: str = ""
    usage: Usage = field(default_factory=Usage)
    finish_reason: str = "stop"
    session_id: str | None = None
    model: str | None = None


@dataclass(frozen=True)
class Delta:
    """An incremental text or thinking chunk emitted before RunResult."""

    kind: str
    text: str


def build_argv(
    settings: Settings,
    model: str,
    prompt_file: Path,
    run_dir: Path,
    effort: str | None = None,
) -> list[str]:
    argv = [
        settings.grok_bin,
        "--no-auto-update",
        "--prompt-file",
        str(prompt_file),
        "--output-format",
        "streaming-json",
        "--include-partial-messages",
        "--cwd",
        str(run_dir),
        "--permission-mode",
        "plan",
        "--disable-web-search",
        "--model",
        model,
    ]
    if settings.disallowed_tools:
        argv += ["--disallowed-tools", ",".join(settings.disallowed_tools)]
    if effort:
        argv += ["--reasoning-effort", effort]
    return argv


def _apply_usage(result: RunResult, raw: dict[str, Any]) -> None:
    prompt = raw.get("input_tokens", raw.get("inputTokens"))
    completion = raw.get("output_tokens", raw.get("outputTokens"))
    reasoning = raw.get("reasoning_tokens", raw.get("reasoningTokens"))
    if isinstance(prompt, int):
        result.usage.prompt_tokens = prompt
    if isinstance(completion, int):
        result.usage.completion_tokens = completion
    if isinstance(reasoning, int):
        result.usage.reasoning_tokens = reasoning


def _map_stop(raw: Any) -> str:
    if not isinstance(raw, str):
        return "stop"
    return STOP_REASONS.get(raw, "stop")


def _read_stderr(path: Path) -> str:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return text.strip()[-STDERR_TAIL_CHARS:]


def _failure(status: int, detail: str, code: str) -> GatewayError:
    return GatewayError(status, detail or "grok cli failed", code)


def _classify_failure(stderr: str, returncode: int | None) -> GatewayError:
    lowered = stderr.lower()
    throttled = any(marker in lowered for marker in RATE_LIMIT_MARKERS) or (
        RATE_LIMIT_STATUS.search(lowered) is not None
        and any(word in lowered for word in RATE_LIMIT_CONTEXT)
    )
    if throttled:
        return _failure(429, stderr, "rate_limited")
    return _failure(502, f"grok cli exited {returncode}: {stderr}", "cli_failed")


def _new_run_dir(settings: Settings) -> Path:
    settings.sandbox_dir.mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix="run-", dir=str(settings.sandbox_dir)))


def _absorb(event: dict[str, Any], result: RunResult) -> Delta | None:
    """Folds one CLI event into ``result``; returns a delta when there is one."""
    kind = event.get("type")
    if kind in {"text", "thought"}:
        data = event.get("data")
        if isinstance(data, str) and data:
            if kind == "text":
                result.text += data
            else:
                result.thinking += data
            return Delta(kind, data)
        return None
    if kind == "usage":
        raw_usage = event.get("usage")
        if isinstance(raw_usage, dict):
            _apply_usage(result, raw_usage)
        return None
    if kind == "end":
        session = event.get("sessionId") or event.get("session_id")
        if isinstance(session, str):
            result.session_id = session
        raw_usage = event.get("usage")
        if isinstance(raw_usage, dict):
            _apply_usage(result, raw_usage)
        result.finish_reason = _map_stop(event.get("stopReason"))
        model_usage = event.get("modelUsage")
        if isinstance(model_usage, dict) and len(model_usage) == 1:
            result.model = next(iter(model_usage))
    return None


def _finalise(
    error_event: str | None,
    end_event: dict[str, Any] | None,
    returncode: int | None,
    stderr: str,
) -> None:
    """Raises the mapped failure for anything that is not a clean result."""
    if error_event:
        raise _classify_failure(f"{error_event} {stderr}".strip(), returncode or 1)
    if end_event is None:
        raise _classify_failure(stderr, returncode or 1)
    if end_event.get("is_error") or returncode != 0:
        detail = str(end_event.get("result") or "") + " " + stderr
        raise _classify_failure(detail.strip(), returncode)


async def _events(
    stream: asyncio.StreamReader, deadline: float
) -> AsyncIterator[dict[str, Any]]:
    """Parses the CLI's NDJSON events until EOF or the deadline."""
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise GatewayError(504, "grok cli exceeded the gateway timeout", "timeout")
        try:
            line = await asyncio.wait_for(stream.readline(), timeout=remaining)
        except TimeoutError as exc:
            raise GatewayError(
                504, "grok cli exceeded the gateway timeout", "timeout"
            ) from exc
        except ValueError as exc:
            # readline() raises ValueError past the stream limit; a single
            # oversized event must not surface as a 500.
            raise GatewayError(502, "grok cli event too large", "event_too_large") from exc
        if not line:
            return
        stripped = line.strip()
        if not stripped:
            continue
        try:
            event = json.loads(stripped)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict):
            yield event


async def run(
    settings: Settings,
    model: str,
    prompt: str,
    effort: str | None = None,
) -> AsyncIterator[Delta | RunResult]:
    """Streams deltas for one completion, then the final RunResult.

    ``prompt`` is already flattened: the caller must build it before it decides
    to start a response, so an unusable prompt is a 400 and not a 200 with an
    empty body.

    Raises GatewayError for anything the caller must see as an HTTP error.
    """
    run_dir: Path | None = None
    stderr_handle = None
    proc: asyncio.subprocess.Process | None = None
    try:
        run_dir = _new_run_dir(settings)
        stdout_stderr = run_dir / "stderr.log"
        prompt_file = run_dir / "prompt.txt"
        prompt_file.write_text(prompt, encoding="utf-8")
        prompt_file.chmod(0o600)
        stderr_handle = open(stdout_stderr, "wb")  # noqa: SIM115 - closed in finally
        try:
            proc = await asyncio.create_subprocess_exec(
                *build_argv(settings, model, prompt_file, run_dir, effort),
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=stderr_handle,
                cwd=str(run_dir),
                env=child_env(),
                limit=2**20,
            )
        except OSError as exc:
            # A wrong GROK_BIN (systemd's PATH has no ~/.local/bin) must look
            # like an upstream failure, not a 500 with a traceback.
            raise GatewayError(502, f"cannot start grok cli: {exc}", "cli_unavailable") from exc
        assert proc.stdout is not None  # guaranteed by stdout=PIPE
        deadline = time.monotonic() + settings.timeout_seconds
        result = RunResult(model=model)
        end_event: dict[str, Any] | None = None
        error_event: str | None = None

        async for event in _events(proc.stdout, deadline):
            if error_event:
                continue  # drain stdout so the process can exit cleanly
            kind = event.get("type")
            if kind == "error":
                error_event = str(event.get("message") or event.get("error") or "cli error")
                continue
            delta = _absorb(event, result)
            if kind == "end":
                end_event = event
            if delta is not None:
                yield delta

        returncode = await proc.wait()
        stderr = _read_stderr(stdout_stderr)

        _finalise(error_event, end_event, returncode, stderr)
        if not result.text:
            raise GatewayError(502, "grok cli returned no text", "empty_response")
        yield result
    finally:
        if stderr_handle is not None:
            stderr_handle.close()
        if proc is not None and proc.returncode is None:
            proc.kill()
            with contextlib.suppress(TimeoutError, ProcessLookupError):
                await asyncio.wait_for(proc.wait(), timeout=5)
        if run_dir is not None:
            shutil.rmtree(run_dir, ignore_errors=True)


async def available_models(settings: Settings) -> list[str]:
    """Asks the CLI which models the signed-in account can reach."""
    proc = await asyncio.create_subprocess_exec(
        settings.grok_bin,
        "models",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=child_env(),
        limit=2**20,
    )
    try:
        # Below the proxy's 45s paid-attempt budget: a hung catalog must not hold
        # a dispatch past the caller's deadline.
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=30.0)
    except TimeoutError as exc:
        proc.kill()
        with contextlib.suppress(TimeoutError, ProcessLookupError):
            await asyncio.wait_for(proc.wait(), timeout=5)
        raise GatewayError(504, "grok models timed out", "timeout") from exc
    if proc.returncode != 0:
        raise _classify_failure(
            stderr.decode("utf-8", "replace").strip(), proc.returncode
        )
    found: list[str] = []
    for line in stdout.decode("utf-8", "replace").splitlines():
        match = MODEL_LINE.match(line)
        if match:
            found.append(match.group(1))
    allowed = [m for m in found if m in settings.model_allowlist]
    if not allowed:
        raise GatewayError(502, "grok cli reported no allowed models", "no_models")
    return allowed
