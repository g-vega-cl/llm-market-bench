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


def test_an_httpcore_dns_chain_is_one_weather_note_not_two_faults():
    """httpx/httpcore wrap one resolver failure in ConnectError; it is one egress blip."""
    log = """
2026-12-17T01:47:52.518989698Z Traceback (most recent call last):
2026-12-17T01:47:52.519193763Z httpcore.ConnectError: [Errno -5] No address associated with hostname
2026-12-17T01:47:52.519201759Z The above exception was the direct cause of the following exception:
2026-12-17T01:47:52.519209674Z Traceback (most recent call last):
2026-12-17T01:47:52.519373984Z httpx.ConnectError: [Errno -5] No address associated with hostname
"""

    scan = tw.scan_worker_log(log)

    assert scan.faults == ()
    assert scan.weather == 1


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


def test_an_edge_unreachable_503_is_weather_not_a_fault():
    """The edge answers a transport failure in PostgREST's shape, so one line carries the cause.

    Before the edge fix the same event surfaced as an `APIError` ('JSON could not be generated',
    code 503) with the nginx body buried in `details`, which counted as a worker fault on every
    transient path blip.
    """
    log = """
2026-12-11T13:07:19.924624219Z postgrest.exceptions.APIError: {'message': 'The edge could not reach the upstream node for this request', 'code': 'PGRST_EDGE_UNREACHABLE', 'hint': 'Writes route to the primary, reads to the local replica; retry on the next cycle', 'details': 'no response headers from the upstream (transport failure)'}
"""

    scan = tw.scan_worker_log(log)

    assert scan.weather == 1
    assert scan.faults == ()
    assert tw.weather_alert(scan) is None


def test_an_upstream_5xx_is_a_fault_not_weather():
    """The edge separates 'answered an error' from 'could not reach it'; only the latter is weather."""
    log = """
2026-12-11T13:07:19.924624219Z postgrest.exceptions.APIError: {'message': 'The upstream node answered an error', 'code': 'PGRST_EDGE_UPSTREAM_ERROR', 'hint': 'A 5xx from the upstream, not a transport failure', 'details': 'upstream answered a failure status'}
"""

    scan = tw.scan_worker_log(log)

    assert scan.weather == 0
    assert len(scan.faults) == 1


def test_a_sustained_edge_outage_still_alerts():
    """A genuinely unreachable primary fails every poll: that must escalate, not be waived."""
    log = "".join(
        f"2026-12-11T13:0{i}:19.9Z postgrest.exceptions.APIError: "
        "{'message': 'Primary write node unreachable from edge', 'code': 'PGRST_EDGE_UNREACHABLE'}\n"
        for i in range(4)
    )

    scan = tw.scan_worker_log(log)

    assert scan.faults == ()
    assert "sustained" in (tw.weather_alert(scan) or "")


@pytest.mark.parametrize("line", ["Traceback (most recent call last):", "    raise TypeError(e)"])
def test_traceback_furniture_is_not_an_exception(line: str):
    scan = tw.scan_worker_log(f"2026-12-10T15:00:00.500000000Z {line}\n")

    assert scan.faults == ()
    assert scan.weather == 0


# --- the close-time flatten verdict ---------------------------------------------


def test_the_flatten_alert_names_what_the_venue_still_holds():
    """'0 rows' alone cannot be acted on: 53 open positions is the consequence."""
    alert = tw.flatten_alert(0, 53)

    assert alert is not None
    assert "53 position(s)" in alert


def test_the_flatten_alert_is_silent_once_rows_land_and_the_book_is_flat():
    assert tw.flatten_alert(17, 0) is None


def test_a_flat_book_needs_no_flatten_rows():
    """Lanes that exit to zero leave the flatten nothing to send; that is a pass, not a FAIL."""
    assert tw.flatten_alert(0, 0) is None


def test_flatten_rows_whose_sells_were_rejected_still_alert():
    """53 rows and 53 open positions is the failure: rows alone cannot be the pass condition."""
    alert = tw.flatten_alert(53, 53)

    assert alert is not None
    assert "53 flatten row(s)" in alert
    assert "53 position(s)" in alert


def test_the_flatten_alert_is_honest_when_the_venue_could_not_be_read():
    alert = tw.flatten_alert(0, "?")

    assert alert is not None
    assert "position count unknown" in alert


def test_an_unreadable_flatten_count_is_not_reported_as_zero_rows():
    alert = tw.flatten_alert(None, 53)

    assert alert is not None
    assert "unreadable" in alert


def test_flatten_rows_with_an_unreadable_venue_count_still_alert():
    """Rows prove the sweep ran; they do not prove the book is flat."""
    alert = tw.flatten_alert(53, "?")

    assert alert is not None
    assert "unreadable" in alert


def test_a_flat_book_passes_even_when_the_row_count_is_unreadable():
    """Positions are the stronger evidence: nothing was open, so no flatten was needed."""
    assert tw.flatten_alert(None, 0) is None


def test_flatten_rows_are_counted_by_the_session_date_in_the_client_order_id():
    """Overnight-queued orders are re-stamped at 04:01 ET the next day; the cid keeps the session."""
    params = tw.flatten_day_params("2026-12-15")

    assert ("kind", "eq.flatten") in params
    assert any(column == "client_order_id" and "20261215" in value for column, value in params)
    assert all(column != "day" for column, _ in params), "submitted_at::date is the next day for a queued order"


# --- both accounts, and a broken read is not an empty account --------------------


def _alpaca(monkeypatch, body, *, key: str | None = "k2", secret: str | None = "s2"):
    import core.config as cfg

    monkeypatch.setattr(cfg, "ALPACA_API_KEY_ACC0002", key, raising=False)
    monkeypatch.setattr(cfg, "ALPACA_SECRET_KEY_ACC0002", secret, raising=False)
    monkeypatch.setattr(cfg, "ALPACA_PAPER_ENDPOINT", "https://paper.example", raising=False)

    class _Resp:
        def json(self):
            if isinstance(body, Exception):
                raise body
            return body

    monkeypatch.setattr(tw.requests, "get", lambda *a, **k: _Resp())


def test_the_position_count_sums_both_accounts(monkeypatch):
    _alpaca(monkeypatch, [{"symbol": "A"}, {"symbol": "B"}])

    assert tw._total_positions([{"symbol": "C"}], tw._secondary_positions()) == 3


def test_an_error_body_is_not_an_empty_second_account(monkeypatch):
    """`{'message': 'unauthorized.'}` parses fine and must not count as zero positions."""
    _alpaca(monkeypatch, {"message": "unauthorized."})

    assert tw._total_positions([{"symbol": "C"}], tw._secondary_positions()) == "?"


def test_a_secondary_read_failure_is_unknown_not_half(monkeypatch):
    _alpaca(monkeypatch, ConnectionError("blip"))

    assert tw._total_positions([{"symbol": "C"}], tw._secondary_positions()) == "?"


def test_a_single_account_deployment_reports_the_primary_count(monkeypatch):
    _alpaca(monkeypatch, [], key=None, secret=None)

    assert tw._total_positions([{"symbol": "A"}, {"symbol": "B"}, {"symbol": "C"}], tw._secondary_positions()) == 3


# --- the close flatten keeps invented receipt shares, so the venue is not "open" ---


def test_kept_receipt_shares_are_not_residual_positions():
    """2026-12-21: 45 flatten rows and XBI x2 still on the primary — the keep set, not a miss."""
    primary = [{"symbol": "XBI", "qty": "2"}]

    assert tw.residual_positions(primary, [], {"XBI": 2}) == {}
    assert tw.flatten_alert(45, len(tw.residual_positions(primary, [], {"XBI": 2}))) is None


def test_a_share_beyond_the_keep_set_is_still_open():
    primary = [{"symbol": "XBI", "qty": "3"}]

    assert tw.residual_positions(primary, [], {"XBI": 2}) == {"XBI": 1}


def test_the_keep_set_covers_only_the_primary():
    """The keep column exists because a non-shortable exit routes to the primary; a
    leftover on the secondary is never explained by it."""
    assert tw.residual_positions([], [{"symbol": "XBI", "qty": "1"}], {"XBI": 2}) == {"XBI": 1}


def test_a_short_position_is_never_covered_by_the_long_keep_set():
    assert tw.residual_positions([{"symbol": "XBI", "qty": "-2"}], [], {"XBI": 2}) == {"XBI": 2}


def test_a_fractional_residue_is_not_truncated_into_flat():
    assert tw.residual_positions([{"symbol": "XBI", "qty": "2.5"}], [], {"XBI": 2}) == {"XBI": 0.5}


def test_an_unreadable_keep_set_is_not_an_empty_one():
    """Fail closed: counting the kept shares as residual would alert every close; counting
    them as absent would hide a genuinely unreadable ledger read."""
    residual = tw.residual_positions([{"symbol": "XBI", "qty": "2"}], [], None)

    assert residual == "?"
    assert tw.flatten_alert(45, "?") is not None


def test_a_non_list_position_body_is_unreadable():
    assert tw.residual_positions({"message": "unauthorized."}, [], {"XBI": 2}) == "?"
    assert tw.residual_positions([], {"message": "unauthorized."}, {"XBI": 2}) == "?"


def test_the_flatten_alert_names_the_residual_symbols():
    alert = tw.flatten_alert(45, 1, "XBI x2")

    assert alert is not None
    assert "XBI x2" in alert


def test_the_keep_set_needs_primary_keys(monkeypatch):
    import core.config as cfg

    monkeypatch.setattr(cfg, "ALPACA_API_KEY", None, raising=False)

    assert tw.receipt_keep_shares() is None


def test_a_claim_that_never_became_an_order_is_a_fault():
    """A SUBMITTING row has no submitted_at, so the age bound must be its refreshed_at."""
    params = tw.stuck_claim_params(_now())

    assert ("status", "eq.SUBMITTING") in params
    assert ("kind", "eq.trade") in params
    assert ("refreshed_at", "lt.2026-12-10T14:30:00+00:00") in params
    assert any(k.startswith("gte.") for _, k in params), "an unbounded count re-alerts on old rows"


# --- NO_MIRROR legs that are the design, not a missed mirror ----------------------


def test_swarm_and_crypto_short_no_mirror_legs_are_not_gaps():
    """Swarm books never mirror; Alpaca paper cannot short spot crypto either."""
    owners = {
        "pf-swarm": ("swarm-live-btc-momentum", "swarm"),
        "pf-swarm-owner": ("swarm-exp-momentum", "benchmark"),
        "pf-btc": ("live-btc-trader", "benchmark"),
        "pf-picks": ("sys-picks-consensus", "benchmark"),
    }
    cases = [
        ({"portfolio_id": "pf-swarm", "ticker": "SPY", "signal": "BUY", "reasoning_source": "swarm"}, True),
        ({"portfolio_id": "pf-swarm-owner", "ticker": "SPY", "signal": "BUY"}, True),
        ({"portfolio_id": "pf-btc", "ticker": "BTC/USD", "signal": "SHORT", "reasoning_source": "swarm"}, True),
        ({"portfolio_id": "pf-btc", "ticker": "BTC/USD", "signal": "COVER"}, True),
        ({"portfolio_id": "pf-picks", "ticker": "SPY", "signal": "SELL"}, False),
        ({"portfolio_id": "pf-btc", "ticker": "BTC/USD", "signal": "BUY"}, False),
        ({"portfolio_id": "pf-unknown", "ticker": "SPY", "signal": "SELL"}, False),
    ]
    for trade, expected in cases:
        assert tw.is_intentional_no_mirror(trade, owners) is expected, trade


def test_the_no_mirror_gap_count_excludes_designed_no_mirror_legs(monkeypatch):
    monkeypatch.setattr(tw, "trading_day_start_utc_iso", lambda *a, **k: "2026-12-28T05:00:00+00:00")
    now = datetime(2026, 12, 28, 21, 16, tzinfo=UTC)

    def fake_q(path, **params):
        if path == "trades":
            return [
                {
                    "id": "swarm",
                    "portfolio_id": "pf-swarm",
                    "ticker": "BTC/USD",
                    "signal": "SHORT",
                    "reasoning_source": "swarm",
                    "executed_at": "2026-12-28T15:00:00+00:00",
                },
                {
                    "id": "btc-short",
                    "portfolio_id": "pf-btc",
                    "ticker": "BTC/USD",
                    "signal": "SHORT",
                    "reasoning_source": "live_intraday",
                    "executed_at": "2026-12-28T15:00:00+00:00",
                },
                {
                    "id": "real-gap",
                    "portfolio_id": "pf-picks",
                    "ticker": "SPY",
                    "signal": "SELL",
                    "reasoning_source": "llm",
                    "executed_at": "2026-12-28T15:00:00+00:00",
                },
                {
                    "id": "still-in-grace",
                    "portfolio_id": "pf-picks",
                    "ticker": "SPY",
                    "signal": "SELL",
                    "executed_at": "2026-12-28T21:10:00+00:00",
                },
            ]
        if path == "portfolios":
            return [
                {"id": "pf-swarm", "owner_id": "swarm-live-btc-momentum", "cohort": "swarm"},
                {"id": "pf-btc", "owner_id": "live-btc-trader", "cohort": "benchmark"},
                {"id": "pf-picks", "owner_id": "sys-picks-consensus", "cohort": "benchmark"},
            ]
        return []

    monkeypatch.setattr(tw, "q", fake_q)

    assert tw.unexpected_no_mirror_count(now) == 1


def test_an_unreadable_no_mirror_gap_count_stays_unknown(monkeypatch):
    monkeypatch.setattr(tw, "q", lambda *a, **k: None)

    assert tw.unexpected_no_mirror_count(_now()) is None


def test_crypto_venue_positions_are_not_equity_flatten_residuals():
    """The close flatten excludes spot crypto on purpose, so its receipt share is not a miss."""
    primary = [
        {"symbol": "BTCUSD", "qty": "0.000492792", "asset_class": "crypto"},
        {"symbol": "XBI", "qty": "2"},
    ]

    assert tw.residual_positions(primary, [], {"XBI": 2}) == {}
    assert tw.residual_positions([], [{"symbol": "BTC/USD", "qty": "0.0004"}], {}) == {}
