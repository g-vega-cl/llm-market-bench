"""Environment-driven settings for the Grok CLI gateway.

The gateway is a local, single-tenant bridge: it puts an OpenAI-compatible HTTP
face on the ``grok`` CLI, which authenticates with the host user's Grok login
(``~/.grok/auth.json``). There is deliberately no API-key path of its own — a
console API key is billed per token on a separate ledger and would defeat the
point of using plan usage.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

# The models a Plus seat can actually reach through Grok Build. Anything else is
# rejected rather than silently downgraded.
DEFAULT_MODELS = ("grok-4.7", "grok-4.6", "grok-4.5", "composer-2.5")

# Mutating tools are removed so a chat request can never touch the sandbox, let
# alone anything outside it. Belt and braces with --permission-mode plan.
DEFAULT_DISALLOWED_TOOLS = (
    "run_terminal_command",
    "write",
    "search_replace",
    "Delete",
    "spawn_subagent",
    # Media generation and generic tool invocation would also let a chat turn
    # act on the host or reach an MCP server.
    "image_gen",
    "image_edit",
    "image_to_video",
    "reference_to_video",
    "use_tool",
    "search_tool",
)

# Effort levels the CLI accepts on this plan. It does not reject the others, and
# nothing in its output echoes the value, so an unknown level is a caller error
# here rather than a silent no-op.
EFFORT_LEVELS = ("low", "medium", "high", "xhigh")

# Credentials that would move the CLI onto a metered API ledger or another
# vendor's bill. Stripped from the child environment so the cached plan login is
# always the auth method.
STRIPPED_ENV = (
    "GROK_GATEWAY_TOKEN",
    "XAI_API_KEY",
    "CURSOR_API_KEY",
    "GROK_API_KEY",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "GOOGLE_API_KEY",
)


class SettingsError(RuntimeError):
    """Raised when the gateway is misconfigured; always fatal at startup."""


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    return float(raw) if raw else default


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    return int(raw) if raw else default


def _env_csv(name: str, default: tuple[str, ...]) -> tuple[str, ...]:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    return tuple(part.strip() for part in raw.split(",") if part.strip())


def _default_sandbox() -> Path:
    return Path.home() / ".local/share/grok-cli-gateway/sandbox"


@dataclass(frozen=True)
class Settings:
    token: str
    grok_bin: str = "grok"
    host: str = "127.0.0.1"
    port: int = 8788
    sandbox_dir: Path = field(default_factory=_default_sandbox)
    timeout_seconds: float = 40.0
    queue_timeout_seconds: float = 5.0
    max_concurrent: int = 1
    model_allowlist: tuple[str, ...] = DEFAULT_MODELS
    default_model: str = DEFAULT_MODELS[0]
    disallowed_tools: tuple[str, ...] = DEFAULT_DISALLOWED_TOOLS
    models_ttl_seconds: float = 600.0
    max_prompt_chars: int = 200_000

    @classmethod
    def from_env(cls) -> Settings:
        token = os.environ.get("GROK_GATEWAY_TOKEN", "").strip()
        if not token:
            # Fail closed: the token is the only thing keeping a paid,
            # plan-funded endpoint off the network, so never invent a default.
            raise SettingsError(
                "GROK_GATEWAY_TOKEN must be set (refusing to start without it)"
            )
        if not token.isascii():
            # The proxy compares with secrets.compare_digest, which raises
            # TypeError on non-ASCII — every request would 500 instead of 401.
            raise SettingsError("GROK_GATEWAY_TOKEN must be ASCII")
        sandbox = os.environ.get("GROK_GATEWAY_SANDBOX", "").strip()
        models = _env_csv("GROK_GATEWAY_MODELS", DEFAULT_MODELS)
        default_model = os.environ.get("GROK_GATEWAY_DEFAULT_MODEL", "").strip() or models[0]
        if default_model not in models:
            raise SettingsError(
                f"GROK_GATEWAY_DEFAULT_MODEL {default_model!r} is not in GROK_GATEWAY_MODELS"
            )
        return cls(
            token=token,
            grok_bin=os.environ.get("GROK_BIN", "").strip() or "grok",
            host=os.environ.get("GROK_GATEWAY_HOST", "").strip() or "127.0.0.1",
            port=_env_int("GROK_GATEWAY_PORT", 8788),
            sandbox_dir=Path(sandbox).expanduser() if sandbox else _default_sandbox(),
            timeout_seconds=_env_float("GROK_GATEWAY_TIMEOUT_SECONDS", 40.0),
            queue_timeout_seconds=_env_float("GROK_GATEWAY_QUEUE_TIMEOUT_SECONDS", 5.0),
            max_concurrent=max(1, _env_int("GROK_GATEWAY_MAX_CONCURRENT", 1)),
            model_allowlist=models,
            default_model=default_model,
            disallowed_tools=_env_csv("GROK_GATEWAY_DISALLOWED_TOOLS", DEFAULT_DISALLOWED_TOOLS),
            models_ttl_seconds=_env_float("GROK_GATEWAY_MODELS_TTL_SECONDS", 600.0),
            max_prompt_chars=_env_int("GROK_GATEWAY_MAX_PROMPT_CHARS", 200_000),
        )


def child_env(base: dict[str, str] | None = None) -> dict[str, str]:
    """Environment for the CLI subprocess: the host's, minus metered credentials."""
    env = dict(os.environ if base is None else base)
    for name in STRIPPED_ENV:
        env.pop(name, None)
    return env
