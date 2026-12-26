"""Unit tests for the local workflow dispatcher (Fedora primary + MiniPC fallback)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

import httpx
import pytest

from scripts import workflow_dispatcher as wd

ET = ZoneInfo("America/New_York")


def _utc(year: int, month: int, day: int, hour: int, minute: int) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=ET).astimezone(UTC)


class _FakeResponse:
    def __init__(self, status_code: int, json_data: dict | None = None, text: str = ""):
        self.status_code = status_code
        self._json_data = json_data or {}
        self.text = text

    @property
    def is_success(self) -> bool:
        return 200 <= self.status_code < 300

    def json(self) -> dict:
        return self._json_data


def _make_client(responses: list[_FakeResponse | Exception]) -> MagicMock:
    client = MagicMock(spec=httpx.Client)
    queue = list(responses)

    def _request(*args, **kwargs):
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    client.get.side_effect = _request
    client.post.side_effect = _request
    return client


def test_slots_cover_expected_et_schedule():
    by_name = {s.name: s for s in wd.SLOTS}
    assert set(by_name.keys()) == {
        "newsletter-open",
        "ingest-open",
        "ingest-midday",
        "ingest-close",
        "newsletter-close",
    }
    assert (by_name["newsletter-open"].hour, by_name["newsletter-open"].minute) == (9, 17)
    assert by_name["newsletter-open"].workflow_file == "generate-newsletter.yml"
    assert by_name["newsletter-open"].inputs == {"session": "open"}
    assert by_name["newsletter-open"].fallback_max_offset_minutes == 12

    assert (by_name["ingest-open"].hour, by_name["ingest-open"].minute) == (9, 35)
    assert (by_name["ingest-midday"].hour, by_name["ingest-midday"].minute) == (11, 35)
    assert (by_name["ingest-close"].hour, by_name["ingest-close"].minute) == (15, 30)
    assert (by_name["newsletter-close"].hour, by_name["newsletter-close"].minute) == (17, 0)
    assert by_name["newsletter-close"].inputs == {"session": "close"}


@pytest.mark.parametrize(
    "month,day",
    [
        (7, 15),  # EDT (UTC-4)
        (1, 15),  # EST (UTC-5)
    ],
)
def test_due_fallback_slots_respects_dst_and_window(month: int, day: int):
    # At slot+1m (09:18 ET): too early for fallback (primary gets 2 min head start)
    assert wd.due_fallback_slots(_utc(2026, month, day, 9, 18)) == []

    # At slot+2m (09:19 ET): inside fallback window
    due = wd.due_fallback_slots(_utc(2026, month, day, 9, 19))
    assert [s.name for s in due] == ["newsletter-open"]

    # At slot+11m (09:28 ET): still inside fallback window (< 09:29)
    due = wd.due_fallback_slots(_utc(2026, month, day, 9, 28))
    assert [s.name for s in due] == ["newsletter-open"]

    # At slot+12m (09:29 ET): refused so stale open briefing never runs at/after 09:29
    assert wd.due_fallback_slots(_utc(2026, month, day, 9, 29)) == []

    # Other slots also follow [slot+2m, slot+12m)
    assert [s.name for s in wd.due_fallback_slots(_utc(2026, month, day, 9, 37))] == ["ingest-open"]
    assert wd.due_fallback_slots(_utc(2026, month, day, 9, 47)) == []
    assert [s.name for s in wd.due_fallback_slots(_utc(2026, month, day, 11, 37))] == ["ingest-midday"]
    assert [s.name for s in wd.due_fallback_slots(_utc(2026, month, day, 15, 32))] == ["ingest-close"]
    assert [s.name for s in wd.due_fallback_slots(_utc(2026, month, day, 17, 2))] == ["newsletter-close"]


def test_due_fallback_slots_skips_weekends():
    # 2026-07-18 is Saturday, 2026-07-19 is Sunday
    assert wd.due_fallback_slots(_utc(2026, 7, 18, 9, 20)) == []
    assert wd.due_fallback_slots(_utc(2026, 7, 19, 9, 20)) == []
    assert wd.due_fallback_slots(_utc(2026, 7, 18, 17, 2)) == []


def test_has_existing_run_in_window_detects_matching_run():
    slot = wd.get_slot("newsletter-open")
    now = _utc(2026, 7, 15, 9, 20)
    run_time = _utc(2026, 7, 15, 9, 17).isoformat().replace("+00:00", "Z")
    client = _make_client([_FakeResponse(200, {"workflow_runs": [{"created_at": run_time}]})])

    assert wd.has_existing_run_in_window(client, slot, now, token="tok") is True
    assert client.get.call_count == 1
    assert "generate-newsletter.yml/runs" in client.get.call_args.args[0]


def test_has_existing_run_in_window_ignores_old_runs():
    slot = wd.get_slot("ingest-midday")
    now = _utc(2026, 7, 15, 11, 38)
    earlier_run = _utc(2026, 7, 15, 9, 35).isoformat().replace("+00:00", "Z")
    client = _make_client([_FakeResponse(200, {"workflow_runs": [{"created_at": earlier_run}]})])

    assert wd.has_existing_run_in_window(client, slot, now, token="tok") is False


def test_dispatch_slot_skips_when_run_already_exists():
    slot = wd.get_slot("ingest-open")
    now = _utc(2026, 7, 15, 9, 37)
    run_time = _utc(2026, 7, 15, 9, 35).isoformat().replace("+00:00", "Z")
    client = _make_client([_FakeResponse(200, {"workflow_runs": [{"created_at": run_time}]})])

    result = wd.dispatch_slot(slot, now=now, token="tok", client=client, sleep_fn=lambda _: None)

    assert result == "skipped_existing"
    assert client.post.call_count == 0


def test_dispatch_slot_posts_when_no_existing_run():
    slot = wd.get_slot("newsletter-open")
    now = _utc(2026, 7, 15, 9, 20)
    client = _make_client(
        [
            _FakeResponse(200, {"workflow_runs": []}),
            _FakeResponse(204),
        ]
    )

    result = wd.dispatch_slot(slot, now=now, token="tok", client=client, sleep_fn=lambda _: None)

    assert result == "dispatched"
    assert client.post.call_count == 1
    assert client.post.call_args.kwargs["json"] == {"ref": "main", "inputs": {"session": "open"}}


def test_dispatch_slot_retries_on_transient_5xx():
    slot = wd.get_slot("ingest-close")
    now = _utc(2026, 7, 15, 15, 32)
    sleeps: list[float] = []
    client = _make_client(
        [
            _FakeResponse(200, {"workflow_runs": []}),
            _FakeResponse(502, text="bad gateway"),
            _FakeResponse(204),
        ]
    )

    result = wd.dispatch_slot(slot, now=now, token="tok", client=client, sleep_fn=sleeps.append)

    assert result == "dispatched"
    assert client.post.call_count == 2
    assert len(sleeps) == 1


def test_dispatch_slot_raises_after_exhausted_retries():
    slot = wd.get_slot("ingest-close")
    now = _utc(2026, 7, 15, 15, 32)
    client = _make_client(
        [
            _FakeResponse(200, {"workflow_runs": []}),
            _FakeResponse(500, text="boom"),
            _FakeResponse(500, text="boom"),
            _FakeResponse(500, text="boom"),
        ]
    )

    with pytest.raises(RuntimeError, match="Failed to dispatch ingest.yml"):
        wd.dispatch_slot(slot, now=now, token="tok", client=client, sleep_fn=lambda _: None)


def test_dispatch_slot_dry_run_skips_post():
    slot = wd.get_slot("newsletter-close")
    now = _utc(2026, 7, 15, 17, 2)
    client = _make_client([_FakeResponse(200, {"workflow_runs": []})])

    result = wd.dispatch_slot(slot, now=now, token="tok", dry_run=True, client=client, sleep_fn=lambda _: None)

    assert result == "dry_run"
    assert client.post.call_count == 0


def test_dispatch_slot_fails_closed_when_runs_check_errors():
    slot = wd.get_slot("ingest-open")
    now = _utc(2026, 7, 15, 9, 37)
    client = _make_client([_FakeResponse(500, text="github error")])

    with pytest.raises(RuntimeError, match="Failed to check existing runs"):
        wd.dispatch_slot(slot, now=now, token="tok", client=client, sleep_fn=lambda _: None)
    assert client.post.call_count == 0


def test_resolve_token_prefers_env_and_falls_back_to_gh_only_when_allowed(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("GITHUB_PAT_TOKEN", "pat-token")
    monkeypatch.setenv("GITHUB_PAT", "env-token")
    assert wd.resolve_token(allow_gh_cli=False) == "pat-token"

    monkeypatch.delenv("GITHUB_PAT_TOKEN", raising=False)
    assert wd.resolve_token(allow_gh_cli=False) == "env-token"

    monkeypatch.delenv("GITHUB_PAT", raising=False)
    assert wd.resolve_token(allow_gh_cli=False) is None

    with patch("scripts.workflow_dispatcher.subprocess.check_output", return_value="gh-token\n") as mock_co:
        assert wd.resolve_token(allow_gh_cli=True) == "gh-token"
        assert mock_co.called


def test_write_heartbeat_creates_file(tmp_path: Path):
    hb = tmp_path / "workflow_dispatcher.heartbeat"
    wd.write_heartbeat(hb)
    assert hb.exists()
    assert hb.read_text().strip() != ""


def test_run_loop_iteration_skips_cleanly_without_token(tmp_path: Path):
    hb = tmp_path / "workflow_dispatcher.heartbeat"
    dispatched: set[tuple[str, str]] = set()
    now = _utc(2026, 7, 15, 9, 20)

    count = wd.run_loop_iteration(
        now=now,
        token=None,
        seen=dispatched,
        heartbeat_path=hb,
    )

    assert count == 0
    assert hb.exists()
    assert dispatched == set()


def test_run_loop_iteration_dedupes_seen_slot_in_memory(tmp_path: Path):
    hb = tmp_path / "workflow_dispatcher.heartbeat"
    dispatched: set[tuple[str, str]] = set()
    now = _utc(2026, 7, 15, 9, 20)
    client = _make_client([_FakeResponse(200, {"workflow_runs": []}), _FakeResponse(204)])

    first = wd.run_loop_iteration(
        now=now,
        token="tok",
        seen=dispatched,
        heartbeat_path=hb,
        client=client,
        sleep_fn=lambda _: None,
    )
    second = wd.run_loop_iteration(
        now=now,
        token="tok",
        seen=dispatched,
        heartbeat_path=hb,
        client=client,
        sleep_fn=lambda _: None,
    )

    assert first == 1
    assert second == 0
    assert client.post.call_count == 1
