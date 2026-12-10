"""Hermetic tests for marketing.telegram (MockTransport only, zero sockets)."""

from __future__ import annotations

import httpx

from marketing.copy import CardRow, RenderedPost
from marketing.telegram import TelegramOperatorTransport, deliver_draft


def _post() -> RenderedPost:
    return RenderedPost(
        event_type="daily_premarket",
        as_of_date="2026-12-10",
        title="PRE-MARKET ARENA CALLS",
        subtitle="2026-12-10 | ZERO-LOOKAHEAD SNAPSHOT",
        timestamp_label="09:15 ET LOCK",
        tweet_text="Pre-market calls locked 09:15 ET (2026-12-10):\nSPY: 2 UP / 1 DOWN",
        rows=(CardRow("SPY  deepseek-flash", "UP", "74% conf", tone="up"),),
    )


def test_deliver_draft_sends_photo_then_clean_tweet_text() -> None:
    paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        if request.url.path.endswith("/sendPhoto"):
            assert b"PNGDATA" in request.content
            return httpx.Response(200, json={"ok": True, "result": {"message_id": 101}})
        if request.url.path.endswith("/sendMessage"):
            assert b"Pre-market calls locked 09:15 ET" in request.content
            return httpx.Response(200, json={"ok": True, "result": {"message_id": 102}})
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    transport = TelegramOperatorTransport("SECRET_BOT_TOKEN_123", "999999", client=client)
    result = deliver_draft(transport, _post(), b"PNGDATA")

    assert result.ok is True
    assert result.message_id == "102"
    assert paths == ["/botSECRET_BOT_TOKEN_123/sendPhoto", "/botSECRET_BOT_TOKEN_123/sendMessage"]


def test_transport_never_leaks_bot_token_on_http_or_network_error() -> None:
    secret = "SUPER_SECRET_BOT_TOKEN_98765"

    def fail_network(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout(f"timed out calling {request.url}")

    client = httpx.Client(transport=httpx.MockTransport(fail_network))
    transport = TelegramOperatorTransport(secret, "999999", client=client)
    res = deliver_draft(transport, _post(), b"PNGDATA")

    assert res.ok is False
    assert res.error is not None
    assert secret not in res.error


def test_deliver_draft_aborts_before_text_when_photo_fails() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        return httpx.Response(403, json={"ok": False, "description": "Forbidden: bot blocked"})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    transport = TelegramOperatorTransport("TOK_ABC", "999999", client=client)
    res = deliver_draft(transport, _post(), b"PNGDATA")

    assert res.ok is False
    assert res.status == 403
    assert len(calls) == 1
    assert "TOK_ABC" not in (res.error or "")
