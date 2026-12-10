"""Deterministic 1200x675 Matcha & Cedar Voxel PNG receipt card renderer."""

from __future__ import annotations

import io
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from marketing.copy import CardRow, RenderedPost

CARD_WIDTH = 1200
CARD_HEIGHT = 675

# Canonical Matcha & Cedar / Cheddar Voxel tokens (.agents/rules/design-spec.md).
PALETTE: dict[str, tuple[int, int, int]] = {
    "canvas": (0x14, 0x1C, 0x18),  # #141c18
    "surface": (0x1D, 0x28, 0x22),  # #1d2822
    "elevated": (0x26, 0x36, 0x2E),  # #26362e
    "trough": (0x10, 0x17, 0x13),  # #101713
    "bevel_hi": (0x36, 0x4A, 0x3F),
    "bevel_lo": (0x0A, 0x0F, 0x0C),
    "shadow": (0x09, 0x0E, 0x0B),
    "ink": (0xF2, 0xEA, 0xD3),  # #f2ead3
    "muted": (0x9E, 0xB0, 0xA3),  # #9eb0a3
    "accent": (0xF0, 0xA8, 0x30),  # #f0a830
    "success": (0x68, 0xD3, 0x91),  # #68d391
    "danger": (0xE5, 0x6B, 0x55),  # #e56b55
    "info": (0x7A, 0xB8, 0x9E),  # #7ab89e
}

_BOLD_FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf",
    "/usr/share/fonts/liberation-mono-fonts/LiberationMono-Bold.ttf",
    "/usr/share/fonts/adwaita-mono-fonts/AdwaitaMono-Bold.ttf",
)
_REGULAR_FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
    "/usr/share/fonts/liberation-mono-fonts/LiberationMono-Regular.ttf",
    "/usr/share/fonts/adwaita-mono-fonts/AdwaitaMono-Regular.ttf",
)


def _load_font(size: int, *, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = _BOLD_FONT_CANDIDATES if bold else _REGULAR_FONT_CANDIDATES
    for path in candidates:
        if Path(path).is_file():
            return ImageFont.truetype(path, size=size)
    return ImageFont.load_default(size=size)


def _draw_voxel_box(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    *,
    fill: tuple[int, int, int],
    inverted: bool = False,
    shadow: bool = False,
) -> None:
    x0, y0, x1, y1 = box
    if shadow:
        draw.rectangle((x0 + 4, y0 + 4, x1 + 4, y1 + 4), fill=PALETTE["shadow"])
    draw.rectangle((x0, y0, x1, y1), fill=fill)
    top_left = PALETTE["bevel_lo"] if inverted else PALETTE["bevel_hi"]
    bot_right = PALETTE["bevel_hi"] if inverted else PALETTE["bevel_lo"]
    draw.line((x0, y0, x1, y0), fill=top_left, width=2)
    draw.line((x0, y0, x0, y1), fill=top_left, width=2)
    draw.line((x0, y1, x1, y1), fill=bot_right, width=2)
    draw.line((x1, y0, x1, y1), fill=bot_right, width=2)


def _tone_color(tone: str) -> tuple[int, int, int]:
    if tone == "up":
        return PALETTE["success"]
    if tone == "down":
        return PALETTE["danger"]
    if tone == "accent":
        return PALETTE["accent"]
    return PALETTE["ink"]


def _text_width(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont | ImageFont.FreeTypeFont) -> int:
    bbox = draw.textbbox((0, 0), text, font=font)
    return int(bbox[2] - bbox[0])


def _draw_rows(
    draw: ImageDraw.ImageDraw,
    rows: tuple[CardRow, ...],
    box: tuple[int, int, int, int],
    font_row: ImageFont.ImageFont | ImageFont.FreeTypeFont,
    font_val: ImageFont.ImageFont | ImageFont.FreeTypeFont,
) -> None:
    x0, y0, x1, y1 = box
    _draw_voxel_box(draw, box, fill=PALETTE["trough"], inverted=True)
    if not rows:
        return

    inner_top = y0 + 16
    inner_h = max((y1 - y0) - 32, 40)
    row_h = max(min(inner_h // len(rows), 58), 34)
    left_x = x0 + 24
    mid_x = x0 + int((x1 - x0) * 0.50)
    right_edge = x1 - 24

    for idx, row in enumerate(rows):
        ry = inner_top + idx * row_h
        if idx > 0:
            draw.line((x0 + 16, ry - 4, x1 - 16, ry - 4), fill=PALETTE["elevated"], width=1)
        color = _tone_color(row.tone)
        # Square pixel indicator (zero emojis per design-spec §5.4).
        draw.rectangle((left_x, ry + 8, left_x + 10, ry + 18), fill=color)
        draw.text((left_x + 22, ry + 2), row.left[:32], fill=PALETTE["ink"], font=font_row)
        draw.text((mid_x, ry + 2), row.middle[:22], fill=PALETTE["muted"], font=font_row)
        right_txt = row.right[:20]
        rw = _text_width(draw, right_txt, font_val)
        draw.text((right_edge - rw, ry + 2), right_txt, fill=color, font=font_val)


def render_card_png(post: RenderedPost) -> bytes:
    """Render a deterministic 1200x675 PNG receipt card matching Benchify's Voxel grammar."""
    img = Image.new("RGB", (CARD_WIDTH, CARD_HEIGHT), color=PALETTE["canvas"])
    draw = ImageDraw.Draw(img)

    font_tag = _load_font(16, bold=True)
    font_title = _load_font(34, bold=True)
    font_sub = _load_font(17, bold=False)
    font_row = _load_font(20, bold=False)
    font_val = _load_font(20, bold=True)
    font_footer = _load_font(16, bold=True)

    # Outer Voxel card shell with 2px bevels and 4px shadow.
    _draw_voxel_box(draw, (32, 32, CARD_WIDTH - 36, CARD_HEIGHT - 36), fill=PALETTE["surface"], shadow=True)

    # Top badge (Cheddar #f0a830 + Trough #101713 ink for WCAG AAA >= 7:1).
    badge_text = "BENCHIFY RECEIPT"
    bw = _text_width(draw, badge_text, font_tag) + 24
    draw.rectangle((64, 60, 64 + bw, 94), fill=PALETTE["accent"])
    draw.text((76, 68), badge_text, fill=PALETTE["trough"], font=font_tag)

    # Right-aligned timestamp tag.
    ts_w = _text_width(draw, post.timestamp_label, font_tag) + 24
    ts_x0 = CARD_WIDTH - 68 - ts_w
    _draw_voxel_box(draw, (ts_x0, 60, CARD_WIDTH - 68, 94), fill=PALETTE["elevated"])
    draw.text((ts_x0 + 12, 68), post.timestamp_label, fill=PALETTE["ink"], font=font_tag)

    # Title and subtitle.
    draw.text((64, 110), post.title[:44], fill=PALETTE["ink"], font=font_title)
    draw.text((64, 154), post.subtitle[:72], fill=PALETTE["muted"], font=font_sub)

    # Main data trough.
    trough_bottom = 500 if post.callout else 564
    _draw_rows(draw, post.rows, (64, 194, CARD_WIDTH - 68, trough_bottom), font_row, font_val)

    # Optional recessed callout trough (postmortem lesson or autoresearch diff).
    if post.callout:
        _draw_voxel_box(draw, (64, 516, CARD_WIDTH - 68, 570), fill=PALETTE["trough"], inverted=True)
        draw.rectangle((64, 516, 70, 570), fill=PALETTE["accent"])
        draw.text((84, 534), post.callout[:88], fill=PALETTE["ink"], font=font_sub)

    # Footer bar.
    draw.line((64, 592, CARD_WIDTH - 68, 592), fill=PALETTE["elevated"], width=2)
    draw.text((64, 606), post.footer_left, fill=PALETTE["muted"], font=font_footer)
    fw = _text_width(draw, post.footer_right, font_footer)
    draw.text((CARD_WIDTH - 68 - fw, 606), post.footer_right, fill=PALETTE["accent"], font=font_footer)

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()
