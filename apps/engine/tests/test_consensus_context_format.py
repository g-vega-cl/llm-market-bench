"""Regression tests for formatting synthesized consensus events into prompts."""

from analysis.analyze import _format_consensus_events_context
from core.models import MacroEvent


def _dict_event(**overrides):
    """Mimics the dict shape process_consensus() returns (summary under "reasoning")."""
    event = {
        "event_name": "U.S. 10-Year Yield Near 5.15%",
        "reasoning": "Market pricing keeps the 10-year near 5.15%.",
        "scenarios": [
            {
                "cleanHeader": "Scenario A: Yields Fall",
                "percentage": "45%",
                "outcome": "soft landing",
                "tradingPlan": "buy duration",
            }
        ],
    }
    event.update(overrides)
    return event


def test_dict_event_uses_reasoning_as_summary():
    text = _format_consensus_events_context([_dict_event()])
    assert "Summary: Market pricing keeps the 10-year near 5.15%." in text
    assert "No summary" not in text


def test_dict_event_legacy_summary_key_still_works():
    text = _format_consensus_events_context([_dict_event(summary="Legacy summary line.")])
    assert "Summary: Legacy summary line." in text


def test_dict_scenarios_are_rendered_readably():
    text = _format_consensus_events_context([_dict_event()])
    assert "Scenario A: Yields Fall (45% probability): soft landing -> Trading Plan: buy duration" in text
    assert "cleanHeader" not in text


def test_macro_event_object_uses_reasoning():
    event = MacroEvent(
        event_name="Fed Hike",
        impact="BEARISH",
        confidence=90,
        reasoning="Markets price a hike.",
        source_id="s1",
    )
    text = _format_consensus_events_context([event])
    assert "Summary: Markets price a hike." in text


def test_empty_consensus_states_no_events():
    text = _format_consensus_events_context([])
    assert "No consensus events promoted for today's session." in text
