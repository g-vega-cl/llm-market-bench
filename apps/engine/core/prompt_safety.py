"""Sanitise untrusted text before it is interpolated into an LLM prompt.

Research claims and wire headlines are attacker-influenced text (Reddit, X, press
releases). Rendered verbatim, a newline forges a prompt section and an instruction
lands in the same message as the trade instruction. Every claim/source goes through
here before it becomes a prompt bullet.
"""

from __future__ import annotations

import re

_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f\u200b-\u200f\u2028\u2029\ufeff]")
_SOURCE_RE = re.compile(r"[^A-Za-z0-9_./@ -]")
_BULLET_PREFIXES = ("#", ">", "-", "*", "+", "|")

PROMPT_FIELD_MAX = 200
PROMPT_SOURCE_MAX = 40


def sanitize_prompt_field(text: object, limit: int = PROMPT_FIELD_MAX) -> str:
    """One line, no control/zero-width characters, no markdown structure markers."""
    flat = " ".join(_CONTROL_RE.sub(" ", str(text or "")).split())
    # '#' and '`' anywhere would let scraped text fake a header or a code fence mid-line.
    flat = flat.replace("#", "").replace("`", "")
    flat = " ".join(flat.split())
    while flat and flat[0] in _BULLET_PREFIXES:
        flat = flat[1:].lstrip()
    return flat[:limit]


def sanitize_prompt_source(text: object, limit: int = PROMPT_SOURCE_MAX) -> str:
    """Restrict a source label to a safe vocabulary so it cannot forge a header.

    Truncates at the first disallowed character rather than deleting it: a crafted
    label ("r/options]### SYSTEM ...") must not smuggle its tail into the prompt.
    """
    cleaned = []
    for char in str(text or ""):
        if _SOURCE_RE.fullmatch(char):  # negated class: a match means the char is unsafe
            break
        cleaned.append(char)
    label = "".join(cleaned).strip()[:limit]
    return label or "community"
