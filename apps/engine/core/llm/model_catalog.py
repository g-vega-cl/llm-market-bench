"""Provider catalog revision lookup for model epochs.

Inference responses echo the configured model alias. Only some provider catalogs
publish a distinct minor/snapshot revision:

* Gemini: ``Model.version`` (e.g. ``3.5-flash-lite-07-2026``)
* DeepSeek: ``Model.name`` (e.g. ``DeepSeek-V4.1-Flash``)

OpenAI, Anthropic and MiniMax expose no separate revision for the live aliases,
so they resolve to ``None``. Catalog failures degrade to ``None`` and never block
an epoch bump.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from typing import Any

logger = logging.getLogger("engine")


def _field(model: Any, key: str) -> Any:
    if isinstance(model, dict):
        return model.get(key)
    dump = getattr(model, "model_dump", None)
    if callable(dump):
        try:
            payload = dump()
        except Exception:
            payload = None
        if isinstance(payload, dict) and key in payload:
            return payload.get(key)
    return getattr(model, key, None)


def _extract_gemini_revision(models: Iterable[Any], model_id: str) -> str | None:
    for model in models:
        name = str(_field(model, "name") or "").strip()
        if name not in (model_id, f"models/{model_id}"):
            continue
        version = _field(model, "version")
        if version is None:
            return None
        revision = str(version).strip()
        return revision or None
    return None


def _extract_deepseek_revision(models: Iterable[Any], model_id: str) -> str | None:
    for model in models:
        if str(_field(model, "id") or "").strip() != model_id:
            continue
        name = _field(model, "name")
        if name is None:
            return None
        revision = str(name).strip()
        return revision or None
    return None


def _list_gemini_models() -> list[Any]:
    from google import genai

    from core import config

    client = genai.Client(api_key=config.GEMINI_API_KEY)
    return list(client.models.list())


def _list_deepseek_models() -> list[Any]:
    from openai import OpenAI

    from core import config

    client = OpenAI(
        api_key=config.DEEPSEEK_API_KEY,
        base_url="https://api.deepseek.com",
        timeout=15,
    )
    try:
        return list(client.models.list())
    finally:
        client.close()


def resolve_provider_revision(model_id: str | None) -> str | None:
    """Return the provider's published minor/snapshot revision for ``model_id``, if any."""
    normalized = str(model_id or "").strip()
    if not normalized:
        return None
    lower = normalized.lower()
    try:
        if lower.startswith("gemini-"):
            return _extract_gemini_revision(_list_gemini_models(), normalized)
        if lower.startswith("deepseek"):
            return _extract_deepseek_revision(_list_deepseek_models(), normalized)
    except Exception as exc:  # noqa: BLE001 - catalog lookup is best-effort
        logger.warning("Could not resolve provider revision for %s: %s", normalized, exc)
        return None
    return None
