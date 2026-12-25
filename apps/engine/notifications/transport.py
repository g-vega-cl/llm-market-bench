"""HTTP transports. Each returns a SendResult; nothing here retries or sleeps.

Both providers embed the credential in the URL, so no error string may contain a
URL: the exception text is replaced by a status code plus the provider's message.

``SendResult.uncertain`` is the case that matters for at-most-once: a read or
write timeout means the provider may already have accepted the message, so the
relay fails the row instead of retrying it blind.
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass
from typing import Any

import httpx

USER_AGENT = "BenchifyFeed/1.0 (+https://benchify.dev)"
TIMEOUT = httpx.Timeout(connect=5.0, read=10.0, write=10.0, pool=5.0)
TELEGRAM_API = "https://api.telegram.org"


@dataclass(frozen=True)
class SendResult:
    ok: bool
    status: int
    message_id: str | None = None
    retry_after_ms: int = 0
    error: str | None = None
    transient: bool = False
    uncertain: bool = False


def _retry_after_ms(payload: Any) -> int:
    """Both APIs put the wait in different places; both are seconds."""
    if not isinstance(payload, dict):
        return 0
    raw_params = payload.get("parameters")
    params = raw_params if isinstance(raw_params, dict) else {}
    for raw in (payload.get("retry_after"), params.get("retry_after")):
        try:
            if raw is not None:
                return max(int(float(raw) * 1000), 1000)
        except (TypeError, ValueError):
            continue
    return 0


def _classify(exc: httpx.HTTPError, channel: str) -> SendResult:
    """A connect failure never left the host; a read/write timeout may have."""
    name = type(exc).__name__
    if isinstance(exc, httpx.ConnectError | httpx.ConnectTimeout):
        return SendResult(False, 0, error=f"{channel} connect: {name}", transient=True)
    return SendResult(False, 0, error=f"{channel} timeout: {name}", uncertain=True)


class TelegramTransport:
    channel = "telegram"

    def __init__(self, token: str, chat_id: str, client: httpx.Client) -> None:
        self._token = token
        self._chat_id = chat_id
        self._client = client

    def send(self, text: str) -> SendResult:
        try:
            response = self._client.post(
                f"{TELEGRAM_API}/bot{self._token}/sendMessage",
                json={
                    "chat_id": self._chat_id,
                    "text": text,
                    "parse_mode": "HTML",
                    "link_preview_options": {"is_disabled": True},
                },
                headers={"User-Agent": USER_AGENT},
                timeout=TIMEOUT,
            )
        except httpx.HTTPError as exc:
            return _classify(exc, "telegram")

        payload: dict[str, Any] = {}
        with contextlib.suppress(ValueError):
            parsed = response.json()
            if isinstance(parsed, dict):
                payload = parsed

        if response.status_code == 200 and payload.get("ok"):
            raw_result = payload.get("result")
            result = raw_result if isinstance(raw_result, dict) else {}
            return SendResult(True, 200, message_id=str(result.get("message_id") or "") or None)

        description = str(payload.get("description") or "no description")[:160]
        if response.status_code == 429:
            return SendResult(
                False,
                429,
                retry_after_ms=_retry_after_ms(payload) or 5000,
                error=f"telegram 429: {description}",
                transient=True,
            )
        if response.status_code >= 500:
            return SendResult(False, response.status_code, error=f"telegram {response.status_code}", transient=True)
        return SendResult(False, response.status_code, error=f"telegram {response.status_code}: {description}")


class DiscordTransport:
    channel = "discord"

    def __init__(self, webhook_url: str, client: httpx.Client) -> None:
        self._url = webhook_url
        self._client = client

    def send(self, text: str) -> SendResult:
        try:
            response = self._client.post(
                f"{self._url}?wait=true",
                json={
                    "content": text,
                    "allowed_mentions": {"parse": []},
                    "flags": 4,
                },
                headers={"User-Agent": USER_AGENT},
                timeout=TIMEOUT,
            )
        except httpx.HTTPError as exc:
            return _classify(exc, "discord")

        if response.status_code in (200, 204):
            payload: dict[str, Any] = {}
            with contextlib.suppress(ValueError):
                parsed = response.json()
                if isinstance(parsed, dict):
                    payload = parsed
            return SendResult(True, response.status_code, message_id=str(payload.get("id") or "") or None)

        payload: Any = {}
        with contextlib.suppress(ValueError):
            payload = response.json()

        if response.status_code == 429:
            return SendResult(
                False,
                429,
                retry_after_ms=_retry_after_ms(payload) or 3000,
                error="discord 429",
                transient=True,
            )
        if response.status_code >= 500:
            return SendResult(False, response.status_code, error=f"discord {response.status_code}", transient=True)
        return SendResult(False, response.status_code, error=f"discord {response.status_code}")
