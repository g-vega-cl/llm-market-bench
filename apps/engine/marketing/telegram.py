"""Private Telegram operator transport for Benchify X marketing drafts.

Security rule (mirrors notifications/transport.py): Telegram embeds the bot token
in the request URL, so error strings and logs must never contain the URL.
"""

from __future__ import annotations

import contextlib
import logging
from dataclasses import dataclass
from typing import Any

import httpx

from marketing.copy import RenderedPost

USER_AGENT = "BenchifyMarketing/1.0 (+https://benchify.dev)"
TIMEOUT = httpx.Timeout(connect=5.0, read=15.0, write=15.0, pool=5.0)
TELEGRAM_API = "https://api.telegram.org"

logging.getLogger("httpx").setLevel(logging.WARNING)


@dataclass(frozen=True)
class DeliveryResult:
    ok: bool
    status: int
    message_id: str | None = None
    error: str | None = None


def _parse_telegram_response(response: httpx.Response) -> DeliveryResult:
    payload: dict[str, Any] = {}
    with contextlib.suppress(ValueError):
        raw = response.json()
        if isinstance(raw, dict):
            payload = raw

    if response.status_code == 200 and payload.get("ok"):
        result = payload.get("result") or {}
        msg_id = str(result.get("message_id") or "") or None
        return DeliveryResult(ok=True, status=200, message_id=msg_id)

    description = str(payload.get("description") or "no description")[:160]
    return DeliveryResult(
        ok=False,
        status=response.status_code,
        error=f"telegram {response.status_code}: {description}",
    )


class TelegramOperatorTransport:
    """Sends receipt PNGs and plain-text copy to the private operator chat."""

    def __init__(self, token: str, chat_id: str, client: httpx.Client) -> None:
        self._token = token
        self._chat_id = chat_id
        self._client = client

    def send_photo(self, png_bytes: bytes, caption: str, filename: str) -> DeliveryResult:
        try:
            response = self._client.post(
                f"{TELEGRAM_API}/bot{self._token}/sendPhoto",
                data={"chat_id": self._chat_id, "caption": caption[:1024]},
                files={"photo": (filename, png_bytes, "image/png")},
                headers={"User-Agent": USER_AGENT},
                timeout=TIMEOUT,
            )
        except httpx.HTTPError as exc:
            return DeliveryResult(ok=False, status=0, error=f"telegram sendPhoto error: {type(exc).__name__}")
        return _parse_telegram_response(response)

    def send_text(self, text: str) -> DeliveryResult:
        try:
            response = self._client.post(
                f"{TELEGRAM_API}/bot{self._token}/sendMessage",
                json={
                    "chat_id": self._chat_id,
                    "text": text,
                    "link_preview_options": {"is_disabled": True},
                },
                headers={"User-Agent": USER_AGENT},
                timeout=TIMEOUT,
            )
        except httpx.HTTPError as exc:
            return DeliveryResult(ok=False, status=0, error=f"telegram sendMessage error: {type(exc).__name__}")
        return _parse_telegram_response(response)


def deliver_draft(
    transport: TelegramOperatorTransport,
    post: RenderedPost,
    png_bytes: bytes,
) -> DeliveryResult:
    """Send the PNG receipt card followed by the clean copy-paste tweet text."""
    label = post.event_type.replace("_", " ").upper()
    caption = f"[{label} | {post.as_of_date}] Copy tweet below and post to @benchify_dev"
    filename = f"{post.event_type}_{post.as_of_date}.png"

    photo_res = transport.send_photo(png_bytes, caption=caption, filename=filename)
    if not photo_res.ok:
        return photo_res
    return transport.send_text(post.tweet_text)
