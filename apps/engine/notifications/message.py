"""Message rendering for the trade feed.

Pure functions, no I/O. Two renderers because ``parse_mode=HTML`` is a Telegram
field and Discord renders raw markdown -- escaping one for the other publishes
literal ``&amp;``.

Length is measured in UTF-16 units, which is what both platforms count (Telegram
entity offsets and Discord's 2000-unit cap). ``len()`` in code points undercounts
emoji 2x, so a render that passes a naive assert can still be rejected.
"""

from __future__ import annotations

import html
import re
import unicodedata
from collections.abc import Iterable
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

SITE = "https://benchify.dev"
FOOTER = "Paper trading only. Not financial advice. No returns guaranteed."

# Hard budgets in UTF-16 units, with headroom under Telegram 4096 / Discord 2000.
BUDGET = {"telegram": 3900, "discord": 1900}

REASON_MAX = 140

_CONTROL = re.compile(
    "[\u0000-\u0008\u000b-\u001f\u007f-\u009f\u200b-\u200f\u2028\u2029\u202a-\u202e\u2066-\u2069\ufeff]"
)
_URL = re.compile(r"(?:https?://|www\.|t\.me/|discord\.gg/|discord\.com/invite/)\S+", re.I)
_MENTION = re.compile(r"@(?:everyone|here)\b|<@[!&]?\d+>", re.I)
_LEADING_NUM = re.compile(r"^\s*\d+\.\s+")
_OPS_MARKER = re.compile(r"^(session-|settled by repair|Automatic dust|Sector rebalance)", re.I)

_EXIT = {"SELL", "COVER"}
_MD_SPECIAL = re.compile(r"([*_~|`])")
_ET = ZoneInfo("America/New_York")


def _md(text: str) -> str:
    """Backslash-escape Discord markdown metacharacters.

    Built with a one-backslash replacement: ``r"\\\\\\1"`` is twelve literal
    backslashes and publishes ``\\1`` instead of escaping anything.
    """
    return _MD_SPECIAL.sub(r"\\\1", text)


def _stamp(value: Any) -> str:
    """The trade's session stamp in ET, not the time we happened to send it.

    A daily lane can be written hours after its stamp, so the message has to carry
    the stamp or a late post reads as live.
    """
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return ""
    local = parsed.astimezone(_ET)
    return f"{local:%b} {local.day} {local:%H:%M} ET"


def utf16_len(text: str) -> int:
    """Length the way the providers measure it."""
    return len(text.encode("utf-16-le")) // 2


def truncate(text: str, units: int) -> str:
    """Cut ``text`` to at most ``units`` UTF-16 units without splitting a pair."""
    if units <= 0:
        return ""
    encoded = text.encode("utf-16-le")
    if len(encoded) // 2 <= units:
        return text
    cut = encoded[: units * 2].decode("utf-16-le", "ignore").rstrip()
    # A cut can land inside an HTML tag; Telegram rejects the whole message with
    # "can't parse entities", which would lose the trade rather than shorten it.
    cut = re.sub(r"<[^>]*$", "", cut).rstrip()
    return cut + "…"


def sanitize_reason(text: str | None) -> str | None:
    """Make an LLM-written reason safe to publish. Returns None when unusable."""
    if not text:
        return None
    cleaned = unicodedata.normalize("NFKC", str(text))
    cleaned = _CONTROL.sub(" ", cleaned)
    if _OPS_MARKER.match(cleaned.strip()):
        return None
    cleaned = _URL.sub(" ", cleaned)
    cleaned = _MENTION.sub(" ", cleaned)
    cleaned = _LEADING_NUM.sub("", cleaned)
    cleaned = " ".join(cleaned.split())
    if not cleaned:
        return None
    if len(cleaned) > REASON_MAX:
        cut = cleaned[:REASON_MAX]
        space = cut.rfind(" ")
        cleaned = (cut[:space] if space > REASON_MAX // 2 else cut).rstrip(" ,;:-") + "…"
    return cleaned


def _money(value: Any) -> str:
    try:
        return f"${float(value):,.2f}"
    except (TypeError, ValueError):
        return "$—"


def _signed_money(value: Any) -> str:
    try:
        amount = float(value)
    except (TypeError, ValueError):
        return ""
    sign = "+" if amount >= 0 else "−"
    return f"{sign}${abs(amount):,.2f}"


def _leg_line(row: dict[str, Any], channel: str) -> str:
    signal = str(row.get("signal") or "").upper()
    qty = row.get("quantity")
    ticker = str(row.get("ticker") or "?")
    price = _money(row.get("price"))
    try:
        notional = _money(float(row.get("quantity") or 0) * float(row.get("price") or 0))
    except (TypeError, ValueError):
        notional = "$—"

    pnl = ""
    if signal in _EXIT and row.get("realized_pnl") is not None:
        signed = _signed_money(row.get("realized_pnl"))
        if signed:
            pnl = f" · {signed}"

    stamp = _stamp(row.get("executed_at"))
    suffix = f" · {stamp}" if stamp else ""

    if channel == "telegram":
        return (
            f"<b>{html.escape(signal)}</b> {html.escape(str(qty))} "
            f"{html.escape(ticker)} @ {html.escape(price)} · {html.escape(notional)}"
            f"{html.escape(pnl)}{html.escape(suffix)}"
        )
    return f"**{signal}** {qty} {ticker} @ {price} · {notional}{pnl}{suffix}"


def _header(owner: str, channel: str) -> str:
    if channel == "telegram":
        return f"<b>Benchify trades</b> · <i>{html.escape(owner)}</i>"
    return f"**Benchify trades** · *{_md(owner)}*"


def _reason_block(reason: str, channel: str) -> str:
    if channel == "telegram":
        return f"<i>{html.escape(reason)}</i>"
    return f"_{_md(reason)}_"


def _footer(portfolio_id: str) -> str:
    return f"\n{SITE}/portfolios/{portfolio_id}\n{FOOTER}"


def _sort_key(row: dict[str, Any]) -> tuple:
    return (
        str(row.get("executed_at") or ""),
        str(row.get("ticker") or ""),
        str(row.get("signal") or ""),
    )


def _alert_text(row: dict[str, Any], channel: str) -> str:
    """A mirror digest is pre-rendered; the leg renderer would print `? @ $—`."""
    body = str(row.get("body") or "")
    if not body:
        body = f"Mirror alert: {int(row.get('quantity') or 0)} leg(s) without a venue order"
    return html.escape(body) if channel == "telegram" else body


def render_groups(rows: Iterable[dict[str, Any]], channel: str) -> list[tuple[str, list[dict[str, Any]]]]:
    """Render one portfolio's rows for one channel into 1..n (text, rows) groups.

    Splits on the rendered length (a leg count cannot bound escaped HTML) and
    never raises: an unrenderable leg is truncated, so the rows can still be
    marked sent instead of looping until their lease expires.
    """
    if channel not in BUDGET:
        raise ValueError(f"unknown channel {channel!r}")

    rows = list(rows)
    alerts = [row for row in rows if str(row.get("kind") or "trade") == "mirror_alert"]
    if alerts:
        return [(_alert_text(row, channel), [row]) for row in alerts]

    ordered = sorted(rows, key=_sort_key)
    if not ordered:
        return []

    portfolio_id = str(ordered[0].get("portfolio_id") or "")
    owner = str(ordered[0].get("owner_id") or "")
    budget = BUDGET[channel]
    tail = _footer(portfolio_id)
    header = _header(owner, channel)

    reasons = {sanitize_reason(row.get("reason")) for row in ordered}
    shared_reason = reasons.pop() if len(reasons) == 1 else None

    blocks: list[str] = []
    for row in ordered:
        line = _leg_line(row, channel)
        reason = None if shared_reason else sanitize_reason(row.get("reason"))
        if reason:
            line += "\n" + _reason_block(reason, channel)
        blocks.append(line)

    opening = header
    if shared_reason:
        opening += "\n\n" + _reason_block(shared_reason, channel)

    groups: list[tuple[str, list[dict[str, Any]]]] = []
    current_text = opening
    current_rows: list[dict[str, Any]] = []

    for row, block in zip(ordered, blocks, strict=True):
        candidate = f"{current_text}\n\n{block}"
        if utf16_len(candidate + "\n" + tail) <= budget:
            current_text = candidate
            current_rows = [*current_rows, row]
            continue

        if current_rows:
            groups.append((current_text + "\n" + tail, current_rows))
            current_text, current_rows = f"{opening}\n\n{block}", [row]
            continue

        # A single leg does not fit on its own: truncate it, never raise.
        room = budget - utf16_len(opening) - utf16_len(tail) - 8
        groups.append((f"{opening}\n\n{truncate(block, max(room, 40))}" + "\n" + tail, [row]))
        current_text, current_rows = opening, []

    if current_rows:
        groups.append((current_text + "\n" + tail, current_rows))

    return groups


def render_channel(rows: Iterable[dict[str, Any]], channel: str) -> list[str]:
    """Message texts only; see :func:`render_groups` for the rows behind each."""
    return [text for text, _ in render_groups(rows, channel)]
