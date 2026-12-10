"""Predicates for the trade watcher: the two rules that misfired on 2026-12-10.

Hermetic: no network, no ssh, no database. Every case is a string or a datetime.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from scripts import trade_watch as tw


def _now() -> datetime:
    return datetime(2026, 12, 10, 14, 40, tzinfo=UTC)


def test_the_status_window_is_today_and_past_the_sweeps_grace(monkeypatch):
    """Unbounded counts reported 190 rows from August as this morning's failure."""
    monkeypatch.setattr(tw, "trading_day_start_utc_iso", lambda *a, **k: "2026-12-10T05:00:00+00:00")

    oldest, newest = tw.status_window(_now())

    assert oldest == "2026-12-10T05:00:00+00:00"
    assert newest == "2026-12-10T14:30:00+00:00"
    assert datetime.fromisoformat(newest) < _now()


def test_the_window_still_reaches_the_opens_own_legs(monkeypatch):
    """The 09:40 job must be able to see a 09:30 entry, or it cannot do its job at all."""
    monkeypatch.setattr(tw, "trading_day_start_utc_iso", lambda *a, **k: "2026-12-10T05:00:00+00:00")
    at_open_check = datetime(2026, 12, 10, 14, 40, 30, tzinfo=UTC)  # 09:40:30 ET

    _, newest = tw.status_window(at_open_check)

    assert datetime(2026, 12, 10, 14, 30, tzinfo=UTC) <= datetime.fromisoformat(newest)


def test_a_status_gap_query_is_bounded_on_both_ends(monkeypatch):
    monkeypatch.setattr(tw, "trading_day_start_utc_iso", lambda *a, **k: "2026-12-10T05:00:00+00:00")

    params = tw.status_gap_params("is.null", _now())

    assert ("alpaca_status", "is.null") in params
    assert ("executed_at", "gte.2026-12-10T05:00:00+00:00") in params
    assert ("executed_at", "lte.2026-12-10T14:30:00+00:00") in params


def test_one_dns_chain_is_one_weather_note():
    """The 06:32Z blip printed three root lines and was reported as three exceptions."""
    log = """
2026-12-10T02:53:57.421308368Z TypeError: BaseSelectRequestBuilder.order() got an unexpected keyword argument 'ascending'
2026-12-10T06:32:04.233944124Z     raise NameResolutionError(self.host, self, e) from e
2026-12-10T06:32:04.233948853Z urllib3.exceptions.NameResolutionError: HTTPSConnection(host='paper-api.alpaca.markets', port=443): Failed to resolve 'paper-api.alpaca.markets' ([Errno -5] No address associated with hostname)
2026-12-10T06:32:04.234025638Z urllib3.exceptions.MaxRetryError: HTTPSConnectionPool(host='paper-api.alpaca.markets', port=443): Max retries exceeded with url: /v2/account
2026-12-10T06:32:04.234138161Z requests.exceptions.ConnectionError: HTTPSConnectionPool(host='paper-api.alpaca.markets', port=443): Max retries exceeded with url: /v2/account
"""

    scan = tw.scan_worker_log(log)

    assert scan.weather == 1
    assert len(scan.faults) == 1
    assert "ascending" in scan.faults[0]


def test_the_same_fault_twice_in_one_second_is_one_entry():
    log = """
2026-12-10T15:00:00.100000000Z TypeError: cannot unmarshal graph_json
2026-12-10T15:00:00.900000000Z TypeError: cannot unmarshal graph_json
2026-12-10T15:00:01.100000000Z TypeError: cannot unmarshal graph_json
"""

    scan = tw.scan_worker_log(log)

    assert len(scan.faults) == 2


def test_a_connection_error_without_dns_text_is_a_fault():
    """A database or broker connection failure must not be waived as egress weather."""
    log = """
2026-12-10T15:00:00.500000000Z requests.exceptions.ConnectionError: could not connect to supabase: connection refused
"""

    scan = tw.scan_worker_log(log)

    assert scan.weather == 0
    assert len(scan.faults) == 1


def test_a_refused_connection_is_a_fault_not_weather():
    """`NewConnectionError: Connection refused` is a dead service, not an egress blip."""
    log = """
2026-12-10T15:00:00.500000000Z requests.exceptions.ConnectionError: HTTPConnectionPool(host='127.0.0.1', port=3000): Max retries exceeded with url: /rest/v1/trades (Caused by NewConnectionError("<urllib3.connection.HTTPConnection object>: Failed to establish a new connection: [Errno 111] Connection refused"))
"""

    scan = tw.scan_worker_log(log)

    assert scan.weather == 0
    assert len(scan.faults) == 1


def test_a_sustained_egress_failure_is_an_alert():
    """A blip is a note; four independent failures are an incident."""
    one = tw.scan_worker_log("2026-12-10T06:32:04.1Z urllib3.exceptions.NameResolutionError: Failed to resolve 'x'\n")
    many = tw.scan_worker_log(
        "".join(
            f"2026-12-10T06:3{i}:04.1Z urllib3.exceptions.NameResolutionError: Failed to resolve 'x'\n"
            for i in range(4)
        )
    )

    assert one.weather == 1
    assert tw.weather_alert(one) is None
    assert many.weather == 4
    assert "sustained" in (tw.weather_alert(many) or "")


@pytest.mark.parametrize("line", ["Traceback (most recent call last):", "    raise TypeError(e)"])
def test_traceback_furniture_is_not_an_exception(line: str):
    scan = tw.scan_worker_log(f"2026-12-10T15:00:00.500000000Z {line}\n")

    assert scan.faults == ()
    assert scan.weather == 0
