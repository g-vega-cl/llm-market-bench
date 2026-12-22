"""Hermetic regression tests for apps/engine/scripts/trade_watch.py.

No network, no ssh, no sleep, no database.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime

from scripts import trade_watch as tw


def test_remote_containers_include_all_secondary_services():
    required = {
        "market-bench-live-spy-trader",
        "market-bench-archive-postgrest-replica",
        "free-llm-proxy-secondary",
        "market-bench-trade-broadcast",
        "market-bench-mtm-loop",
        "market-bench-archive-proxy-replica",
        "market-bench-archive-db-replica",
    }
    assert required <= set(tw.REMOTE_CONTAINERS)


def test_parse_container_count_handles_non_numeric_stderr_and_zero_matches():
    assert tw.parse_container_count(0, "market-bench-archive-db\nother\n", ["market-bench-archive-db"]) == 1
    assert tw.parse_container_count(0, "", ["market-bench-archive-db"]) == 0
    assert tw.parse_container_count(0, "docker: permission denied", ["market-bench-archive-db"]) == 0
    assert tw.parse_container_count(1, "0", None) == 0
    assert tw.parse_container_count(255, "ssh: connect to host failed", ["market-bench-archive-db"]) is None
    assert tw.parse_container_count(255, "ssh: connect to host failed", None) is None
    assert tw.parse_container_count(0, "not-a-number", None) is None


def test_root_error_matches_lowercase_socket_gaierror():
    log = "2026-12-20T10:00:00.123Z socket.gaierror: [Errno -2] Name or service not known\n"
    scan = tw.scan_worker_log(log)
    assert scan.weather == 1
    assert scan.faults == ()

    unusual = "2026-12-20T10:00:00.123Z socket.gaierror: unexpected resolver state\n"
    fault_scan = tw.scan_worker_log(unusual)
    assert fault_scan.weather == 0
    assert len(fault_scan.faults) == 1


def test_network_is_unreachable_and_errno_101_are_weather():
    for msg in (
        "OSError: [Errno 101] Network is unreachable",
        "urllib3.exceptions.ProtocolError: Network is unreachable",
        "httpx.ConnectError: [Errno 101] connection failed",
    ):
        scan = tw.scan_worker_log(f"2026-12-20T10:00:00.0Z {msg}\n")
        assert scan.weather == 1, msg
        assert scan.faults == (), msg


def test_weather_alert_ignores_isolated_blips_spread_over_23h_but_alerts_on_burst():
    spread_log = "".join(
        f"2026-12-20T{hour:02d}:00:00.0Z urllib3.exceptions.NameResolutionError: Failed to resolve 'x'\n"
        for hour in (1, 7, 14, 22)
    )
    spread = tw.scan_worker_log(spread_log)
    assert spread.weather == 4
    assert spread.max_weather_burst == 1
    assert tw.weather_alert(spread) is None

    burst_log = "".join(
        f"2026-12-20T10:0{minute}:00.0Z urllib3.exceptions.NameResolutionError: Failed to resolve 'x'\n"
        for minute in range(4)
    )
    burst = tw.scan_worker_log(burst_log)
    assert burst.weather == 4
    assert burst.max_weather_burst == 4
    assert "sustained" in (tw.weather_alert(burst) or "")


def test_main_uses_nullslast_preserves_checked_at_on_ssh_fail_and_keeps_duplicates_on_db_error(
    monkeypatch, tmp_path, capsys
):
    state_file = tmp_path / "trade_watch_state.json"
    prev_ts = "2026-12-20T13:00:00+00:00"
    state_file.write_text(json.dumps({"checked_at": prev_ts, "duplicates": 7}))
    monkeypatch.setattr(tw, "STATE", state_file)

    queries: list[tuple[str, dict]] = []

    def fake_q(path: str, **params):
        queries.append((path, params))
        if path == "attestation_coverage_daily":
            return [
                {"trades": 1, "verified": 1, "pending_venue": 0, "not_sent": 0, "unattested": 0, "verified_pct": 100}
            ]
        if path == "order_attestations" and params.get("status") == "eq.PENDING_OPEN":
            return []
        if path == "order_attestations" and params.get("limit") == 1:
            return [{"submitted_at": "2026-12-20T13:05:00+00:00"}]
        if path == "trades" and params.get("limit") == 1:
            return [{"executed_at": "2026-12-20T13:05:00+00:00", "ticker": "SPY", "signal": "BUY"}]
        return []

    def fake_count(path: str, params=None, column="id"):
        if params and ("duplicate_of", "not.is.null") in params:
            return None  # transient DB read error
        return 0

    def fake_sh(cmd: str, timeout: int = 30):
        if "ssh " in cmd and "docker logs" in cmd:
            return 255, "ssh: connection timed out"
        if "ssh " in cmd:
            return 0, "\n".join(tw.REMOTE_CONTAINERS)
        return 0, "\n".join(tw.LOCAL_CONTAINERS)

    class _FakeResp:
        status_code = 200

        def json(self):
            return {"status": "ACTIVE", "cash": "10000"}

    def fake_get(url: str, *a, **k):
        class _Resp(_FakeResp):
            def json(self):
                return [] if "/v2/positions" in url else {"status": "ACTIVE", "cash": "10000"}

        return _Resp()

    class _FixedDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            base = datetime(2026, 12, 20, 15, 0, tzinfo=UTC)
            return base.astimezone(tz) if tz else base.replace(tzinfo=None)

    monkeypatch.setattr(tw, "q", fake_q)
    monkeypatch.setattr(tw, "count", fake_count)
    monkeypatch.setattr(tw, "sh", fake_sh)
    monkeypatch.setattr(tw, "datetime", _FixedDatetime)
    monkeypatch.setattr(tw.requests, "get", fake_get)
    monkeypatch.setattr(tw, "receipt_keep_shares", lambda: {})

    tw.main()

    out = capsys.readouterr().out
    saved = json.loads(state_file.read_text())
    assert saved["checked_at"] == prev_ts, "SSH log failure must not advance checked_at"
    assert saved["duplicates"] == 7, "transient DB read error must not reset duplicates to 0"
    assert "duplicate fill count unreadable" in out
    assert "worker log unreadable" in out

    newest_receipt_calls = [p for path, p in queries if path == "order_attestations" and p.get("limit") == 1]
    assert newest_receipt_calls and newest_receipt_calls[0].get("order") == "submitted_at.desc.nullslast"


def test_main_handles_remote_non_numeric_stderr_and_distinguishes_zero_matches(monkeypatch, tmp_path, capsys):
    state_file = tmp_path / "trade_watch_state.json"
    monkeypatch.setattr(tw, "STATE", state_file)

    def fake_sh(cmd: str, timeout: int = 30):
        if "ssh " in cmd and "docker logs" in cmd:
            return 0, ""
        if "ssh " in cmd:
            return 0, ""  # SSH OK, zero matching containers running
        return 0, "permission denied while trying to connect"

    monkeypatch.setattr(tw, "sh", fake_sh)
    monkeypatch.setattr(tw, "q", lambda *a, **k: [])
    monkeypatch.setattr(tw, "count", lambda *a, **k: 0)

    def fake_get(url: str, *a, **k):
        class _FakeResp:
            status_code = 200

            def json(self):
                return [] if "/v2/positions" in url else {"status": "ACTIVE", "cash": "10000"}

        return _FakeResp()

    monkeypatch.setattr(tw.requests, "get", fake_get)
    monkeypatch.setattr(tw, "receipt_keep_shares", lambda: {})

    tw.main()
    out = capsys.readouterr().out
    assert "local containers 0/" in out
    assert f"minipc containers 0/{len(tw.REMOTE_CONTAINERS)}" in out
    assert "minipc unreachable" not in out


def _close_watch(monkeypatch, tmp_path, *, positions, keep):
    """Run main() at 16:05 ET Monday with the given primary positions and keep set."""
    state_file = tmp_path / "trade_watch_state.json"
    monkeypatch.setattr(tw, "STATE", state_file)

    def fake_sh(cmd: str, timeout: int = 30):
        if "ssh " in cmd and "docker logs" in cmd:
            return 0, ""
        if "ssh " in cmd:
            return 0, "\n".join(tw.REMOTE_CONTAINERS)
        return 0, "\n".join(tw.LOCAL_CONTAINERS)

    def fake_get(url: str, *a, **k):
        class _FakeResp:
            status_code = 200

            def json(self):
                if "/v2/positions" in url:
                    return positions
                if "/v2/account" in url:
                    return {"status": "ACTIVE", "cash": "10000"}
                return []

        return _FakeResp()

    class _FixedDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            base = datetime(2026, 12, 21, 21, 5, tzinfo=UTC)  # 16:05 ET Monday
            return base.astimezone(tz) if tz else base.replace(tzinfo=None)

    def fake_q(path: str, **params):
        if path == "attestation_coverage_daily":
            return [
                {"trades": 1, "verified": 1, "pending_venue": 0, "not_sent": 0, "unattested": 0, "verified_pct": 100}
            ]
        return []

    def fake_count(path: str, params=None, column="id"):
        return 45 if any(key == "kind" and value == "eq.flatten" for key, value in (params or [])) else 0

    monkeypatch.setattr(tw, "q", fake_q)
    monkeypatch.setattr(tw, "count", fake_count)
    monkeypatch.setattr(tw, "sh", fake_sh)
    monkeypatch.setattr(tw, "datetime", _FixedDatetime)
    monkeypatch.setattr(tw.requests, "get", fake_get)
    monkeypatch.setattr(tw, "_secondary_positions", lambda: [])
    monkeypatch.setattr(tw, "receipt_keep_shares", lambda: keep)


def test_main_does_not_alert_on_a_kept_receipt_share(monkeypatch, tmp_path, capsys):
    """2026-12-21: 45 flatten rows and XBI x2 on the primary are the keep set, not a miss."""
    _close_watch(monkeypatch, tmp_path, positions=[{"symbol": "XBI", "qty": "2"}], keep={"XBI": 2})

    tw.main()
    out = capsys.readouterr().out

    assert "ALERTS: none" in out
    assert "kept=2 residual=0" in out


def test_main_alerts_on_a_venue_position_past_the_keep_set(monkeypatch, tmp_path, capsys):
    _close_watch(monkeypatch, tmp_path, positions=[{"symbol": "XBI", "qty": "3"}], keep={"XBI": 2})

    tw.main()
    out = capsys.readouterr().out

    assert "45 flatten row(s) for today's session but 1 position(s) still open at the venue (XBI x1)" in out
