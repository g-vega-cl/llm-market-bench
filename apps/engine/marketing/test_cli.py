"""Hermetic tests for marketing.cli (trading-day guard, dry-run, graceful secret skip)."""

from __future__ import annotations

from pathlib import Path

import pytest

from marketing.cli import main
from marketing.queries import LeaderboardRow, PredictionRow, PremarketSnapshot, WeeklySnapshot
from marketing.telegram import DeliveryResult


class _FakeStore:
    def __init__(self, rows: tuple[PredictionRow, ...], weekly: WeeklySnapshot | None = None) -> None:
        self._rows = rows
        self._weekly = weekly
        self.called = False

    def fetch_premarket(self, target_date: str) -> PremarketSnapshot:
        self.called = True
        return PremarketSnapshot(target_date=target_date, rows=self._rows)

    def fetch_weekly(self, as_of_date: str) -> WeeklySnapshot:
        self.called = True
        if self._weekly is not None:
            return self._weekly
        return WeeklySnapshot(as_of_date, 30, (), None, None)


class _FakeTransport:
    def __init__(self, *, ok: bool = True) -> None:
        self.ok = ok
        self.photos: list[bytes] = []
        self.texts: list[str] = []

    def send_photo(self, png_bytes: bytes, caption: str, filename: str) -> DeliveryResult:
        self.photos.append(png_bytes)
        if not self.ok:
            return DeliveryResult(ok=False, status=500, error="telegram 500")
        return DeliveryResult(ok=True, status=200, message_id="10")

    def send_text(self, text: str) -> DeliveryResult:
        self.texts.append(text)
        return DeliveryResult(ok=True, status=200, message_id="11")


def test_cli_skips_non_trading_day_without_db_or_telegram(capsys: pytest.CaptureFixture[str]) -> None:
    store = _FakeStore(())
    code = main(["--event", "daily_premarket", "--date", "2026-12-12"], store=store)
    assert code == 0
    assert store.called is False
    assert "non-trading day" in capsys.readouterr().out.lower()


def test_cli_dry_run_writes_png_and_txt_without_telegram_secrets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("TELEGRAM_OPERATOR_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_OPERATOR_CHAT_ID", raising=False)

    store = _FakeStore(
        (
            PredictionRow(
                ticker="SPY",
                target_date="2026-12-10",
                model_name="deepseek-flash",
                predicted_direction="UP",
                confidence=75.0,
            ),
        )
    )
    code = main(
        ["--event", "daily_premarket", "--date", "2026-12-10", "--dry-run", "--out-dir", str(tmp_path)],
        store=store,
    )
    assert code == 0
    png_path = tmp_path / "daily_premarket_2026-12-10.png"
    txt_path = tmp_path / "daily_premarket_2026-12-10.txt"
    assert png_path.is_file()
    assert png_path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    assert "09:15 ET" in txt_path.read_text()
    assert "daily_premarket_2026-12-10.png" in capsys.readouterr().out


def test_cli_skips_cleanly_when_telegram_secrets_missing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("TELEGRAM_OPERATOR_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_OPERATOR_CHAT_ID", raising=False)
    store = _FakeStore(())

    code = main(["--event", "daily_premarket", "--date", "2026-12-10"], store=store)
    assert code == 0
    assert store.called is False
    assert "skipping" in capsys.readouterr().out.lower()


def test_cli_fails_closed_when_db_snapshot_empty(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    store = _FakeStore(())
    code = main(
        ["--event", "daily_premarket", "--date", "2026-12-10", "--dry-run", "--out-dir", str(tmp_path)],
        store=store,
    )
    assert code == 0
    assert list(tmp_path.iterdir()) == []
    assert "no grounded rows" in capsys.readouterr().out.lower()


def test_cli_weekly_runs_on_sunday_and_delivers_via_transport(capsys: pytest.CaptureFixture[str]) -> None:
    weekly = WeeklySnapshot(
        as_of_date="2026-12-13",
        window_days=30,
        leaderboard=(LeaderboardRow("gpt-6-luna", "GPT-6 Luna", "llm", 3.5, 60.0, 12, True, 1),),
        spy_return_pct=1.0,
        latest_experiment=None,
    )
    store = _FakeStore((), weekly=weekly)
    transport = _FakeTransport(ok=True)

    code = main(["--event", "weekly_digest", "--date", "2026-12-13"], store=store, transport=transport)  # type: ignore[arg-type]
    assert code == 0
    assert store.called is True
    assert len(transport.photos) == 1
    assert len(transport.texts) == 1
    assert "sent weekly_digest draft" in capsys.readouterr().out


def test_cli_returns_nonzero_when_telegram_delivery_fails(capsys: pytest.CaptureFixture[str]) -> None:
    store = _FakeStore(
        (
            PredictionRow(
                ticker="SPY",
                target_date="2026-12-10",
                model_name="deepseek-flash",
                predicted_direction="UP",
                confidence=70.0,
            ),
        )
    )
    transport = _FakeTransport(ok=False)

    code = main(["--event", "daily_premarket", "--date", "2026-12-10"], store=store, transport=transport)  # type: ignore[arg-type]
    assert code == 1
    assert "delivery failed" in capsys.readouterr().err.lower()


def test_cli_handles_validation_value_error_cleanly(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    bad_weekly = WeeklySnapshot(
        as_of_date="2026-12-13",
        window_days=30,
        leaderboard=(LeaderboardRow("user-bot:1", "alpha.io", "user_bot", 9.0, 70.0, 5, True, 1),),
        spy_return_pct=None,
        latest_experiment=None,
    )
    store = _FakeStore((), weekly=bad_weekly)

    code = main(
        ["--event", "weekly_digest", "--date", "2026-12-13", "--dry-run", "--out-dir", str(tmp_path)],
        store=store,
    )
    assert code == 1
    assert "render rejected" in capsys.readouterr().err.lower()
