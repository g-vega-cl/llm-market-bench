"""Prompt flattening rules."""

from __future__ import annotations

import pytest

from apps.grok_cli_gateway.prompt import PromptError, content_text, flatten


class Msg:
    def __init__(self, role: str, content):
        self.role = role
        self.content = content


def test_single_user_message_passes_through() -> None:
    assert flatten([Msg("user", "Say pong")]) == "Say pong"


def test_system_prompt_leads_and_single_turn_is_not_labelled() -> None:
    prompt = flatten([Msg("system", "Be terse."), Msg("user", "Say pong")])
    assert prompt == "Be terse.\n\nSay pong"


def test_history_is_labelled_by_role() -> None:
    prompt = flatten(
        [
            Msg("system", "Be terse."),
            Msg("user", "Name a colour"),
            Msg("assistant", "Cedar"),
            Msg("user", "Now a metal"),
        ]
    )
    assert prompt.startswith("Be terse.\n\n")
    assert "User: Name a colour" in prompt
    assert "Assistant: Cedar" in prompt
    assert prompt.endswith("Answer the final user message.")


def test_empty_assistant_turns_are_dropped() -> None:
    prompt = flatten([Msg("user", "hi"), Msg("assistant", ""), Msg("user", "again")])
    assert "Assistant" not in prompt


def test_images_are_rejected_not_dropped() -> None:
    with pytest.raises(PromptError):
        content_text([{"type": "image_url", "image_url": {"url": "http://x/y.png"}}])


def test_text_parts_are_joined() -> None:
    assert content_text([{"type": "text", "text": "a"}, {"type": "text", "text": "b"}]) == "a\nb"


def test_prompt_ceiling_is_enforced() -> None:
    with pytest.raises(PromptError):
        flatten([Msg("user", "x" * 50)], max_chars=10)


def test_empty_conversation_is_rejected() -> None:
    with pytest.raises(PromptError):
        flatten([])
