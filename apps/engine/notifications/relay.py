"""Outbox drain: claim -> render -> pace -> send -> mark.

Two rules shape everything here:

* **Pace per message, not per claim.** Telegram allows ~20 messages/minute per
  chat; one claim can return a whole portfolio, so the slot is reserved before
  every HTTP call and shared with every other sender through the pacer table.
* **Never raise inside the drain.** A raise leaves rows ``sending``, the lease
  expires, the same message is re-claimed and the loop repeats until the row is
  failed. Overflow truncates and logs instead.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import time
from collections.abc import Callable, Iterable, Mapping
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from notifications.message import render_groups
from notifications.transport import (
    TIMEOUT,
    USER_AGENT,
    DiscordTransport,
    TelegramTransport,
)

CHANNELS = ("telegram", "discord")
INTERVAL_MS = {"telegram": 3000, "discord": 2000}
CLAIM_LIMIT = 1
STALE_SECONDS = 90
DRAIN_DEADLINE_SECONDS = 300
BACKOFF_MS = (5000, 15000, 45000, 120000)
# Read-back delays after a failed mark_sending call. The write proxy can commit
# the marker and still time out the client; reads hit the replica, so the first
# read may predate the replicated marker by a little.
INTENT_READ_DELAYS = (0.0, 0.25, 0.75, 1.5)
INTENT_READ_TIMEOUT = 3.0

log = logging.getLogger("notifications.relay")
# httpx logs the full request URL at INFO, and Telegram's path contains the bot
# token. Keep that out of `docker logs` even if a LOG_LEVEL is ever introduced.
logging.getLogger("httpx").setLevel(logging.WARNING)


def _iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat()


def _parse_ts(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value
    text = str(value or "")
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    return datetime.fromisoformat(text)


class Outbox:
    """Thin PostgREST client. Only RPCs that exist in the migration are called."""

    def __init__(self, base_url: str, service_key: str, client: httpx.Client | None = None) -> None:
        self._base = base_url.rstrip("/")
        self._key = service_key
        self._client = client or httpx.Client(timeout=TIMEOUT)
        self._headers = {
            "apikey": service_key,
            "Authorization": f"Bearer {service_key}",
            "Content-Type": "application/json",
            "User-Agent": USER_AGENT,
        }

    def _rpc(self, name: str, payload: dict[str, Any]) -> Any:
        response = self._client.post(
            f"{self._base}/rest/v1/rpc/{name}",
            json=payload,
            headers=self._headers,
            timeout=TIMEOUT,
        )
        response.raise_for_status()
        if not response.content:
            return None
        return response.json()

    def claim(self, channel: str) -> list[dict[str, Any]]:
        rows = self._rpc(
            "claim_trade_broadcasts",
            {"p_channel": channel, "p_limit": CLAIM_LIMIT, "p_stale_seconds": STALE_SECONDS},
        )
        return list(rows or [])

    def reserve(self, channel: str, interval_ms: int) -> datetime:
        raw = self._rpc(
            "reserve_trade_broadcast_slot",
            {"p_channel": channel, "p_min_interval_ms": interval_ms},
        )
        if not raw:
            # Pacer row missing or PostgREST returned no body: send now rather than
            # stalling the whole channel until deliver_by.
            return datetime.now(UTC)
        return _parse_ts(raw)

    def expire(self) -> int:
        return int(self._rpc("expire_trade_broadcasts", {}) or 0)

    def mark_sent(self, ids: Iterable[str], channel: str, message_id: str | None) -> int:
        return int(
            self._rpc(
                "mark_trade_broadcast_sent",
                {"p_ids": list(ids), "p_channel": channel, "p_message_id": message_id or ""},
            )
            or 0
        )

    def mark_sending(self, ids: Iterable[str], channel: str) -> int:
        """All-or-nothing intent marker; 0 means another sender owns the message."""
        return int(
            self._rpc(
                "mark_trade_broadcast_sending",
                {"p_ids": list(ids), "p_channel": channel},
            )
            or 0
        )

    def intent_state(self, ids: Iterable[str], channel: str) -> dict[str, dict[str, Any]]:
        """Read back rows after a failed mark_sending call.

        The marker is exclusive: only the claimer can set send_started_at, so
        the caller checks it still carries the claimed_at from its claim.
        """
        wanted = [str(i) for i in ids]
        response = self._client.get(
            f"{self._base}/rest/v1/trade_broadcasts",
            params={
                "select": "id,status,send_started_at,claimed_at",
                "id": f"in.({','.join(wanted)})",
                "channel": f"eq.{channel}",
            },
            headers=self._headers,
            timeout=INTENT_READ_TIMEOUT,
        )
        response.raise_for_status()
        return {str(row.get("id")): row for row in (response.json() or [])}

    def release(self, ids: Iterable[str], channel: str) -> int:
        """Give back rows this sender claimed but never marked."""
        return int(
            self._rpc(
                "release_trade_broadcasts",
                {"p_ids": list(ids), "p_channel": channel},
            )
            or 0
        )

    def uncertain_count(self) -> int:
        """Rows that may or may not have been delivered. The sweep clears them."""
        response = self._client.get(
            f"{self._base}/rest/v1/trade_broadcasts",
            params={"select": "id", "status": "eq.sending", "send_started_at": "not.is.null", "limit": "1"},
            headers={**self._headers, "Prefer": "count=exact", "Range": "0-0"},
            timeout=TIMEOUT,
        )
        response.raise_for_status()
        try:
            return int(response.headers.get("content-range", "*/0").split("/")[-1])
        except ValueError:
            return 0

    def mark_failed(self, ids: Iterable[str], channel: str, error: str | None) -> int:
        return int(
            self._rpc(
                "mark_trade_broadcast_failed",
                {"p_ids": list(ids), "p_channel": channel, "p_error": (error or "")[:200]},
            )
            or 0
        )

    def mark_attempt(
        self,
        ids: Iterable[str],
        channel: str,
        delay_ms: int,
        error: str | None,
        *,
        charge: bool,
    ) -> int:
        return int(
            self._rpc(
                "mark_trade_broadcast_attempt",
                {
                    "p_ids": list(ids),
                    "p_channel": channel,
                    "p_delay_ms": delay_ms,
                    "p_error": (error or "")[:200],
                    "p_charge": charge,
                },
            )
            or 0
        )

    def backoff(self, channel: str, seconds: float) -> None:
        column = f"{channel}_next_at"
        response = self._client.patch(
            f"{self._base}/rest/v1/trade_broadcast_pacer?id=eq.1",
            json={column: _iso(datetime.now(UTC) + timedelta(seconds=seconds))},
            headers={**self._headers, "Prefer": "return=minimal"},
            timeout=TIMEOUT,
        )
        response.raise_for_status()

    def _count(self, table: str, column: str, minutes: int) -> int:
        since = (datetime.now(UTC) - timedelta(minutes=minutes)).isoformat()
        response = self._client.get(
            f"{self._base}/rest/v1/{table}",
            params={"select": "id", column: f"gt.{since}", "limit": "1"},
            headers={**self._headers, "Prefer": "count=exact", "Range": "0-0"},
            timeout=TIMEOUT,
        )
        response.raise_for_status()
        content_range = response.headers.get("content-range", "*/0").split("/")[-1]
        try:
            return int(content_range)
        except ValueError:
            return 0

    def recent_trade_count(self, minutes: int = 2) -> int:
        """Trades inside the live window. Older ones are *supposed* to queue nothing."""
        return self._count("trades", "executed_at", minutes)

    def recent_row_count(self, minutes: int = 15) -> int:
        """Rows queued recently. A trade leaves a row even after it goes stale."""
        return self._count("trade_broadcasts", "created_at", minutes)

    def pending(self, channel: str, limit: int = 1) -> list[dict[str, Any]]:
        response = self._client.get(
            f"{self._base}/rest/v1/trade_broadcasts",
            params={
                "select": "id,trade_id,channel,portfolio_id,owner_id,ticker,signal,"
                "quantity,price,realized_pnl,reason,executed_at",
                "channel": f"eq.{channel}",
                "status": "eq.pending",
                "order": "created_at.asc",
                "limit": str(limit),
            },
            headers={**self._headers, "Prefer": "count=none"},
            timeout=TIMEOUT,
        )
        response.raise_for_status()
        return list(response.json() or [])


def _record_sent(
    outbox: Outbox,
    ids: list[str],
    channel: str,
    message_id: Any,
    sleep: Callable[[float], None],
) -> str:
    marked = 0
    for attempt in range(3):
        try:
            marked = outbox.mark_sent(ids, channel, message_id)
            break
        except httpx.HTTPError:
            if attempt == 2:
                # Provider has it, we cannot record it. The marker keeps the
                # sweep from re-posting it; it becomes "delivery unknown".
                log.error("mark_sent failed 3x after a 200 on %s", channel)
                return "error"
            sleep(0.2 * (attempt + 1))
    if marked != len(ids):
        log.warning("mark_sent updated %d of %d rows on %s", marked, len(ids), channel)
    return "sent"


def _record_failed_delivery(
    outbox: Outbox,
    ids: list[str],
    channel: str,
    result: Any,
    group: list[dict[str, Any]],
) -> str:
    try:
        if result.status == 429:
            try:
                outbox.backoff(channel, max(result.retry_after_ms, 1000) / 1000)
            except httpx.HTTPError:
                log.warning("could not record pacer backoff on %s", channel)
                outbox.mark_attempt(ids, channel, result.retry_after_ms, result.error, charge=False)
                return "error"
            outbox.mark_attempt(ids, channel, result.retry_after_ms, result.error, charge=False)
            return "retry"
        if result.uncertain:
            # A timeout may have been accepted; re-sending would duplicate.
            outbox.mark_failed(ids, channel, result.error or "timeout: delivery unknown")
            return "failed"
        if result.transient:
            attempts = max(int(group[0].get("send_attempts") or 0), 0)
            delay = BACKOFF_MS[min(attempts, len(BACKOFF_MS) - 1)]
            outbox.mark_attempt(ids, channel, delay, result.error, charge=True)
            return "retry"
        outbox.mark_failed(ids, channel, result.error)
        return "failed"
    except httpx.HTTPError:
        log.warning("could not record the outcome on %s", channel)
        return "error"


def _marked_by_this_claim(row: Mapping[str, Any] | None, claimed_at: str) -> bool:
    if not row or row.get("status") != "sending" or not row.get("send_started_at"):
        return False
    try:
        return _parse_ts(row.get("claimed_at")) == _parse_ts(claimed_at)
    except (TypeError, ValueError):
        return False


def _intent_recorded(
    outbox: Outbox,
    ids: list[str],
    channel: str,
    group: list[dict[str, Any]],
    sleep: Callable[[float], None],
) -> bool:
    """Did our marker land even though the mark_sending response was lost?

    A marked row is never claimable again; when every row still carries the
    claimed_at returned by our claim and now has send_started_at set, no other
    sender can own this message and sending is safe.
    """
    claims = {str(row["id"]): str(row.get("claimed_at") or "") for row in group}
    if not ids:
        return False
    for delay in INTENT_READ_DELAYS:
        if delay:
            sleep(delay)
        try:
            state = outbox.intent_state(ids, channel)
        except httpx.HTTPError:
            continue
        if all(_marked_by_this_claim(state.get(row_id), claims.get(row_id, "")) for row_id in ids):
            return True
    return False


def _deliver(
    outbox: Outbox,
    transport: Any,
    channel: str,
    text: str,
    group: list[dict[str, Any]],
    *,
    interval_ms: int,
    sleep: Callable[[float], None],
    now: Callable[[], datetime],
) -> str:
    """Send one rendered message. Returns 'sent' | 'retry' | 'failed' | 'error'."""
    ids = [str(row["id"]) for row in group]

    try:
        slot = outbox.reserve(channel, interval_ms)
        wait = (slot - now()).total_seconds()
        if wait > 0:
            sleep(wait)
    except httpx.HTTPError:
        log.warning("pacer unavailable on %s", channel)
        return "error"

    try:
        marked_intent = outbox.mark_sending(ids, channel)
    except httpx.HTTPError:
        if _intent_recorded(outbox, ids, channel, group, sleep):
            log.warning("send intent confirmed on %s after a client error", channel)
            marked_intent = len(ids)
        else:
            log.warning("could not record send intent on %s", channel)
            return "error"

    if marked_intent != len(ids):
        # Another sender marked (or claimed) this message first, or a leg was
        # canceled mid-flight. Sending now would post a message whose rows
        # somebody else is also posting.
        log.warning("skipping %d rows on %s: %d markable", len(ids), channel, marked_intent)
        return "skip"

    try:
        result = transport.send(text)
    except Exception as exc:
        log.exception("transport raised while sending on %s", channel)
        try:
            outbox.mark_failed(ids, channel, f"transport exception: {type(exc).__name__}"[:200])
        except httpx.HTTPError:
            log.warning("could not record transport exception on %s", channel)
            return "error"
        return "failed"

    if result.ok:
        return _record_sent(outbox, ids, channel, result.message_id, sleep)
    return _record_failed_delivery(outbox, ids, channel, result, group)


def _drain_one(
    outbox: Outbox,
    transport: Any,
    channel: str,
    stats: dict[str, int],
    *,
    stop: bool,
    sleep: Callable[[float], None],
    now: Callable[[], datetime],
    interval_ms: int,
) -> tuple[bool, bool]:
    """Claim and send at most one message on one channel.

    Returns ``(progressed, stop)``: whether anything was claimed, and whether this
    channel must stop for the rest of the pass (a permanent rejection).
    """
    try:
        rows = outbox.claim(channel)
    except httpx.HTTPError:
        log.warning("claim failed on %s", channel)
        stats["errors"] += 1
        return False, True

    if not rows:
        return False, stop

    groups = render_groups(rows, channel)
    if not groups:
        try:
            outbox.mark_failed([str(row["id"]) for row in rows], channel, "unrenderable")
        except httpx.HTTPError:
            stats["errors"] += 1
        stats["failed"] += len(rows)
        log.warning("claimed %d rows and rendered nothing on %s", len(rows), channel)
        return True, stop

    for text, group in groups:
        ids = [str(row["id"]) for row in group]

        if stop:
            # Earlier message in this claim failed: release the rest instead of
            # leaving it 'sending' until the lease expires.
            try:
                # Release only unmarked rows: a marked row belongs to whoever
                # marked it, and stealing it back would strand it forever.
                outbox.release(ids, channel)
            except httpx.HTTPError:
                stats["errors"] += 1
            continue

        outcome = _deliver(
            outbox,
            transport,
            channel,
            text,
            group,
            interval_ms=interval_ms,
            sleep=sleep,
            now=now,
        )

        if outcome == "sent":
            stats["sent"] += len(ids)
            stats["messages"] += 1
        elif outcome == "retry":
            stats["retried"] += len(ids)
            stop = True
        elif outcome == "failed":
            stats["failed"] += len(ids)
            stop = True
        elif outcome == "skip":
            stats["skipped"] += len(ids)
        else:
            stats["errors"] += 1
            stop = True

    return True, stop


def drain_once(
    outbox: Outbox,
    transports: Mapping[str, Any],
    *,
    channels: Iterable[str] = CHANNELS,
    sleep: Callable[[float], None] = time.sleep,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    interval_ms: Mapping[str, int] = INTERVAL_MS,
    deadline_seconds: float | None = None,
) -> dict[str, int]:
    """One drain pass. Returns counters; never raises.

    Every database call is guarded: a PostgREST 5xx must degrade the pass, not kill
    PID 1 and trip the deploy's health probe.
    """
    stats = {"sent": 0, "retried": 0, "failed": 0, "messages": 0, "expired": 0, "errors": 0, "skipped": 0}
    started = now()

    try:
        stats["expired"] = outbox.expire()
    except httpx.HTTPError:
        log.warning("expire failed")
        stats["errors"] += 1

    # Round-robin, one message per channel per round. Draining one channel to empty
    # before starting the next queues Discord behind Telegram's whole backlog: a
    # 14-portfolio burst is 42 s on Telegram and 28 s on Discord, so sequential
    # delivery puts the last Discord post at ~70 s -- past the 60 s budget, while
    # the two budgets are independent and can be spent in parallel.
    active = [channel for channel in channels if transports.get(channel) is not None]
    stopped: set[str] = set()

    while active:
        if deadline_seconds is not None and (now() - started).total_seconds() > deadline_seconds:
            return stats

        progressed = False
        for channel in list(active):
            if channel in stopped:
                continue
            moved, stop = _drain_one(
                outbox,
                transports[channel],
                channel,
                stats,
                stop=False,
                sleep=sleep,
                now=now,
                interval_ms=interval_ms[channel],
            )
            progressed = progressed or moved
            if stop:
                stopped.add(channel)

        if not progressed:
            return stats

    return stats


def _transports(client: httpx.Client) -> dict[str, Any]:
    built: dict[str, Any] = {}
    token = os.environ.get("TELEGRAM_TRADE_BOT_TOKEN", "").strip()
    chat = os.environ.get("TELEGRAM_TRADE_CHAT_ID", "").strip()
    webhook = os.environ.get("DISCORD_TRADE_WEBHOOK_URL", "").strip()
    if token and chat:
        built["telegram"] = TelegramTransport(token, chat, client)
    if webhook:
        built["discord"] = DiscordTransport(webhook, client)
    return built


def _outbox() -> Outbox:
    base = os.environ.get("ARCHIVE_DB_URL", "").strip()
    if not base and os.environ.get("SUPABASE_PROJECT_URL", "").strip():
        logging.warning("SUPABASE_PROJECT_URL is deprecated; rename it to ARCHIVE_DB_URL.")
        base = os.environ.get("SUPABASE_PROJECT_URL", "").strip()
    key = os.environ.get("ARCHIVE_DB_SERVICE_ROLE_KEY", "").strip()
    if not key and os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip():
        logging.warning("SUPABASE_SERVICE_ROLE_KEY is deprecated; rename it to ARCHIVE_DB_SERVICE_ROLE_KEY.")
        key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    if not base or not key:
        raise SystemExit("ARCHIVE_DB_URL and ARCHIVE_DB_SERVICE_ROLE_KEY are required")
    return Outbox(base, key)


def _dry_run(transport_channels: Iterable[str]) -> int:
    """Render what would be sent. Also the deploy's functional probe, so it fails
    loudly when the feed is dead: credentials missing, or trades arriving while the
    outbox stays empty (a broken trigger looks exactly like a quiet market)."""
    outbox = _outbox()
    with httpx.Client(timeout=TIMEOUT) as client:
        built = _transports(client)
        missing = [channel for channel in transport_channels if channel not in built]
        if missing:
            print(f"--dry-run: no credentials for {', '.join(missing)}", file=sys.stderr)
            return 1

        shown = 0
        for channel in transport_channels:
            rows = outbox.pending(channel, limit=20)
            by_portfolio: dict[str, list[dict]] = {}
            for row in rows:
                by_portfolio.setdefault(str(row.get("portfolio_id")), []).append(row)
            for portfolio_rows in by_portfolio.values():
                for text, group in render_groups(portfolio_rows, channel):
                    print(f"--- {channel} ({len(group)} rows, {len(text)} chars)")
                    print(text)
                    shown += 1

        pending_total = sum(len(outbox.pending(channel, limit=1)) for channel in transport_channels)
        # Liveness, measured on the live window: trades executed in the last two
        # minutes must have produced rows. Counting 48 h of trades instead flags a
        # healthy feed, because trades older than two minutes are supposed to queue
        # nothing at all.
        recent_trades = outbox.recent_trade_count(minutes=2)
        recent_rows = outbox.recent_row_count(minutes=15)
        if not shown and pending_total == 0 and recent_trades and not recent_rows:
            print(
                f"--dry-run: {recent_trades} trades in the last 2 min but no rows queued in 15 min"
                " -- the trigger or its scope filter is broken",
                file=sys.stderr,
            )
            return 1
        uncertain = outbox.uncertain_count()
        if uncertain:
            print(
                f"--dry-run: {uncertain} row(s) may have been delivered but were never recorded",
                file=sys.stderr,
            )
            return 1
        if not shown:
            print("--dry-run: no pending rows")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="notifications.relay")
    parser.add_argument("--loop", action="store_true", help="drain forever, every 2s")
    parser.add_argument("--drain", action="store_true", help="drain once, until empty or the deadline")
    parser.add_argument("--dry-run", action="store_true", help="render pending rows, send nothing")
    parser.add_argument("--channel", choices=CHANNELS, action="append", help="limit to one channel")
    parser.add_argument("--interval", type=float, default=2.0)
    args = parser.parse_args(argv)

    channels = tuple(args.channel) if args.channel else CHANNELS

    if args.dry_run:
        return _dry_run(channels)

    with httpx.Client(timeout=TIMEOUT) as client:
        transports = _transports(client)
        if not transports:
            # Exit non-zero: restart: unless-stopped would otherwise spin a silent
            # 0-exit loop with no credentials, and the deploy probe would pass.
            print("no channel credentials configured", file=sys.stderr)
            return 2
        outbox = _outbox()

        if args.drain or not args.loop:
            stats = drain_once(outbox, transports, channels=channels, deadline_seconds=DRAIN_DEADLINE_SECONDS)
            print("drain:", stats)
            backlog = sum(len(outbox.pending(channel, limit=1)) for channel in channels)
            if backlog:
                # Advisory: a burst day leaves rows behind and must not fail a trade run.
                print(f"backlog: {backlog}+ rows still queued")
            # A backlog is advisory: it is normal on a burst day and must not turn a
            # trade workflow red. A database error is not advisory.
            return 1 if stats["errors"] else 0

        while True:
            try:
                stats = drain_once(outbox, transports, channels=channels)
            except Exception as exc:  # noqa: BLE001 - the loop must outlive any one pass
                log.error("drain pass failed: %s", type(exc).__name__)
                stats = {}
            busy = any(stats.get(key) for key in ("sent", "retried", "failed", "expired", "errors", "skipped"))
            if busy:
                print("loop:", stats, flush=True)
            # Only idle when there is nothing left: a fixed sleep after real work
            # adds up to `interval` seconds of lag to every message in a burst. The
            # 0.25 s floor keeps a persistent error (expire failing every pass) from
            # spinning the container at full speed.
            time.sleep(0.25 if busy else args.interval)


if __name__ == "__main__":
    sys.exit(main())
