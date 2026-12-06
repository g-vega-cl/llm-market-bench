#!/usr/bin/env python3
"""Pre-flight check for the live trade broadcast channels.

Verifies, without printing any credential:
  1. env keys are present in apps/engine/.env
  2. Telegram: the bot token is valid, the bot can post in the target chat
     (channel admin with can_post_messages), and a test message renders
  3. Discord: the webhook exists, targets a text channel, and accepts a
     mention-suppressed test message

Usage:
    python3 scripts/check_trade_channels.py            # send one test message each
    python3 scripts/check_trade_channels.py --no-send  # config/permission checks only
    python3 scripts/check_trade_channels.py --telegram # only one channel

Exit code is 0 only when every selected channel passes.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
ENV_PATH = ROOT / ".env"

KEYS = ("TELEGRAM_TRADE_BOT_TOKEN", "TELEGRAM_TRADE_CHAT_ID", "DISCORD_TRADE_WEBHOOK_URL")
FOOTER = "Paper trading only. Not financial advice. No returns guaranteed."


def load_env() -> dict[str, str]:
    """Read .env into a dict. Values are never printed by this script."""
    env = dict(os.environ)
    if ENV_PATH.exists():
        for raw in ENV_PATH.read_text(errors="ignore").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            env.setdefault(key.strip(), value.strip().strip("\"'"))
    return env


def api(
    url: str,
    payload: dict | None = None,
    method: str = "GET",
    headers: dict | None = None,
) -> tuple[int, dict[str, Any]]:
    data = None
    # Cloudflare fronts discord.com and returns 403 "error code: 1010" for
    # default library User-Agents (python-urllib, python-httpx). Always identify.
    hdrs = {"User-Agent": "BenchifyFeed/1.0 (+https://benchify.dev)"}
    hdrs.update(headers or {})
    if payload is not None:
        data = json.dumps(payload).encode()
        hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = resp.read().decode()
            return resp.status, (json.loads(body) if body else {})
    except urllib.error.HTTPError as exc:
        body = exc.read().decode()
        try:
            parsed = json.loads(body)
        except json.JSONDecodeError:
            parsed = {"raw": body[:200]}
        return exc.code, parsed
    except Exception as exc:  # network/DNS/TLS
        return 0, {"error": type(exc).__name__, "detail": str(exc)[:160]}


def describe_telegram_error(payload: dict) -> str:
    return str(payload.get("description") or payload.get("error") or payload)[:200]


def check_telegram(env: dict[str, str], send: bool) -> list[str]:
    problems: list[str] = []
    token = env.get("TELEGRAM_TRADE_BOT_TOKEN", "").strip()
    chat = env.get("TELEGRAM_TRADE_CHAT_ID", "").strip()
    if not token:
        return ["TELEGRAM_TRADE_BOT_TOKEN is empty"]
    if not chat:
        return ["TELEGRAM_TRADE_CHAT_ID is empty (use @channelusername or the -100... numeric id)"]
    base = f"https://api.telegram.org/bot{token}"

    status, me = api(f"{base}/getMe")
    if status != 200 or not me.get("ok"):
        return [f"token rejected by Telegram: {describe_telegram_error(me)}"]
    bot_id = me["result"]["id"]
    print(f"  telegram bot: @{me['result']['username']} (id {bot_id})")

    status, chat_info = api(f"{base}/getChat?chat_id={urllib.parse.quote(chat)}")
    if status != 200 or not chat_info.get("ok"):
        problems.append(f"getChat failed for {chat!r}: {describe_telegram_error(chat_info)}")
        return problems
    info = chat_info["result"]
    print(f"  target: {info.get('title')!r} type={info.get('type')} id={info.get('id')}")
    if info.get("type") not in {"channel", "supergroup", "group"}:
        problems.append(f"target is a {info.get('type')}; a channel or group is required")
        return problems

    status, member = api(f"{base}/getChatMember?chat_id={urllib.parse.quote(chat)}&user_id={bot_id}")
    if status != 200 or not member.get("ok"):
        problems.append(f"getChatMember failed: {describe_telegram_error(member)}")
    else:
        m = member["result"]
        state = m.get("status")
        can_post = m.get("can_post_messages", True)
        print(f"  bot role: {state} can_post_messages={can_post}")
        if state not in {"administrator", "creator"}:
            problems.append("bot is not an administrator of the channel (needed to post)")
        if not can_post:
            problems.append("bot lacks can_post_messages in this channel")

    if send and not problems:
        text = (
            "<b>Setup check</b>\n\n"
            "BUY 1 TEST @ $100.00\n"
            "notional $100.00\n\n"
            f"<i>{FOOTER}</i>\n"
            "https://benchify.dev/portfolios"
        )
        status, sent = api(
            f"{base}/sendMessage",
            {
                "chat_id": chat,
                "text": text,
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
            },
            method="POST",
        )
        if status == 200 and sent.get("ok"):
            print(f"  test message sent: message_id={sent['result']['message_id']}")
        else:
            desc = describe_telegram_error(sent)
            if "can't parse entities" in desc:
                problems.append(f"HTML parse error (bad markup): {desc}")
            elif "chat not found" in desc:
                problems.append(f"chat not found — wrong chat_id? {desc}")
            elif "not enough rights" in desc or "CHAT_WRITE_FORBIDDEN" in desc:
                problems.append(f"bot cannot write to this chat: {desc}")
            else:
                problems.append(f"sendMessage failed ({status}): {desc}")
    return problems


def check_discord(env: dict[str, str], send: bool) -> list[str]:
    problems: list[str] = []
    url = env.get("DISCORD_TRADE_WEBHOOK_URL", "").strip()
    if not url:
        return ["DISCORD_TRADE_WEBHOOK_URL is empty"]
    if not url.startswith("https://discord.com/api/webhooks/"):
        return ["webhook URL does not look like https://discord.com/api/webhooks/<id>/<token>"]
    if "/forum" in url:
        return ["webhook is on a forum channel; use a text channel"]

    status, info = api(url)
    if status != 200:
        return [f"webhook lookup failed ({status}): {str(info)[:200]}"]
    print(
        f"  webhook: {info.get('name')!r} channel_id={info.get('channel_id')} "
        f"guild_id={info.get('guild_id')} type={info.get('type')}"
    )

    if send:
        content = (
            f"**Setup check**\n\nBUY 1 TEST @ $100.00\nnotional $100.00\n\n_{FOOTER}_\nhttps://benchify.dev/portfolios"
        )
        status, sent = api(
            url + "?wait=true",
            {
                "content": content,
                "username": "Benchify Trades",
                "allowed_mentions": {"parse": []},
                "flags": 4,
            },
            method="POST",
        )
        if status in (200, 204):
            print(f"  test message sent: message_id={sent.get('id')}")
        else:
            problems.append(f"webhook POST failed ({status}): {str(sent)[:200]}")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-send", action="store_true", help="validate only, send nothing")
    parser.add_argument("--telegram", action="store_true", help="check Telegram only")
    parser.add_argument("--discord", action="store_true", help="check Discord only")
    args = parser.parse_args()
    send = not args.no_send
    env = load_env()

    missing = [k for k in KEYS if not env.get(k, "").strip()]
    print(f"env: {'all keys present' if not missing else 'missing ' + ', '.join(missing)}")

    only_one = args.telegram or args.discord
    failures: list[str] = []
    if not args.discord:
        print("telegram:")
        tg = check_telegram(env, send)
        failures += [f"telegram: {p}" for p in tg]
        print("  OK" if not tg else f"  {len(tg)} problem(s)")
    if not args.telegram:
        print("discord:")
        dc = check_discord(env, send)
        failures += [f"discord: {p}" for p in dc]
        print("  OK" if not dc else f"  {len(dc)} problem(s)")

    if failures:
        print("\nFAILED")
        for f in failures:
            print(f"  - {f}")
        return 1
    if not only_one and missing:
        print("\nPARTIAL: a channel has no credentials and will be skipped until configured")
    print("\nPASS" if not missing else "\nPASS (configured channels only)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
