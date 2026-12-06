from __future__ import annotations

import html

import pytest

from notifications.message import (
    BUDGET,
    FOOTER,
    render_channel,
    render_groups,
    sanitize_reason,
    utf16_len,
)


def row(**overrides):
    base = {
        "id": "00000000-0000-0000-0000-000000000001",
        "trade_id": "00000000-0000-0000-0000-0000000000aa",
        "portfolio_id": "11111111-1111-1111-1111-111111111111",
        "owner_id": "sys-picks-gpt-6-luna",
        "ticker": "XLV",
        "signal": "SELL",
        "quantity": 13,
        "price": 184.997455,
        "realized_pnl": 76.15309,
        "reason": "Defensive rotation out of healthcare.",
        "executed_at": "2026-12-05T20:00:00Z",
    }
    base.update(overrides)
    return base


def test_ops_markers_are_never_published():
    for marker in (
        "session-exit:credited",
        "session-entry:cash:9123.44",
        "settled by repair: 2026-12-03 close lane aborted",
        "Automatic dust position cleanup",
        "Sector rebalance exit",
    ):
        assert sanitize_reason(marker) is None


def test_reason_is_escaped_on_telegram_and_capped():
    text, _ = render_groups([row(reason="A & B <script> " + "x" * 400)], "telegram")[0]
    assert "<script>" not in text
    assert "&amp;" in text and "&lt;script&gt;" in text
    # cap is applied before escaping, so the rendered reason stays short
    line = [ln for ln in text.splitlines() if ln.startswith("<i>A &amp;")]
    assert line and len(html.unescape(line[0])) <= 160


def test_discord_payload_has_no_html_entities():
    text, _ = render_groups([row(reason="A & B <c>")], "discord")[0]
    assert "&amp;" not in text and "&lt;" not in text
    assert "A & B <c>" in text


def test_pnl_is_rendered_only_on_exits():
    sell, _ = render_groups([row(signal="SELL", realized_pnl=76.15)], "telegram")[0]
    buy, _ = render_groups([row(signal="BUY", realized_pnl=76.15)], "telegram")[0]
    assert "+$76.15" in sell
    assert "$76.15" not in buy


def test_basket_of_six_fits_one_message():
    basket = [row(ticker=f"T{i}", signal="BUY", realized_pnl=None, quantity=4) for i in range(6)]
    for channel in ("telegram", "discord"):
        messages = render_channel(basket, channel)
        assert len(messages) == 1, channel
        assert utf16_len(messages[0]) <= BUDGET[channel]


def test_sixty_char_reasons_do_not_overflow():
    basket = [row(ticker=f"T{i}", signal="BUY", realized_pnl=None, reason="r" * 60) for i in range(30)]
    for channel in ("telegram", "discord"):
        messages = render_channel(basket, channel)
        assert all(utf16_len(m) <= BUDGET[channel] for m in messages), channel
        assert all(m.endswith(FOOTER) for m in messages), channel


def test_length_is_measured_in_utf16_units():
    assert utf16_len("abc") == 3
    assert utf16_len("🚀") == 2
    assert utf16_len("🚀" * 100) == 200


def test_emoji_reason_cannot_overflow_discord():
    basket = [row(ticker=f"T{i}", signal="BUY", realized_pnl=None, reason="🚀" * 140) for i in range(8)]
    messages = render_channel(basket, "discord")
    assert all(utf16_len(m) <= BUDGET["discord"] for m in messages)


def test_every_row_lands_in_exactly_one_group():
    basket = [row(ticker=f"T{i}", signal="BUY", realized_pnl=None) for i in range(20)]
    groups = render_groups(basket, "discord")
    seen = [r["ticker"] for _, rows in groups for r in rows]
    assert sorted(seen) == sorted(f"T{i}" for i in range(20))


def test_unknown_channel_is_a_programming_error():
    with pytest.raises(ValueError):
        render_channel([row()], "slack")
