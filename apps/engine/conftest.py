"""Shared root pytest fixtures enforcing hermeticity and zero-latency guards across all engine slices."""

import os
import socket
from unittest.mock import AsyncMock, patch

import pytest

# Strip proxy and outer git-hook env vars before test imports so tests cannot route through
# loopback proxies or mutate the parent repository's .git/config during pre-commit runs.
for _strip_var in (
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "ALL_PROXY",
    "http_proxy",
    "https_proxy",
    "all_proxy",
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_COMMON_DIR",
):
    os.environ.pop(_strip_var, None)

# Neutralize ambient Alpaca credentials before core.config runs load_dotenv(override=False)
# so live keys in apps/engine/.env never leak into hermetic tests or tracebacks.
for _alpaca_var in (
    "ALPACA_API_KEY",
    "ALPACA_SECRET_KEY",
    "ALPACA_API_KEY_ACC0002",
    "ALPACA_SECRET_KEY_ACC0002",
):
    os.environ[_alpaca_var] = ""
os.environ["ALPACA_ENABLED"] = "false"

_DUMMY_ENV_VARS = {
    "ARCHIVE_DB_URL": "https://mock.supabase.co",
    "ARCHIVE_DB_SERVICE_ROLE_KEY": "mock-key",
    "FMP_API_KEY": "mock-fmp-key",
    "OPENAI_API_KEY": "mock-openai-key",
    "ANTHROPIC_API_KEY": "mock-anthropic-key",
    "GEMINI_API_KEY": "mock-gemini-key",
    "DEEPSEEK_API_KEY": "mock-deepseek-key",
    "MINIMAX_API_KEY": "mock-minimax-key",
    "OPENROUTER_API_KEY": "mock-openrouter-key",
    "FRED_API_KEY": "mock-fred-key",
    "FREE_PROXY_MASTER_KEY": "mock-free-proxy-key",
}
for _env_name, _default_val in _DUMMY_ENV_VARS.items():
    if not os.getenv(_env_name):
        os.environ[_env_name] = _default_val

from trading.market_calendar import configure_market_calendar  # noqa: E402

_real_socket_connect = socket.socket.connect
_real_getaddrinfo = socket.getaddrinfo


@pytest.fixture(autouse=True)
def _reset_market_calendar():
    """Isolate the singleton market-calendar gate per test."""
    yield
    configure_market_calendar(None)


@pytest.fixture(autouse=True)
def reset_fmp_provider_cache():
    """Reset FMPProvider class cache between tests to avoid cross-test state leakage."""
    from execution.providers.fmp import FMPProvider

    FMPProvider._quarterly_metrics_supported = None
    yield
    FMPProvider._quarterly_metrics_supported = None


@pytest.fixture(autouse=True)
def reset_flatten_shortability_cache():
    """Clear the flatten's process-wide shortability cache between tests."""
    from execution import flatten

    flatten._SHORTABLE_CACHE.clear()
    yield
    flatten._SHORTABLE_CACHE.clear()


@pytest.fixture(autouse=True, scope="session")
def block_external_network_calls():
    """Block external socket connections and DNS resolution while allowing loopback and unix IPC."""

    def guarded_connect(self, address):
        if isinstance(address, str) or address[0] in ("127.0.0.1", "::1", "localhost"):
            return _real_socket_connect(self, address)
        raise RuntimeError(f"External network connection blocked during test: attempted {address}")

    def guarded_getaddrinfo(host, port, *args, **kwargs):
        if host in ("127.0.0.1", "::1", "localhost", None):
            return _real_getaddrinfo(host, port, *args, **kwargs)
        raise RuntimeError(f"External DNS resolution blocked during test: attempted {host}:{port}")

    socket.socket.connect = guarded_connect
    socket.getaddrinfo = guarded_getaddrinfo
    yield
    socket.socket.connect = _real_socket_connect
    socket.getaddrinfo = _real_getaddrinfo


@pytest.fixture(autouse=True)
def hermetic_memory_store_embeddings():
    """Provide deterministic mock embeddings at the memory.store boundary."""
    with (
        patch("memory.store.get_embedding", return_value=[0.1] * 768),
        patch("memory.store.get_embeddings_batch", return_value=[[0.1] * 768]),
        patch("analysis.consensus.get_embedding", return_value=[0.1] * 768),
    ):
        yield


@pytest.fixture(autouse=True)
def hermetic_massive_rate_limiter():
    """Bypass Massive options token-bucket wait in hermetic tests."""
    from execution.providers.massive import _MASSIVE_LIMITER

    orig_acquire = _MASSIVE_LIMITER.acquire
    _MASSIVE_LIMITER.acquire = AsyncMock(return_value=None)
    yield
    _MASSIVE_LIMITER.acquire = orig_acquire


@pytest.fixture(autouse=True)
def isolate_gmail_test_env(monkeypatch):
    """Isolate ambient Gmail IMAP credentials during tests."""
    monkeypatch.setattr("ingest.newsletter.GMAIL_EMAIL", None)
    monkeypatch.setattr("ingest.newsletter.GMAIL_APP_PASSWORD", None)
    monkeypatch.setattr("core.config.GMAIL_EMAIL", None)
    monkeypatch.setattr("core.config.GMAIL_APP_PASSWORD", None)
    monkeypatch.delenv("GMAIL_EMAIL", raising=False)
    monkeypatch.delenv("GMAIL_APP_PASSWORD", raising=False)
