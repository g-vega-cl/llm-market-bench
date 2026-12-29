from __future__ import annotations

from datetime import UTC, datetime

import httpx

from notifications import relay
from notifications.transport import SendResult

NOW = datetime(2026, 12, 5, 20, 0, tzinfo=UTC)


def row(idx: int, channel: str):
    return {
        "id": f"00000000-0000-0000-0000-0000000000{idx:02d}",
        "trade_id": f"00000000-0000-0000-0000-00000000aa{idx:02d}",
        "channel": channel,
        "portfolio_id": "11111111-1111-1111-1111-111111111111",
        "owner_id": "sys-picks-gpt-luna",
        "ticker": f"T{idx}",
        "signal": "BUY",
        "quantity": 4,
        "price": 100.0,
        "realized_pnl": None,
        "reason": "rotation",
        "executed_at": "2026-12-05T20:00:00Z",
        "claimed_at": "2026-12-05T19:59:59Z",
    }


class FakeOutbox:
    def __init__(self, rows_by_channel):
        self.rows = {k: list(v) for k, v in rows_by_channel.items()}
        self.sent: list[tuple[str, str, str | None]] = []
        self.attempts: list[tuple[list[str], str, int, bool]] = []
        self.backoffs: list[tuple[str, float]] = []
        self.reserves: list[tuple[str, int]] = []
        self.failed: list[tuple[list[str], str, str | None]] = []
        self.expired = 0
        self.calls: list[str] = []
        self.released: list[tuple[list[str], str]] = []
        self.mark_sending_result: int | None = None
        self.mark_sending_raises = False
        self.mark_sent_failures = 0
        self.intent_state_calls = 0
        self.intent_state_rows: list[dict] = []
        self.intent_state_sequence: list[list[dict]] | None = None
        self.intent_state_raises = False

    def expire(self):
        return self.expired

    def claim(self, channel):
        rows = self.rows.get(channel) or []
        if not rows:
            return []
        self.rows[channel] = []
        return rows

    def reserve(self, channel, interval_ms):
        self.calls.append("reserve")
        self.reserves.append((channel, interval_ms))
        return NOW

    def mark_sending(self, ids, channel):
        self.calls.append("mark_sending")
        if self.mark_sending_raises:
            raise httpx.ConnectError("refused")
        return self.mark_sending_result if self.mark_sending_result is not None else len(list(ids))

    def intent_state(self, ids, channel):
        self.calls.append("intent_state")
        self.intent_state_calls += 1
        if self.intent_state_raises:
            raise httpx.ConnectError("refused")
        if self.intent_state_sequence is not None:
            rows = self.intent_state_sequence.pop(0) if self.intent_state_sequence else []
        else:
            rows = self.intent_state_rows
        return {str(row["id"]): row for row in rows}

    def release(self, ids, channel):
        self.released.append((list(ids), channel))
        return len(list(ids))

    def mark_sent(self, ids, channel, message_id):
        if self.mark_sent_failures:
            self.mark_sent_failures -= 1
            raise httpx.ConnectError("refused")
        self.sent.extend((i, channel, message_id) for i in ids)
        return len(list(ids))

    def mark_failed(self, ids, channel, error):
        self.failed.append((list(ids), channel, error))
        return len(list(ids))

    def mark_attempt(self, ids, channel, delay_ms, error, *, charge):
        self.attempts.append((list(ids), channel, delay_ms, charge))
        return len(list(ids))

    def backoff(self, channel, seconds):
        self.backoffs.append((channel, seconds))


class FakeTransport:
    def __init__(self, results, order=None, name=""):
        self.results = list(results)
        self.texts: list[str] = []
        self.order = order
        self.name = name

    def send(self, text):
        self.texts.append(text)
        if self.order is not None:
            self.order.append(self.name)
        return self.results.pop(0) if self.results else SendResult(True, 200, message_id="m")


def drain(outbox, transports, **kwargs):
    return relay.drain_once(
        outbox,
        transports,
        sleep=lambda seconds: None,
        now=lambda: NOW,
        **kwargs,
    )


def test_drain_sends_each_channel_once():
    outbox = FakeOutbox({"telegram": [row(1, "telegram")], "discord": [row(2, "discord")]})
    transports = {
        "telegram": FakeTransport([SendResult(True, 200, message_id="42")]),
        "discord": FakeTransport([SendResult(True, 200, message_id="99")]),
    }
    stats = drain(outbox, transports)

    assert stats["sent"] == 2
    assert {channel for _, channel, _ in outbox.sent} == {"telegram", "discord"}
    assert outbox.sent[0][2] == "42"


def test_discord_failure_does_not_resend_telegram():
    outbox = FakeOutbox({"telegram": [row(1, "telegram")], "discord": [row(2, "discord")]})
    transports = {
        "telegram": FakeTransport([SendResult(True, 200, message_id="42")]),
        "discord": FakeTransport([SendResult(False, 500, error="discord 500", transient=True)]),
    }
    drain(outbox, transports)

    telegram_sends = [entry for entry in outbox.sent if entry[1] == "telegram"]
    assert len(telegram_sends) == 1
    assert all(channel != "telegram" for _, channel, _, _ in outbox.attempts)


def test_429_sets_backoff_and_charges_no_attempt():
    outbox = FakeOutbox({"telegram": [row(1, "telegram")]})
    transports = {"telegram": FakeTransport([SendResult(False, 429, retry_after_ms=30000, transient=True)])}
    drain(outbox, transports, channels=("telegram",))

    assert outbox.backoffs == [("telegram", 30.0)]
    ((ids, channel, delay_ms, charge),) = outbox.attempts
    assert channel == "telegram" and delay_ms == 30000 and charge is False
    assert not outbox.sent


def test_5xx_charges_an_attempt():
    outbox = FakeOutbox({"telegram": [row(1, "telegram")]})
    transports = {"telegram": FakeTransport([SendResult(False, 503, error="telegram 503", transient=True)])}
    drain(outbox, transports, channels=("telegram",))

    ((ids, channel, delay_ms, charge),) = outbox.attempts
    assert charge is True
    assert delay_ms == relay.BACKOFF_MS[0]


def test_permanent_failure_is_terminal_and_not_retried():
    outbox = FakeOutbox({"telegram": [row(1, "telegram")]})
    transports = {"telegram": FakeTransport([SendResult(False, 400, error="telegram 400: bad html")])}
    stats = drain(outbox, transports, channels=("telegram",))

    assert stats["failed"] == 1
    assert outbox.failed and outbox.failed[0][1] == "telegram"
    assert outbox.attempts == []
    assert len(transports["telegram"].texts) == 1


def test_ambiguous_timeout_is_failed_not_retried():
    outbox = FakeOutbox({"telegram": [row(1, "telegram")]})
    transports = {
        "telegram": FakeTransport([SendResult(False, 0, error="telegram timeout: ReadTimeout", uncertain=True)])
    }
    stats = drain(outbox, transports, channels=("telegram",))

    assert stats["failed"] == 1
    assert outbox.attempts == []  # no retry scheduled
    assert outbox.failed[0][2] == "telegram timeout: ReadTimeout"


def test_pacing_is_reserved_once_per_message_not_per_claim():
    """The regression SPEC item 11 records: reverting to per-claim pacing leaves
    every other test green, so this asserts the ratio directly."""
    legs = [row(i, "telegram") for i in range(120)]
    for item in legs:
        item["executed_at"] = "2026-12-05T20:00:00Z"
    outbox = FakeOutbox({"telegram": legs})
    transports = {"telegram": FakeTransport([])}
    drain(outbox, transports, channels=("telegram",))

    assert len(outbox.reserves) == len(transports["telegram"].texts) > 1
    assert {channel for channel, _ in outbox.reserves} == {"telegram"}


def test_reserve_is_called_per_message_with_the_channel_interval():
    outbox = FakeOutbox({"telegram": [row(1, "telegram")]})
    transports = {"telegram": FakeTransport([SendResult(True, 200, message_id="7")])}
    drain(outbox, transports, channels=("telegram",))

    assert outbox.reserves == [("telegram", relay.INTERVAL_MS["telegram"])]


def test_channel_without_a_transport_is_skipped_not_fatal():
    outbox = FakeOutbox({"telegram": [row(1, "telegram")]})
    stats = drain(outbox, {"discord": FakeTransport([])}, channels=("discord",))
    assert stats["sent"] == 0
    assert outbox.rows["telegram"]


def test_dry_run_makes_no_claim_and_no_send(monkeypatch, capsys):
    class DryOutbox:
        def __init__(self):
            self.calls = []

        def pending(self, channel, limit=1):
            self.calls.append(channel)
            return [row(1, channel)]

        def recent_trade_count(self, minutes=2):
            return 3

        def recent_row_count(self, minutes=15):
            return 1

        def uncertain_count(self):
            return 0

    dry = DryOutbox()
    transport_calls = []

    class DryTransport:
        def send(self, text):
            transport_calls.append(text)
            return SendResult(True, 200, message_id="no")

    monkeypatch.setattr(relay, "_outbox", lambda: dry)
    monkeypatch.setattr(relay, "_transports", lambda client: {"telegram": DryTransport()})

    assert relay.main(["--dry-run", "--channel", "telegram"]) == 0
    assert set(dry.calls) == {"telegram"}
    assert transport_calls == []
    assert "Benchify trades" in capsys.readouterr().out


def test_dry_run_fails_when_a_requested_channel_has_no_credentials(monkeypatch):
    monkeypatch.setattr(relay, "_outbox", lambda: None)
    monkeypatch.setattr(relay, "_transports", lambda client: {"telegram": object()})
    assert relay.main(["--dry-run", "--channel", "discord"]) == 1


def test_dry_run_fails_when_trades_arrive_but_the_outbox_is_empty(monkeypatch, capsys):
    class EmptyOutbox:
        def pending(self, channel, limit=1):
            return []

        def recent_trade_count(self, minutes=2):
            return 42

        def recent_row_count(self, minutes=15):
            return 0

    monkeypatch.setattr(relay, "_outbox", lambda: EmptyOutbox())
    monkeypatch.setattr(relay, "_transports", lambda client: {"telegram": object()})

    assert relay.main(["--dry-run", "--channel", "telegram"]) == 1
    assert "trigger" in capsys.readouterr().err


def test_no_credentials_exits_nonzero_so_restart_cannot_spin_silently(monkeypatch):
    monkeypatch.setattr(relay, "_transports", lambda client: {})
    assert relay.main(["--drain"]) == 2


def test_intent_is_marked_after_the_slot_and_before_the_send():
    outbox = FakeOutbox({"telegram": [row(1, "telegram")]})
    transports = {"telegram": FakeTransport([SendResult(True, 200, message_id="1")])}
    drain(outbox, transports, channels=("telegram",))

    assert outbox.calls == ["reserve", "mark_sending"]


def test_a_short_mark_aborts_the_send():
    outbox = FakeOutbox({"telegram": [row(1, "telegram")]})
    outbox.mark_sending_result = 0
    transports = {"telegram": FakeTransport([SendResult(True, 200, message_id="1")])}
    stats = drain(outbox, transports, channels=("telegram",))

    assert transports["telegram"].texts == []  # nothing was posted
    assert stats["sent"] == 0
    assert stats["skipped"] == 1


def test_an_unmarkable_row_is_never_sent():
    outbox = FakeOutbox({"telegram": [row(1, "telegram")]})
    outbox.mark_sending_raises = True
    transports = {"telegram": FakeTransport([SendResult(True, 200, message_id="1")])}
    stats = drain(outbox, transports, channels=("telegram",))

    assert transports["telegram"].texts == []
    assert stats["errors"] == 1


def marked_state(item, *, claimed_at=None):
    return {
        "id": item["id"],
        "status": "sending",
        "send_started_at": "2026-12-05T20:00:05Z",
        "claimed_at": claimed_at or item["claimed_at"],
    }


def test_a_mark_that_committed_before_the_timeout_is_still_sent():
    """A send-intent call can commit server-side and time out client-side.

    The marker is exclusive (a marked row is never claimable again) and this
    sender has not called transport.send yet, so the read-back must recover the
    message instead of losing it as 'delivery unknown: not re-sent'.
    """
    item = row(1, "telegram")
    outbox = FakeOutbox({"telegram": [item]})
    outbox.mark_sending_raises = True
    outbox.intent_state_rows = [marked_state(item)]
    transports = {"telegram": FakeTransport([SendResult(True, 200, message_id="77")])}

    stats = drain(outbox, transports, channels=("telegram",))

    assert len(transports["telegram"].texts) == 1
    assert stats["sent"] == 1
    assert outbox.sent == [(item["id"], "telegram", "77")]


def test_intent_read_back_waits_for_the_replica_to_catch_up():
    item = row(1, "telegram")
    outbox = FakeOutbox({"telegram": [item]})
    outbox.mark_sending_raises = True
    outbox.intent_state_sequence = [[], [marked_state(item)]]
    transports = {"telegram": FakeTransport([SendResult(True, 200, message_id="78")])}

    stats = drain(outbox, transports, channels=("telegram",))

    assert len(transports["telegram"].texts) == 1
    assert stats["sent"] == 1
    assert outbox.intent_state_calls == 2


def test_intent_from_a_reclaimed_row_is_never_sent():
    item = row(1, "telegram")
    outbox = FakeOutbox({"telegram": [item]})
    outbox.mark_sending_raises = True
    outbox.intent_state_rows = [marked_state(item, claimed_at="2026-12-05T20:01:40Z")]
    transports = {"telegram": FakeTransport([SendResult(True, 200, message_id="79")])}

    stats = drain(outbox, transports, channels=("telegram",))

    assert transports["telegram"].texts == []
    assert stats["errors"] == 1


def test_partial_intent_read_back_is_never_sent():
    first, second = row(1, "telegram"), row(2, "telegram")
    outbox = FakeOutbox({"telegram": [first, second]})
    outbox.mark_sending_raises = True
    outbox.intent_state_rows = [
        marked_state(first),
        {**marked_state(second), "send_started_at": None},
    ]
    transports = {"telegram": FakeTransport([SendResult(True, 200, message_id="80")])}

    stats = drain(outbox, transports, channels=("telegram",))

    assert transports["telegram"].texts == []
    assert stats["errors"] == 1


def test_an_unreadable_intent_read_back_is_never_sent():
    item = row(1, "telegram")
    outbox = FakeOutbox({"telegram": [item]})
    outbox.mark_sending_raises = True
    outbox.intent_state_raises = True
    transports = {"telegram": FakeTransport([SendResult(True, 200, message_id="81")])}

    stats = drain(outbox, transports, channels=("telegram",))

    assert transports["telegram"].texts == []
    assert stats["errors"] == 1
    assert outbox.intent_state_calls == len(relay.INTENT_READ_DELAYS)


def test_release_is_used_instead_of_mark_attempt_for_unattempted_messages():
    """Two messages in one claim; the first fails, the second must be released,
    not charged as an attempt (which would steal a marked row)."""
    legs = [row(i, "telegram") for i in range(120)]  # must split into 2+ messages
    outbox = FakeOutbox({"telegram": legs})
    transports = {"telegram": FakeTransport([SendResult(False, 400, error="telegram 400: bad")])}
    drain(outbox, transports, channels=("telegram",))

    assert outbox.released, "the untouched message must be released"
    assert outbox.attempts == [], "a release must not charge an attempt"


def test_mark_sent_retries_after_a_transient_database_error():
    outbox = FakeOutbox({"telegram": [row(1, "telegram")]})
    outbox.mark_sent_failures = 2
    transports = {"telegram": FakeTransport([SendResult(True, 200, message_id="9")])}
    stats = drain(outbox, transports, channels=("telegram",))

    assert stats["sent"] == 1
    assert len(transports["telegram"].texts) == 1


class OneMessagePerClaimOutbox(FakeOutbox):
    """One row per claim, like the real RPC (one portfolio, one message)."""

    def claim(self, channel):
        rows = self.rows.get(channel) or []
        if not rows:
            return []
        self.rows[channel] = rows[1:]
        return [rows[0]]


def test_channels_are_interleaved_instead_of_drained_in_sequence():
    """Telegram's backlog must not queue Discord behind it.

    Sequential delivery of a 14-portfolio burst is 42 s on Telegram plus 28 s on
    Discord, which puts the last Discord post past the 60 s budget. The two
    budgets are independent, so round-robin spends them in parallel.
    """
    order: list[str] = []
    outbox = OneMessagePerClaimOutbox(
        {
            "telegram": [row(1, "telegram"), row(2, "telegram"), row(3, "telegram")],
            "discord": [row(11, "discord"), row(12, "discord"), row(13, "discord")],
        }
    )
    transports = {
        "telegram": FakeTransport([], order=order, name="telegram"),
        "discord": FakeTransport([], order=order, name="discord"),
    }
    stats = drain(outbox, transports)

    assert stats["messages"] == 6
    assert order == ["telegram", "discord"] * 3, order


def test_dry_run_does_not_flag_trades_older_than_the_live_window(monkeypatch):
    """43 trades in 48 h with nothing queued is normal: they are all older than two
    minutes. Only a trade inside the window with no queued row is a broken trigger."""

    class OldTradesOutbox:
        def pending(self, channel, limit=1):
            return []

        def recent_trade_count(self, minutes=2):
            return 0  # every trade is older than the window

        def recent_row_count(self, minutes=15):
            return 0

        def uncertain_count(self):
            return 0

    monkeypatch.setattr(relay, "_outbox", lambda: OldTradesOutbox())
    monkeypatch.setattr(relay, "_transports", lambda client: {"telegram": object()})

    assert relay.main(["--dry-run", "--channel", "telegram"]) == 0
