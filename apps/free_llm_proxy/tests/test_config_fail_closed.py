"""Fail-closed configuration tests for the Free LLM Proxy."""

import importlib

import pytest


def test_config_fails_closed_without_master_key(monkeypatch):
    """The proxy must refuse to start without FREE_PROXY_MASTER_KEY.

    The MASTER_KEY guards paid LLM spend, so a missing key must fail closed via a
    RuntimeError rather than falling back to a default/predictable key. The test
    conftest sets the key at import time, so this test removes it, neutralizes
    .env loading, reloads the config module, and asserts the raise. State is restored
    afterwards so sibling tests are unaffected.
    """
    import apps.free_llm_proxy.config as config

    monkeypatch.delenv("FREE_PROXY_MASTER_KEY", raising=False)
    # Neutralize .env so the app-directory file cannot re-provide the key.
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **k: None)

    try:
        with pytest.raises(RuntimeError, match="FREE_PROXY_MASTER_KEY must be set"):
            importlib.reload(config)
    finally:
        # Restore a valid module state for any subsequent tests in this worker.
        monkeypatch.setenv("FREE_PROXY_MASTER_KEY", "sk-test-master-key")
        importlib.reload(config)

    assert config.MASTER_KEY, (
        "config.MASTER_KEY should be restored after fail-closed test"
    )
