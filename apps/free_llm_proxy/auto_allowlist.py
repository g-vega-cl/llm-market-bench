"""Loader and filters for the selective `auto` model allowlist.

The allowlist is data, not logic. `auto` is free-first and paid-fallback; an
entry is eligible only when it is explicitly enabled, has a 128k+ context,
a usable max-reasoning level, a minimum reasoning floor, and no verification
warnings. Anything else is excluded rather than routed on assumptions.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ALLOWLIST_PATH = Path(__file__).with_name("auto_models.json")
MAX_REASONING_LEVELS = frozenset({"max", "xhigh", "high", "thinking"})
MIN_CONTEXT_TOKENS = 128_000


def load_auto_allowlist(path: Path | None = None) -> dict[str, Any]:
    """Load the allowlist JSON, failing loudly if it is unreadable or malformed."""
    source = path or ALLOWLIST_PATH
    data = json.loads(source.read_text())
    defaults = data.get("defaults")
    if not isinstance(defaults, dict):
        raise ValueError(f"auto allowlist missing defaults: {source}")
    if not isinstance(defaults.get("min_reasoning_floor"), int):
        raise ValueError("auto allowlist min_reasoning_floor must be an integer")
    return data


def enabled_entries(
    data: dict[str, Any] | None = None, path: Path | None = None
) -> list[dict[str, Any]]:
    """Return usable entries in allowlist order, free billing first.

    Enabled entries with warnings, weak context, no explicit max-reasoning
    level, or an effective reasoning budget below the floor are excluded.
    """
    if data is None:
        data = load_auto_allowlist(path)
    defaults = data["defaults"]
    floor = defaults["min_reasoning_floor"]
    reserve = defaults["answer_reserve_tokens"]
    entries: list[dict[str, Any]] = []
    for model in data.get("models", []):
        if not model.get("enabled"):
            continue
        if model.get("context_window", 0) < MIN_CONTEXT_TOKENS:
            continue
        if model.get("warnings"):
            continue
        level = model.get("max_reasoning_level")
        if level not in MAX_REASONING_LEVELS:
            continue
        output = model.get("max_output_tokens")
        if not isinstance(output, int) or isinstance(output, bool):
            continue
        if model.get("output_known") is False:
            continue
        effective = model.get("effective_max_reasoning_tokens")
        if not isinstance(effective, int) or effective < floor:
            continue
        # Keep the JSON as the source of truth, but recompute the effective
        # budget from the declared output and answer reserve so a stale field
        # cannot silently over-promise reasoning.
        output = model.get("max_output_tokens")
        if isinstance(output, int) and not isinstance(output, bool):
            recomputed = min(
                defaults["default_max_reasoning_tokens"],
                output - reserve,
            )
        else:
            recomputed = defaults["default_max_reasoning_tokens"]
        if recomputed < floor:
            continue
        entries.append(dict(model, effective_max_reasoning_tokens=recomputed))
    # Free billing first, then paid fallback; stable within each group.
    entries.sort(key=lambda entry: 0 if entry.get("billing") == "free" else 1)
    return entries


def entry_fits_context(
    entry: dict[str, Any],
    prompt_tokens: int | None,
    data: dict[str, Any] | None = None,
) -> bool:
    """True when the entry can absorb the prompt plus a full reasoning budget."""
    if prompt_tokens is None:
        return True
    data = data or {}
    defaults = data.get("defaults") or {}
    reserve = defaults.get("answer_reserve_tokens", 1024)
    max_output = entry.get("max_output_tokens")
    if not isinstance(max_output, int) or isinstance(max_output, bool):
        return False
    needed = prompt_tokens + max_output + reserve
    return entry["context_window"] >= needed
