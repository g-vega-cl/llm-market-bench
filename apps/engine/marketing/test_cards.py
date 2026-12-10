"""Hermetic tests for Matcha & Cedar Pillow PNG receipt cards."""

from __future__ import annotations

import io

from PIL import Image

from marketing.cards import CARD_HEIGHT, CARD_WIDTH, PALETTE, render_card_png
from marketing.copy import CardRow, RenderedPost


def _sample_post() -> RenderedPost:
    return RenderedPost(
        event_type="daily_postclose",
        as_of_date="2026-12-10",
        title="POST-CLOSE RECEIPT",
        subtitle="2026-12-10 | REALIZED SESSION OUTCOME",
        timestamp_label="16:00 ET CLOSE",
        tweet_text="Close scorecard (2026-12-10, 16:00 ET):\nSPY -1.00% (DOWN): 1/2 models right",
        rows=(
            CardRow("SPY  gpt-6-luna", "DOWN (68%)", "HIT -1.00%", tone="up"),
            CardRow("SPY  deepseek-flash", "UP (74%)", "MISS -1.00%", tone="down"),
            CardRow("TLT  gpt-6-luna", "DOWN (70%)", "HIT -1.00%", tone="up"),
        ),
        callout="CATALYST_INVERSION: Hot CPI reversed pre-market futures.",
    )


def test_render_card_png_produces_1200x675_matcha_cedar_image() -> None:
    raw = render_card_png(_sample_post())
    assert raw[:8] == b"\x89PNG\r\n\x1a\n"

    img = Image.open(io.BytesIO(raw))
    assert img.size == (CARD_WIDTH, CARD_HEIGHT)
    assert img.size == (1200, 675)
    assert img.mode == "RGB"

    # Outer canvas corner must match Matcha & Cedar canvas token (#141c18).
    assert img.getpixel((4, 4)) == (0x14, 0x1C, 0x18)
    # Card surface must be present inside outer margin.
    assert img.getpixel((50, 50)) == (0x1D, 0x28, 0x22)

    colors = {rgb for _count, rgb in (img.getcolors(maxcolors=65536) or [])}
    assert PALETTE["accent"] in colors
    assert PALETTE["trough"] in colors
    assert PALETTE["success"] in colors
    assert PALETTE["danger"] in colors


def test_render_card_png_is_deterministic_and_handles_missing_callout() -> None:
    post = RenderedPost(
        event_type="daily_premarket",
        as_of_date="2026-12-10",
        title="PRE-MARKET ARENA CALLS",
        subtitle="2026-12-10 | ZERO-LOOKAHEAD SNAPSHOT",
        timestamp_label="09:15 ET LOCK",
        tweet_text="Pre-market calls locked 09:15 ET (2026-12-10).",
        rows=(CardRow("SPY  deepseek-flash", "UP", "74% conf", tone="up"),),
        callout=None,
    )
    first = render_card_png(post)
    second = render_card_png(post)
    assert first == second
    assert len(first) > 2000
