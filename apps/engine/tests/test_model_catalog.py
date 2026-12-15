"""Provider catalog revision resolution for model epochs."""

from __future__ import annotations

from types import SimpleNamespace

from core.llm import model_catalog


def test_gemini_catalog_version_is_returned():
    models = [
        SimpleNamespace(name="models/gemini-2.5-flash", version="001"),
        SimpleNamespace(name="models/gemini-3.5-flash-lite", version="3.5-flash-lite-07-2026"),
    ]
    assert model_catalog._extract_gemini_revision(models, "gemini-3.5-flash-lite") == ("3.5-flash-lite-07-2026")


def test_deepseek_catalog_name_is_returned():
    models = [
        SimpleNamespace(id="deepseek-v4-pro", name="DeepSeek-V4-Pro"),
        SimpleNamespace(id="deepseek-flash", name="DeepSeek-V4.1-Flash"),
    ]
    assert model_catalog._extract_deepseek_revision(models, "deepseek-flash") == ("DeepSeek-V4.1-Flash")


def test_non_revision_providers_do_not_fetch(monkeypatch):
    calls: list[str] = []

    monkeypatch.setattr(model_catalog, "_list_gemini_models", lambda: calls.append("gemini") or [])
    monkeypatch.setattr(model_catalog, "_list_deepseek_models", lambda: calls.append("deepseek") or [])

    assert model_catalog.resolve_provider_revision("claude-haiku-5-5") is None
    assert model_catalog.resolve_provider_revision("gpt-6-luna") is None
    assert model_catalog.resolve_provider_revision("MiniMax-M3.1-Flash") is None
    assert calls == []


def test_catalog_failure_degrades_to_none(monkeypatch):
    def boom():
        raise RuntimeError("catalog unavailable")

    monkeypatch.setattr(model_catalog, "_list_gemini_models", boom)
    monkeypatch.setattr(model_catalog, "_list_deepseek_models", boom)

    assert model_catalog.resolve_provider_revision("gemini-3.5-flash-lite") is None
    assert model_catalog.resolve_provider_revision("deepseek-flash") is None
