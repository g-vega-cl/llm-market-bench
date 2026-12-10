"""CLI entry point for Benchify Telegram-manual X marketing drafts."""

from __future__ import annotations

import argparse
import os
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from marketing.cards import render_card_png
from marketing.copy import RenderedPost, render_postclose, render_premarket, render_weekly
from marketing.queries import MarketingStore
from marketing.telegram import TIMEOUT, TelegramOperatorTransport, deliver_draft
from trading.market_calendar import is_us_trading_day

NY_TZ = ZoneInfo("America/New_York")
EVENTS = ("daily_premarket", "daily_postclose", "weekly_digest")
DAILY_EVENTS = {"daily_premarket", "daily_postclose"}


def _today_et() -> date:
    return datetime.now(NY_TZ).date()


def _parse_date(raw: str | None) -> date:
    if not raw:
        return _today_et()
    return date.fromisoformat(raw)


def _build_store(client: httpx.Client) -> MarketingStore | None:
    base = os.environ.get("ARCHIVE_DB_URL", "").strip()
    key = os.environ.get("ARCHIVE_DB_SERVICE_ROLE_KEY", "").strip()
    if not base or not key:
        return None
    return MarketingStore(base, key, client=client)


def _render_event(store: Any, event: str, target_date: str) -> RenderedPost | None:
    if event == "daily_premarket":
        return render_premarket(store.fetch_premarket(target_date))
    if event == "daily_postclose":
        return render_postclose(store.fetch_postclose(target_date))
    if event == "weekly_digest":
        return render_weekly(store.fetch_weekly(target_date))
    raise ValueError(f"Unsupported event: {event}")


def _write_dry_run(post: RenderedPost, png_bytes: bytes, out_dir: Path | None) -> None:
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        stem = f"{post.event_type}_{post.as_of_date}"
        png_path = out_dir / f"{stem}.png"
        txt_path = out_dir / f"{stem}.txt"
        png_path.write_bytes(png_bytes)
        txt_path.write_text(post.tweet_text + "\n", encoding="utf-8")
        print(f"dry-run wrote {png_path} and {txt_path}")
    else:
        print(f"--- {post.event_type} ({post.as_of_date}, {len(png_bytes)} bytes PNG) ---")
        print(post.tweet_text)


def main(
    argv: list[str] | None = None,
    *,
    store: Any = None,
    transport: TelegramOperatorTransport | None = None,
) -> int:
    parser = argparse.ArgumentParser(prog="marketing.cli")
    parser.add_argument("--event", choices=EVENTS, required=True)
    parser.add_argument("--date", default=None, help="Target ET date (YYYY-MM-DD); defaults to today ET")
    parser.add_argument("--dry-run", action="store_true", help="Render card and copy locally without calling Telegram")
    parser.add_argument("--out-dir", default=None, help="Optional directory to save dry-run PNG and TXT files")
    args = parser.parse_args(argv)

    target_day = _parse_date(args.date)
    target_iso = target_day.isoformat()

    if args.event in DAILY_EVENTS and not is_us_trading_day(target_day):
        print(f"skipping {args.event} for {target_iso}: non-trading day")
        return 0

    token = os.environ.get("TELEGRAM_OPERATOR_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_OPERATOR_CHAT_ID", "").strip()
    if not args.dry_run and transport is None and (not token or not chat_id):
        print(f"skipping {args.event}: TELEGRAM_OPERATOR_BOT_TOKEN or TELEGRAM_OPERATOR_CHAT_ID not configured")
        return 0

    with httpx.Client(timeout=TIMEOUT) as client:
        active_store = store or _build_store(client)
        if active_store is None:
            print(f"skipping {args.event}: ARCHIVE_DB_URL or ARCHIVE_DB_SERVICE_ROLE_KEY not configured")
            return 0

        try:
            post = _render_event(active_store, args.event, target_iso)
        except httpx.HTTPError as exc:
            print(f"marketing query failed for {args.event}: {type(exc).__name__}", file=sys.stderr)
            return 1
        except ValueError as exc:
            print(f"marketing render rejected for {args.event}: {exc}", file=sys.stderr)
            return 1

        if post is None:
            print(f"skipping {args.event} for {target_iso}: no grounded rows available")
            return 0

        png_bytes = render_card_png(post)

        if args.dry_run:
            out_path = Path(args.out_dir) if args.out_dir else None
            _write_dry_run(post, png_bytes, out_path)
            return 0

        active_transport = transport or TelegramOperatorTransport(token, chat_id, client=client)
        result = deliver_draft(active_transport, post, png_bytes)
        if not result.ok:
            print(f"telegram delivery failed for {args.event}: {result.error}", file=sys.stderr)
            return 1

        print(f"sent {args.event} draft for {target_iso} (telegram message_id={result.message_id})")
        return 0


if __name__ == "__main__":
    sys.exit(main())
