"""BUY sizing must honour the quantity tool and the per-position weight cap.

Regression cover for the XLB top-up on 2026-12-07: the decision carried
``quantity=None`` / ``allocation_percentage=100``, the model called
``calculate_buy_quantity`` and got 20 shares, and the engine filled 43 shares
(34% of a $9.8k book) because ``_calculate_standard_buy_quantity`` recomputed
from buying power and no position cap existed outside the prompt.
"""

from types import SimpleNamespace

import core.config
from core.llm.analysis_pipeline.validation import extract_tool_recommended_quantity
from core.models import DecisionObject
from pipeline.decision_processor import (
    _calculate_standard_buy_quantity,
    _cap_buy_quantity,
    _size_buy_quantity,
)

EQUITY = 9822.98
PRICE = 51.775
CAP_VALUE = EQUITY * core.config.MAX_POSITION_WEIGHT_PCT / 100.0
# Held 22 sh at $51.775 leaves room for floor((2161.06 - 1139.05) / 51.775) = 19 shares.
HELD_22_ROOM = 19


def _portfolio(buying_power: float, held: int = 0, ticker: str = "XLB"):
    positions = {ticker: SimpleNamespace(quantity=held)} if held else {}
    return SimpleNamespace(
        metrics=SimpleNamespace(buying_power=buying_power, total_equity=EQUITY),
        positions=positions,
    )


def _decision(alloc: int = 100, tool_qty: int | None = None, ticker: str = "XLB") -> DecisionObject:
    d = DecisionObject(
        signal="BUY",
        confidence=60,
        reasoning="r",
        ticker=ticker,
        source_id="s",
        allocation_percentage=alloc,
    )
    if tool_qty is not None:
        d._tool_quantity = tool_qty
    return d


def test_tool_quantity_wins_over_allocation_math():
    """alloc=100 on a fresh ticker would spend all buying power (43 sh); the tool said 20."""
    d = _decision(alloc=100, tool_qty=20)

    qty = _calculate_standard_buy_quantity(d, _portfolio(2226.33), PRICE)

    assert qty == 20


def test_tool_quantity_is_still_clamped_by_the_position_cap():
    """Held 22 sh + the tool's 20 sh would be 42 sh ($2174) — over the 22% ceiling."""
    d = _decision(alloc=100, tool_qty=20)

    qty = _calculate_standard_buy_quantity(d, _portfolio(2226.33, held=22), PRICE)

    assert qty == HELD_22_ROOM
    assert (22 + qty) * PRICE <= CAP_VALUE


def test_allocation_math_unchanged_without_a_tool_quantity():
    d = _decision(alloc=20, tool_qty=None)

    qty = _calculate_standard_buy_quantity(d, _portfolio(10000.0), PRICE)

    assert qty == 38  # int(0.20 * 10000 / 51.775)


def test_allocation_math_is_capped_at_the_ceiling():
    d = _decision(alloc=100, tool_qty=None)

    qty = _calculate_standard_buy_quantity(d, _portfolio(2226.33), PRICE)

    assert qty == 41  # 41 * 51.775 = $2122.78 <= $2161.06 < 42 shares
    assert qty * PRICE <= CAP_VALUE


def test_position_already_over_the_cap_yields_zero():
    d = _decision(alloc=100, tool_qty=20)

    qty = _calculate_standard_buy_quantity(d, _portfolio(2226.33, held=65), PRICE)

    assert qty == 0


def test_position_at_cap_is_distinguishable_from_no_buying_power():
    """A starved book must still fall through to the margin check, not read as a cap rejection."""
    starved = _decision(alloc=100)  # no captured tool quantity -> allocation math on bp=0
    assert _size_buy_quantity(starved, _portfolio(0.0), PRICE) == (1, False)

    d = _decision(alloc=100, tool_qty=20)
    assert _size_buy_quantity(d, _portfolio(0.0, held=65), PRICE) == (0, True)


def test_cap_blocked_when_one_share_no_longer_fits():
    """Held 41 sh ($2122.78) leaves $38 of room: the legacy 1-share fallback must not escape the cap."""
    d = _decision(alloc=100, tool_qty=20)

    assert _calculate_standard_buy_quantity(d, _portfolio(5000.0, held=41), PRICE) == 0
    qty, cap_blocked = _size_buy_quantity(d, _portfolio(5000.0, held=41), PRICE)

    assert (qty, cap_blocked) == (0, True)


def test_one_share_still_fits_under_the_cap():
    d = _decision(alloc=100, tool_qty=20)

    qty, cap_blocked = _size_buy_quantity(d, _portfolio(5000.0, held=40), PRICE)

    assert (qty, cap_blocked) == (1, False)


def test_cap_also_binds_a_verifier_adjusted_quantity():
    """ADJUSTED_ALLOCATION can raise the quantity after sizing; the cap must still hold."""
    d = _decision(alloc=100, tool_qty=20)

    qty = _cap_buy_quantity(d, _portfolio(5000.0, held=22), 50, PRICE)

    assert qty == HELD_22_ROOM


def test_cap_can_be_disabled(monkeypatch):
    monkeypatch.setattr(core.config, "MAX_POSITION_WEIGHT_PCT", 0.0)
    d = _decision(alloc=100, tool_qty=20)

    qty = _calculate_standard_buy_quantity(d, _portfolio(2226.33, held=65), PRICE)

    assert qty == 20


BUY_TOOL_RESULT = (
    "BUY CALCULATION COMPLETE for XLB:\n"
    "- Current Price: $51.72\n"
    "- Total Buying Power (Available Cash): $1,034.34\n"
    "- 10% Total Equity Floor: $996.13\n"
    "- Recommended BUY Quantity: 20 shares (Est. Cost: $1,034.40)\n"
    "- Status: COMPLIANT ✅\n\n"
    "MANDATORY ACTION: Set your decision to 'BUY' for ticker 'XLB' with quantity: 20."
)


def _tool_message(content: str) -> dict:
    return {"role": "tool", "tool_call_id": "call_1", "content": content}


def test_extracts_recommended_quantity_from_tool_result():
    history = [{"role": "user", "content": "analyze"}, _tool_message(BUY_TOOL_RESULT)]

    assert extract_tool_recommended_quantity(history, "xlb", "BUY") == 20


def test_extraction_takes_the_last_call_for_the_ticker():
    later = BUY_TOOL_RESULT.replace("Recommended BUY Quantity: 20", "Recommended BUY Quantity: 25")
    history = [_tool_message(BUY_TOOL_RESULT), _tool_message(later)]

    assert extract_tool_recommended_quantity(history, "XLB", "BUY") == 25


def test_extraction_ignores_the_other_side_and_other_tickers():
    sell = "SELL CALCULATION COMPLETE for XLB:\n- Current Holdings: 43 shares\n- Recommended SELL Quantity: 7 shares"
    other = BUY_TOOL_RESULT.replace("XLB", "XLI")
    history = [_tool_message(other), _tool_message(sell), _tool_message(BUY_TOOL_RESULT)]

    assert extract_tool_recommended_quantity(history, "XLB", "BUY") == 20
    assert extract_tool_recommended_quantity(history, "XLB", "SELL") == 7
    assert extract_tool_recommended_quantity(history, "XLE", "BUY") is None


def test_extraction_reads_text_blocks():
    history = [{"role": "user", "content": [{"type": "text", "text": BUY_TOOL_RESULT}]}]

    assert extract_tool_recommended_quantity(history, "XLB", "BUY") == 20


def test_extraction_reads_anthropic_tool_result_blocks():
    history = [{"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": BUY_TOOL_RESULT}]}]

    assert extract_tool_recommended_quantity(history, "XLB", "BUY") == 20


def test_extraction_reads_gemini_function_responses():
    history = [
        {
            "role": "user",
            "content": [
                {
                    "function_response": {
                        "name": "calculate_buy_quantity",
                        "response": {"result": BUY_TOOL_RESULT},
                    }
                }
            ],
        }
    ]

    assert extract_tool_recommended_quantity(history, "XLB", "BUY") == 20


def test_decision_object_has_no_schema_field_for_tool_quantity():
    """The capture is a private attr: it must not leak into the extraction JSON schema."""
    d = _decision(tool_qty=20)

    assert "_tool_quantity" not in d.model_dump()
    assert "tool_quantity" not in DecisionObject.model_json_schema()["properties"]
