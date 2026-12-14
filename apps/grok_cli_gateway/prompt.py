"""Message flattening for the single-prompt CLI.

``grok -p`` takes one prompt, not a message array, so a conversation has to be
rendered into text. Roles are preserved explicitly: the agent harness already
has its own system prompt, and burying user turns inside it makes the model
treat instructions as data.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any


class PromptError(ValueError):
    """A request the gateway will not translate (HTTP 400)."""


def content_text(content: Any) -> str:
    """Extracts text from OpenAI message content, refusing non-text parts."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        chunks: list[str] = []
        for part in content:
            if not isinstance(part, dict):
                raise PromptError("message content parts must be objects")
            kind = part.get("type")
            if kind in {"text", "input_text"}:
                text = part.get("text")
                if not isinstance(text, str):
                    raise PromptError("text content part is missing its text")
                chunks.append(text)
            else:
                # Images and audio would be silently dropped otherwise, and the
                # caller would get an answer about nothing.
                raise PromptError(
                    f"content part type {kind!r} is not supported by the Grok CLI gateway"
                )
        return "\n".join(chunks)
    raise PromptError("message content must be a string or a list of parts")


def _as_messages(messages: Iterable[Any]) -> list[tuple[str, str]]:
    rendered: list[tuple[str, str]] = []
    for message in messages:
        role = getattr(message, "role", None) or (
            message.get("role") if isinstance(message, dict) else None
        )
        content = getattr(message, "content", None)
        if content is None and isinstance(message, dict):
            content = message.get("content")
        if role not in {"system", "user", "assistant", "tool", "function"}:
            raise PromptError(f"unsupported message role {role!r}")
        text = content_text(content)
        if not text:
            # An empty turn (tool-call shells, blank assistant prefill) carries
            # nothing the CLI could use, and rendering "Assistant: " invites the
            # model to answer on its own behalf.
            continue
        rendered.append((role, text))
    return rendered


def flatten(messages: Iterable[Any], *, max_chars: int = 200_000) -> str:
    """Renders OpenAI messages as one prompt for ``grok --prompt-file``."""
    rendered = _as_messages(messages)
    if not rendered:
        raise PromptError("messages must contain at least one non-empty message")

    systems = [text for role, text in rendered if role == "system"]
    turns = [(role, text) for role, text in rendered if role != "system"]

    if len(turns) == 1 and turns[0][0] == "user":
        body = turns[0][1]
        prompt = f"{systems[0]}\n\n{body}" if systems else body
    else:
        lines: list[str] = []
        for role, text in turns:
            label = {"user": "User", "assistant": "Assistant", "tool": "Tool result"}.get(
                role, role.title()
            )
            lines.append(f"{label}: {text}")
        body = "Conversation so far:\n" + "\n\n".join(lines) + "\n\nAnswer the final user message."
        prompt = f"{systems[0]}\n\n{body}" if systems else body

    if len(prompt) > max_chars:
        raise PromptError(
            f"prompt is {len(prompt)} characters, over the {max_chars} character ceiling"
        )
    return prompt
