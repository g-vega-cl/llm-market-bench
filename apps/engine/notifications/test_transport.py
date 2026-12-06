"""Transport behaviour: timeout classification, retry_after parsing, no URL leaks."""

from __future__ import annotations

import httpx
import pytest

from notifications.transport import DiscordTransport, TelegramTransport

TOKEN = "1234567890:AAtestTOKENvalue_thatislongenough"
CHAT = "-1001234567890"
WEBHOOK = "https://discord.com/api/webhooks/1578845626161172682/secretWebhookTokenValue"


def telegram(handler) -> TelegramTransport:
    return TelegramTransport(TOKEN, CHAT, httpx.Client(transport=httpx.MockTransport(handler)))


def discord(handler) -> DiscordTransport:
    return DiscordTransport(WEBHOOK, httpx.Client(transport=httpx.MockTransport(handler)))


def test_telegram_success_extracts_message_id():
    def handler(request):
        assert request.headers["User-Agent"].startswith("BenchifyFeed/")
        assert b"parse_mode" in request.content
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 77}})

    result = telegram(handler).send("<b>hi</b>")
    assert result.ok and result.message_id == "77" and result.status == 200


def test_429_parses_retry_after_from_parameters():
    def handler(request):
        return httpx.Response(429, json={"ok": False, "parameters": {"retry_after": 30}})

    result = telegram(handler).send("x")
    assert not result.ok and result.status == 429
    assert result.retry_after_ms == 30000
    assert result.transient and not result.uncertain


def test_read_timeout_is_uncertain_not_transient():
    def handler(request):
        raise httpx.ReadTimeout("timed out", request=request)

    result = telegram(handler).send("x")
    assert result.uncertain and not result.transient
    assert result.status == 0


def test_connect_error_is_transient_not_uncertain():
    def handler(request):
        raise httpx.ConnectError("refused", request=request)

    result = discord(handler).send("x")
    assert result.transient and not result.uncertain


def test_400_is_permanent():
    def handler(request):
        return httpx.Response(400, json={"ok": False, "description": "can't parse entities"})

    result = telegram(handler).send("<b>")
    assert not result.ok and not result.transient and not result.uncertain
    assert "parse entities" in (result.error or "")


def test_discord_success_uses_wait_true_and_returns_id():
    def handler(request):
        assert "wait=true" in str(request.url)
        return httpx.Response(200, json={"id": "998877"})

    result = discord(handler).send("**hi**")
    assert result.ok and result.message_id == "998877"


def test_discord_429_retry_after_top_level():
    def handler(request):
        return httpx.Response(429, json={"retry_after": 1.5})

    result = discord(handler).send("x")
    assert result.retry_after_ms == 1500


@pytest.mark.parametrize("make", [telegram, discord])
def test_error_strings_never_contain_the_credential(make):
    def handler(request):
        raise httpx.ConnectError("refused", request=request)

    result = make(handler).send("x")
    assert TOKEN not in (result.error or "")
    assert "secretWebhookTokenValue" not in (result.error or "")
