#!/usr/bin/env python3
"""Read-only check that live trades are being completed properly (merged watcher).

Run from apps/engine with the engine venv::

    cd apps/engine && ./.venv/bin/python3 scripts/trade_watch.py

Prints one compact block and, when something drifts, an ALERTS line. Never writes to the
database, never restarts anything. State (counters from the previous run) is kept in a small
JSON file so a *new* duplicate or a *new* stuck job is visible, not just the total.

Two rules were rewritten after the 2026-12-10 09:40 open check cried wolf on a healthy stack:

* A status count is bounded to the current trading day *and* to legs older than
  ``ALERT_AGE_FLOOR_SECONDS``. An unbounded count reports months of history as today's
  failure (190 rows from August, 33 legs from three December closes), and a zero-age count
  reports the legs the receipt sweep is about to convert seconds later.
* A worker-log exception is a fault only when it is not egress weather, and a chained
  traceback counts once per root cause per timestamp-second: one DNS blip printed three root
  lines and was reported as three exceptions beside the one caught startup ``TypeError``.
* A ``NO_MIRROR`` status is a gap only for lanes that are meant to mirror. Swarm books
  (cohort/owner/source ``swarm``) run with ``skip_alpaca_mirror=True`` and Alpaca paper cannot
  short spot crypto, so spot-crypto SHORT/COVER legs are stamped ``NO_MIRROR`` by design. The
  close flatten excludes spot crypto too, so its leftover receipt share is not an open equity
  position (2026-12-28: swarm Phase 2 + 24/7 BTC shorts made the raw counts alert on 199
  by-design legs and one BTC receipt share).
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

sys.path.insert(0, ".")
from execution.attestation import trading_day_start_utc_iso  # noqa: E402

BASE = "https://benchify-archive-db.clvg.uk"
ET = ZoneInfo("America/New_York")
MINI = "cv-minipc@192.168.88.7"
STATE = Path("/home/cv/.hermes/cache/scratch/trade_watch_state.json")

LOCAL_CONTAINERS = ["market-bench-archive-db", "market-bench-archive-postgrest", "market-bench-web-app"]
REMOTE_CONTAINERS = [
    "market-bench-live-spy-trader",
    "market-bench-archive-postgrest-replica",
    "free-llm-proxy-secondary",
    "market-bench-trade-broadcast",
    "market-bench-mtm-loop",
    "market-bench-archive-proxy-replica",
    "market-bench-archive-db-replica",
]
# A leg this young may belong to a lane that is still submitting its own mirror, and the
# receipt sweep waits `UNATTESTED_GRACE_SECONDS` (60 s) before claiming it. Ten minutes also
# covers the reconciler's stamp pass (~6 min), which is what turns a filled receipt back into
# a trade-row status — so this never reports a leg that is merely mid-propagation. Ten, not
# fifteen, because the 09:40 open check must be able to see the 09:30 entries at all.
ALERT_AGE_FLOOR_SECONDS = 600

_ROOT_ERROR = re.compile(r"^(?P<cls>[A-Za-z_][\w.]*(?:[Ee]rror|Exception|Interrupt)):\s*(?P<msg>.*)$")
_STAMP = re.compile(r"^(?P<stamp>\d{4}-\d\d-\d\dT[\d:.]+Z)\s+(?P<rest>.*)$")
# Egress weather: a DNS or timeout failure the next cycle recovers from is not a degraded
# system. Deliberately narrow — `NewConnectionError` ("connection refused") and cert failures
# are real faults, and `requests.ConnectionError` only counts when its message carries a DNS
# cause, because the bare class also wraps a dead database. A sustained run of these (>3
# distinct seconds) is promoted to an alert by `weather_alert`.
_WEATHER_CLASSES = frozenset(
    {
        "ReadTimeout",
        "WriteTimeout",
        "ConnectTimeout",
        "ConnectTimeoutError",
        "Timeout",
        "TimeoutException",
        "NameResolutionError",
        "MaxRetryError",
        "ProtocolError",
        "RemoteProtocolError",
    }
)
_WEATHER_MESSAGES = (
    "Failed to resolve",
    "Name or service not known",
    "Temporary failure in name resolution",
    # httpx/httpcore wrap the resolver failure in a bare `ConnectError` (not
    # `NameResolutionError`), so the DNS cause has to be matched on the message:
    # `[Errno -5] No address associated with hostname` is a blip, not a dead service.
    "No address associated with hostname",
    "Network is unreachable",
    "Errno 101",
    # The MiniPC edge answers a transport failure to the primary in PostgREST's error shape. One is
    # a path blip (every connect error in the edge log was a connect-time failure, and the next poll
    # succeeded); a sustained run is a real outage, which `weather_alert` promotes to an alert.
    # A `connection refused` raised by a *client* library still means a dead service and stays a
    # fault: the edge never emits that text — it answers the code below, and a dead listener behind
    # it fails every poll, so the sustained check escalates within seconds.
    "PGRST_EDGE_UNREACHABLE",
)
WEATHER_ALERT_SECONDS = 3
WEATHER_CLUSTER_GAP_SECONDS = 120


@dataclass(frozen=True)
class LogScan:
    """Worker-log verdicts: distinct faults, total weather events, and max clustered burst."""

    faults: tuple[str, ...] = ()
    weather: int = 0
    max_weather_burst: int = 0


def _max_weather_burst(weather_seconds: set[str]) -> int:
    """Longest run of distinct weather timestamps separated by <= WEATHER_CLUSTER_GAP_SECONDS."""
    stamped: list[datetime] = []
    unstamped = 0
    for key in weather_seconds:
        if key.startswith("unstamped:"):
            unstamped += 1
            continue
        try:
            stamped.append(datetime.fromisoformat(key.replace("Z", "+00:00")))
        except ValueError:
            unstamped += 1
    stamped.sort()
    best = 1 if unstamped else 0
    run = 0
    prev: datetime | None = None
    for ts in stamped:
        if prev is not None and (ts - prev).total_seconds() <= WEATHER_CLUSTER_GAP_SECONDS:
            run += 1
        else:
            run = 1
        if run > best:
            best = run
        prev = ts
    return best


def parse_container_count(rc: int, output: str, expected: list[str] | None) -> int | None:
    """Parse container matches safely, distinguishing grep -c rc=1 (0 matches) from SSH/docker failure."""
    if expected is None:
        text = output.strip()
        if rc == 0:
            return int(text) if text.isdigit() else None
        if rc == 1 and text == "0":
            return 0
        return None
    if rc != 0:
        return None
    expected_set = set(expected)
    return sum(1 for line in output.splitlines() if line.strip() in expected_set)


def _is_weather(exc_class: str, message: str) -> bool:
    short = exc_class.rsplit(".", 1)[-1]
    return short in _WEATHER_CLASSES or any(marker in message for marker in _WEATHER_MESSAGES)


def scan_worker_log(log: str) -> LogScan:
    """Count root causes, not lines: one chained traceback is one entry.

    A chained exception prints every layer under one timestamp, and the wrapper's own message
    often omits the cause (`ConnectionError` around a `NameResolutionError`). So a second that
    contains any weather line is one weather event, and the rest of that second's root lines
    fold into it — otherwise a single DNS blip reports one weather note *and* two faults. A
    failure at its own timestamp is still a fault, which is what keeps a dead database from
    being waived.
    """
    entries: list[tuple[str, str, str]] = []
    for line in log.splitlines():
        stamped = _STAMP.match(line)
        stamp, rest = (stamped.group("stamp"), stamped.group("rest")) if stamped else ("", line)
        match = _ROOT_ERROR.match(rest.strip())
        if match:
            entries.append((stamp[:19], match.group("cls"), match.group("msg")))

    weather_seconds = {second for second, exc_class, message in entries if second and _is_weather(exc_class, message)}
    faults: dict[tuple[str, str], str] = {}
    for second, exc_class, message in entries:
        if second and second in weather_seconds:
            continue
        if _is_weather(exc_class, message):
            weather_seconds.add(second or f"unstamped:{message[:40]}")
            continue
        faults.setdefault((second, f"{exc_class}: {message[:70]}"), f"{exc_class}: {message[:90]}")
    return LogScan(
        faults=tuple(faults.values()),
        weather=len(weather_seconds),
        max_weather_burst=_max_weather_burst(weather_seconds),
    )


def weather_alert(scan: LogScan) -> str | None:
    """A one-second egress blip is a note; a sustained burst of them is an incident."""
    if scan.max_weather_burst > WEATHER_ALERT_SECONDS:
        return f"{scan.weather} network failure(s) in the worker log (sustained egress trouble)"
    return None


def flatten_alert(rows_today: int | None, positions: int | str, detail: str = "") -> str | None:
    """The close-time verdict on the flatten: rows landed *and* the book is actually flat.

    Rows alone are not the pass condition. A day can write 53 flatten rows whose sells are all
    rejected and still hold 53 positions, and a flat book needs no flatten rows at all — both
    cases were misreported by counting rows only. Zero positions is decisive; an unreadable
    count on either side is reported, never assumed. ``positions`` is the *residual* count
    after subtracting the receipt shares the flatten deliberately keeps on the primary, and
    ``detail`` names those residual tickers for the reader.
    """
    if isinstance(positions, int) and positions == 0:
        return None
    if rows_today is None:
        return "flatten row count unreadable for today's session"
    if not isinstance(positions, int):
        if not rows_today:
            return "no flatten rows for today's session (position count unknown)"
        return "flatten rows landed for today's session but the venue position count is unreadable"
    suffix = f" ({detail})" if detail else ""
    if not rows_today:
        return f"no flatten rows for today's session ({positions} position(s) still open at the venue{suffix})"
    return (
        f"{rows_today} flatten row(s) for today's session but {positions} position(s) still open at the venue{suffix}"
    )


def flatten_day_params(day_iso: str) -> list[tuple[str, str]]:
    """Session-date filter for the flatten count, keyed on the client_order_id's own date.

    ``submitted_at`` cannot name the session: the venue re-stamps an overnight-queued
    flatten order at 04:01 ET the next day, which moved 31 of 2026-12-14's flatten rows
    into the next day's ``attestation_feed.day`` bucket. The cid embeds the session date
    (``flatten__<TICKER>__<YYYYMMDD>__<A|B>__<seq>``), so it is the only stable key.
    """
    day_key = day_iso.replace("-", "")
    return [("kind", "eq.flatten"), ("client_order_id", f"like.flatten__%__{day_key}__%")]


def stuck_claim_params(now_utc: datetime, age_minutes: int = 10) -> list[tuple[str, str]]:
    """Trade receipts claimed before their order — a claim that never became one has no stamp.

    The claim row is written with ``submitted_at`` NULL and only gains a stamp once the venue
    answers, so the age bound reads ``refreshed_at``. Bounded to today's ``kind='trade'`` rows:
    an unbounded count would re-alert every run on one dead claim from weeks ago.
    """
    oldest = (now_utc - timedelta(minutes=age_minutes)).isoformat()
    since = trading_day_start_utc_iso(now_utc)
    return [
        ("status", "eq.SUBMITTING"),
        ("kind", "eq.trade"),
        ("refreshed_at", f"gte.{since}"),
        ("refreshed_at", f"lt.{oldest}"),
    ]


def _secondary_positions() -> object:
    """The second account's positions body, or None when no second account is configured.

    A non-list body (an auth/5xx error page) is returned as-is, so the caller reports it as
    unreadable instead of counting it as an empty book. A failed read is reported as ``"?"``.
    """
    try:
        from core.config import ALPACA_API_KEY_ACC0002, ALPACA_PAPER_ENDPOINT, ALPACA_SECRET_KEY_ACC0002
    except Exception:
        return None
    if not (ALPACA_API_KEY_ACC0002 and ALPACA_SECRET_KEY_ACC0002):
        return None
    try:
        return requests.get(
            f"{ALPACA_PAPER_ENDPOINT}/v2/positions",
            headers={"APCA-API-KEY-ID": ALPACA_API_KEY_ACC0002, "APCA-API-SECRET-KEY": ALPACA_SECRET_KEY_ACC0002},
            timeout=15,
        ).json()
    except Exception:
        return "?"


def _total_positions(primary: object, secondary: object = None) -> int | str:
    """Position rows across both accounts, or ``"?"`` when either read is unreadable.

    A deployment with no secondary configured reports the primary's count, which is the whole
    book it can see. ``secondary=None`` means unconfigured, not empty.
    """
    if not isinstance(primary, list):
        return "?"
    if secondary is None:
        return len(primary)
    if not isinstance(secondary, list):
        return "?"
    return len(primary) + len(secondary)


def _is_crypto_ticker(ticker: str) -> bool:
    """Spot crypto symbols the equity close flatten must never touch (mirrors execution/flatten.py)."""
    return "/" in ticker or ticker in {"BTCUSD", "BTC-USD"}


def _is_crypto_position_row(row: dict) -> bool:
    if "crypto" in str(row.get("asset_class") or "").lower():
        return True
    return _is_crypto_ticker(str(row.get("symbol") or "").strip().upper())


def residual_positions(primary: object, secondary: object, keep: dict[str, int] | None) -> dict[str, float] | str:
    """Venue shares the close flatten was not meant to keep, or ``"?"`` when unreadable.

    ``primary``/``secondary`` are Alpaca ``/v2/positions`` bodies (a non-list body is an
    auth/5xx error page, not an empty book; ``secondary=None`` means no second account).
    ``keep`` is the receipt-share map the flatten leaves on the primary — one share per open
    long leg in a ticker the venue will not short — so a kept share is not an open position.
    An unreadable keep set is ``"?"``: treating it as empty would report every kept share as
    a miss (2026-12-21: XBI x2), and the shares are what a later long exit needs (2026-12-18).
    """
    if keep is None or not isinstance(primary, list):
        return "?"
    if secondary is not None and not isinstance(secondary, list):
        return "?"
    residual: dict[str, int] = {}
    for rows, kept in ((primary, keep), (secondary or [], {})):
        for row in rows:
            if not isinstance(row, dict) or not str(row.get("symbol") or "").strip():
                return "?"
            ticker = str(row["symbol"]).upper()
            # The equity DAY flatten excludes spot crypto on purpose (2026-12-25), so a crypto
            # receipt share left on either account is not an unflattened equity position.
            if _is_crypto_position_row(row):
                continue
            try:
                qty = float(row.get("qty"))
            except (TypeError, ValueError):
                return "?"
            # A short is never covered by the long receipt-share keep set.
            free = abs(qty) if qty < 0 else max(0.0, qty - kept.get(ticker, 0))
            if free > 0:
                residual[ticker] = residual.get(ticker, 0.0) + free
    return residual


def receipt_keep_shares() -> dict[str, int] | None:
    """The primary's designed receipt shares at the close, or None when unreadable.

    Calls the flatten's own ``keep_targets`` so the close check cannot drift from the pass
    it judges. A missing key pair, a bad ledger read or a failed asset read returns None:
    the check is fail-closed and never treats an unknown keep set as empty.
    """
    try:
        from alpaca.trading.client import TradingClient

        from core.config import ALPACA_API_KEY, ALPACA_PAPER_ENDPOINT, ALPACA_SECRET_KEY
        from core.db import get_db_client
        from execution.flatten import keep_targets

        if not (ALPACA_API_KEY and ALPACA_SECRET_KEY):
            return None
        client = TradingClient(ALPACA_API_KEY, ALPACA_SECRET_KEY, paper=True, url_override=ALPACA_PAPER_ENDPOINT)
        return keep_targets(get_db_client(), client)
    except Exception:
        return None


def status_window(now_utc: datetime) -> tuple[str, str]:
    """(oldest, newest) for a status-gap count: today's trading day, past the grace."""
    oldest = trading_day_start_utc_iso(now_utc)
    newest = (now_utc - timedelta(seconds=ALERT_AGE_FLOOR_SECONDS)).isoformat()
    return oldest, newest


def status_gap_params(status: str, now_utc: datetime) -> list[tuple[str, str]]:
    """PostgREST filters for `status` within today, older than the grace."""
    oldest, newest = status_window(now_utc)
    return [("alpaca_status", status), ("executed_at", f"gte.{oldest}"), ("executed_at", f"lte.{newest}")]


def _parse_iso_ts(value: object) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return parsed.astimezone(UTC) if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def is_intentional_no_mirror(trade: dict, owners: dict[str, tuple[str, str]]) -> bool:
    """True when a NO_MIRROR stamp is the lane's design, not a missed mirror.

    Swarm books (cohort='swarm', swarm-* owner, reasoning_source='swarm') execute with
    skip_alpaca_mirror=True; Alpaca paper cannot short spot crypto, so spot-crypto
    SHORT/COVER legs are stamped NO_MIRROR at the writer. Everything else is a gap.
    """
    if str(trade.get("reasoning_source") or "").strip().lower() == "swarm":
        return True
    owner, cohort = owners.get(str(trade.get("portfolio_id") or ""), ("", ""))
    if cohort.strip().lower() == "swarm" or owner.strip().lower().startswith("swarm-"):
        return True
    ticker = str(trade.get("ticker") or "").strip().upper()
    signal = str(trade.get("signal") or "").strip().upper()
    return _is_crypto_ticker(ticker) and signal in {"SHORT", "COVER"}


def unexpected_no_mirror_count(now_utc: datetime) -> int | None:
    """Today's NO_MIRROR legs past the grace that should have carried a venue receipt.

    Bounded to today's rows so history stays out of the alert; an unreadable query stays
    None so the caller alerts instead of reporting zero gaps.
    """
    oldest, _ = status_window(now_utc)
    rows = q(
        "trades",
        select="id,portfolio_id,ticker,signal,reasoning_source,executed_at",
        alpaca_status="eq.NO_MIRROR",
        executed_at=f"gte.{oldest}",
        order="executed_at.asc",
        limit=1000,
    )
    if rows is None:
        return None
    cutoff = _parse_iso_ts(status_window(now_utc)[1])
    aged = []
    for row in rows:
        stamp = _parse_iso_ts(row.get("executed_at"))
        if cutoff is not None and stamp is not None and stamp > cutoff:
            continue
        aged.append(row)
    if not aged:
        return 0
    portfolios = q("portfolios", select="id,owner_id,cohort", limit=1000)
    if portfolios is None:
        return None
    owners = {
        str(p.get("id")): (str(p.get("owner_id") or ""), str(p.get("cohort") or "")) for p in portfolios if p.get("id")
    }
    return sum(1 for row in aged if not is_intentional_no_mirror(row, owners))


def sh(cmd: str, timeout: int = 30) -> tuple[int, str]:
    try:
        # shell=True is the point: the command is a docker/ssh pipeline, built from constants.
        p = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout)  # noqa: S602
        return p.returncode, (p.stdout or p.stderr).strip()
    except Exception as exc:  # noqa: BLE001 - a monitor reports, never raises
        return 255, f"{type(exc).__name__}: {exc}"


def q(path: str, **params: str | int) -> list[dict] | None:
    try:
        r = requests.get(f"{BASE}/rest/v1/{path}", params=params, timeout=20)
        r.raise_for_status()
        return r.json()
    except Exception:
        return None


def count(path: str, params: list[tuple[str, str]] | None = None, column: str = "id") -> int | None:
    """Exact count for a filter list; repeated keys are ANDed by PostgREST."""
    try:
        r = requests.head(
            f"{BASE}/rest/v1/{path}",
            params=[("select", column), ("limit", "1"), *(params or [])],
            headers={"Prefer": "count=exact"},
            timeout=20,
        )
        tail = r.headers.get("content-range", "").split("/")[-1]
        return int(tail) if tail.isdigit() else None
    except Exception:
        return None


def load_state() -> dict:
    try:
        return json.loads(STATE.read_text())
    except Exception:
        return {}


def main() -> None:  # noqa: C901 - a linear report of independent checks, not nested logic
    now = datetime.now(UTC)
    now_et = now.astimezone(ET)
    today = now_et.date().isoformat()
    session_open = now_et.weekday() < 5 and 9 <= now_et.hour < 16
    alerts: list[str] = []
    notes: list[str] = []
    state = load_state()

    # 1. containers -------------------------------------------------------------
    local_rc, local = sh("docker ps --format '{{.Names}}'")
    local_parsed = parse_container_count(local_rc, local, LOCAL_CONTAINERS)
    local_n = local_parsed if local_parsed is not None else 0
    if local_parsed is None:
        alerts.append(f"local docker unreachable (rc={local_rc})")
    elif local_n < len(LOCAL_CONTAINERS):
        alerts.append(f"local containers {local_n}/{len(LOCAL_CONTAINERS)}")

    remote_cmd = "docker ps --format '{{.Names}}'"
    rc, remote = sh(f'ssh -o BatchMode=yes -o ConnectTimeout=6 {MINI} "{remote_cmd}"')
    remote_parsed = parse_container_count(rc, remote, REMOTE_CONTAINERS)
    remote_n = remote_parsed if remote_parsed is not None else 0
    if remote_parsed is None:
        alerts.append(f"minipc unreachable (rc={rc})")
    elif remote_n < len(REMOTE_CONTAINERS):
        alerts.append(f"minipc containers {remote_n}/{len(REMOTE_CONTAINERS)}")

    # 2. trader log since the previous check --------------------------------------
    since = state.get("checked_at")
    window = f"--since {since} " if since else "--since 35m "
    rc2, log = sh(
        f'ssh -o BatchMode=yes -o ConnectTimeout=6 {MINI} "docker logs -t {window}market-bench-live-spy-trader 2>&1"',
        timeout=45,
    )
    scan = LogScan()
    rejections = persists = denied = fk = 0
    if rc2 == 0:
        scan = scan_worker_log(log)
        rejections = log.count("Invalid alpaca_status transition") + log.count("Could not stamp trade")
        persists = log.count("Failed to persist attestation")
        receipt_faults = log.count("Receipt loop failed")
        if scan.faults:
            alerts.append(f"worker exceptions={len(scan.faults)}: {scan.faults[0]}")
        sustained = weather_alert(scan)
        if sustained:
            alerts.append(sustained)
        elif scan.weather:
            notes.append(f"{scan.weather} transient network failure(s) in the worker log (egress blip)")
        if rejections:
            alerts.append(f"stamp/transition failures={rejections}")
        if persists:
            alerts.append(f"trade-evidence write failures={persists}")
        if receipt_faults:
            alerts.append(f"receipt loop failures={receipt_faults}")
        denied = log.count("permission denied")
        fk = log.count("foreign key constraint")
        if denied:
            alerts.append(f"worker permission-denied lines={denied}")
        if fk:
            alerts.append(f"worker FK violations={fk}")
    else:
        alerts.append("worker log unreadable")

    # 3. coverage, and today's status gaps ---------------------------------------
    cov = "n/a"
    rows = q(
        "attestation_coverage_daily",
        select="trades,verified,not_sent,unattested,pending_venue,verified_pct",
        day=f"eq.{today}",
    )
    if rows:
        r = rows[0]
        cov = (
            f"trades={r['trades']} verified={r['verified']} pending={r['pending_venue']} "
            f"not_sent={r['not_sent']} unattested={r['unattested']} pct={r['verified_pct']}"
        )
    else:
        alerts.append("coverage view returned no row for today")

    # Both counts are bounded to today and to legs past the sweep's grace. The unbounded
    # versions reported 190 rows from August and 33 legs from three earlier closes as if they
    # were this morning's failures. A count that cannot be read alerts: a 400 on the filter
    # must not read as "zero bad rows".
    gaps = [
        (unexpected_no_mirror_count(now), "leg(s) written NO_MIRROR today and still unattested"),
        (count("trades", status_gap_params("is.null", now)), "trade(s) with no broker status today"),
    ]
    for gap, label in gaps:
        if gap:
            alerts.append(f"{gap} {label} after 10m")
    if any(gap is None for gap, _ in gaps):
        alerts.append("status-gap counts unreadable")

    # 4. a parked receipt must never sit at the bell ------------------------------
    pending = q(
        "order_attestations",
        select="client_order_id,submitted_at",
        status="eq.PENDING_OPEN",
        order="submitted_at.asc",
        limit=20,
    )
    if pending is None:
        alerts.append("receipt book unreadable")
    elif pending:
        if session_open:
            alerts.append(f"{len(pending)} receipt(s) parked while the session is open")
        else:
            notes.append(f"{len(pending)} parked for the next open")

    # 4b. receipts must keep up with trading — not with the clock ------------------
    # A quiet afternoon is not a fault: on 2026-12-02 the lanes placed nothing between
    # 11:57 and 15:30 ET, so an absolute "no receipt in 90m" rule alerts on a healthy
    # system. What matters is whether evidence lags the trades that do exist.
    newest_age = None
    newest = q("order_attestations", select="submitted_at", order="submitted_at.desc.nullslast", limit=1)
    newest_receipt = None
    if newest and newest[0].get("submitted_at"):
        try:
            newest_receipt = datetime.fromisoformat(newest[0]["submitted_at"])
            newest_age = int((now - newest_receipt).total_seconds() // 60)
        except Exception:
            newest_receipt = None
    last_trade = q("trades", select="executed_at,ticker,signal", order="executed_at.desc", limit=1)
    last_trade_at = None
    last = last_trade[0] if last_trade else None
    if last:
        try:
            last_trade_at = datetime.fromisoformat(last["executed_at"])
        except Exception:
            last_trade_at = None
    if session_open and last_trade_at and newest_receipt:
        lag = int((last_trade_at - newest_receipt).total_seconds() // 60)
        if lag > 10:
            alerts.append(f"latest trade is {lag}m newer than the latest receipt")
    if last_trade_at and last:
        idle_minutes = int((now - last_trade_at).total_seconds() // 60)
        if session_open and idle_minutes > 120:
            notes.append(
                f"lanes idle {idle_minutes}m (last trade {last['signal']} "
                f"{last['ticker']} at {last_trade_at.astimezone(ET).strftime('%H:%M')} ET)"
            )

    # 5. duplicate fills must not grow --------------------------------------------
    dups = count("order_attestations", [("duplicate_of", "not.is.null")])
    prev_dups = state.get("duplicates")
    if dups is None:
        alerts.append("duplicate fill count unreadable")
        persisted_dups = prev_dups
    else:
        if prev_dups is not None and dups > prev_dups:
            alerts.append(f"new duplicate fills: {prev_dups} -> {dups}")
        persisted_dups = dups

    # 6. stuck queue jobs ----------------------------------------------------------
    stuck = q(
        "recipe_execution_queue",
        select="id,recipe_id,status,started_at",
        status="eq.processing",
        started_at=f"lt.{(now - timedelta(minutes=25)).isoformat()}",
        limit=10,
    )
    if stuck:
        alerts.append(f"{len(stuck)} queue job(s) processing >25m")

    # 7. agents are actually trading ------------------------------------------------
    recent = q(
        "trades",
        select="id,portfolio_id,ticker,signal,executed_at,alpaca_status",
        executed_at=f"gte.{(now - timedelta(minutes=35)).isoformat()}",
        order="executed_at.desc",
        limit=25,
    )
    recent_n = len(recent) if recent is not None else 0
    if recent is None:
        alerts.append("trades unreadable")
    lanes = {t.get("portfolio_id") for t in (recent or [])}

    # 8. venue ----------------------------------------------------------------------
    venue = "not checked"
    venue_positions: int | str = "?"
    primary_positions: object = None
    secondary_positions: object = None
    try:
        from core.config import ALPACA_API_KEY, ALPACA_PAPER_ENDPOINT, ALPACA_SECRET_KEY

        headers = {
            "APCA-API-KEY-ID": ALPACA_API_KEY or "",
            "APCA-API-SECRET-KEY": ALPACA_SECRET_KEY or "",
        }
        account = requests.get(f"{ALPACA_PAPER_ENDPOINT}/v2/account", headers=headers, timeout=15).json()
        if "status" not in account:
            # A 401 body is a dict, so `len()` on the positions reply would read as one
            # position beside status=None. Name the failure instead.
            venue = f"auth failed: {str(account.get('message') or 'no account fields')[:40]}"
            alerts.append(f"alpaca account {venue}")
        else:
            primary_positions = requests.get(
                f"{ALPACA_PAPER_ENDPOINT}/v2/positions", headers=headers, timeout=15
            ).json()
            secondary_positions = _secondary_positions()
            venue_positions = _total_positions(primary_positions, secondary_positions)
            venue = f"positions={venue_positions} status={account.get('status')} cash={account.get('cash')}"
            if account.get("status") != "ACTIVE":
                alerts.append(f"alpaca account status={account.get('status')}")
    except Exception as exc:  # noqa: BLE001 - a monitor reports, never raises
        alerts.append(f"alpaca account probe failed: {type(exc).__name__}")

    # 8b. the flatten sweep must have run once the session is over --------------------
    flatten = "pre-window"
    if now_et.weekday() < 5 and now_et.hour >= 16:
        n_flat = count("order_attestations", flatten_day_params(today), column="client_order_id")
        flatten = f"rows_today={n_flat if n_flat is not None else '?'}"
        keep = receipt_keep_shares()
        residual = residual_positions(primary_positions, secondary_positions, keep)
        detail = ""
        if isinstance(residual, dict):
            # The flatten keeps a receipt share per open non-shortable long; only what is
            # left past that keep set is an open position.
            venue_positions = len(residual)
            detail = ", ".join(f"{ticker} x{qty:g}" for ticker, qty in sorted(residual.items()))
            venue = f"{venue} kept={sum(keep.values()) if keep is not None else '?'} residual={venue_positions}"
        else:
            venue_positions = "?"
        verdict = flatten_alert(n_flat, venue_positions, detail)
        if verdict:
            alerts.append(verdict)
    elif session_open:
        flatten = "pending (runs 15:50-16:00 ET)"

    # 8c. a claim with no order is invisible everywhere else ---------------------------
    claims = count("order_attestations", stuck_claim_params(now), column="client_order_id")
    if claims is None:
        alerts.append("claim age count unreadable")
    elif claims:
        alerts.append(f"{claims} receipt(s) claimed but not submitted after 10m")

    # 9. web --------------------------------------------------------------------------
    try:
        web = requests.get("https://benchify.dev/", timeout=20).status_code
    except Exception:
        web = 0
    if web != 200:
        alerts.append(f"web {web}")

    next_checked_at = now.isoformat() if rc2 == 0 else since
    STATE.write_text(
        json.dumps(
            {
                "checked_at": next_checked_at,
                "duplicates": persisted_dups,
                "coverage": cov,
                "recent_trades": recent_n,
            },
            indent=1,
        )
    )

    print(f"trade-watch {now.strftime('%Y-%m-%dT%H:%MZ')} (ET {now_et.strftime('%H:%M %a')})")
    print(f"containers: local={local_n}/{len(LOCAL_CONTAINERS)} mini={remote_n}/{len(REMOTE_CONTAINERS)}")
    print(
        f"worker[{(since or '35m')[:16]}]: exceptions={len(scan.faults)} weather={scan.weather} "
        f"stamp_failures={rejections} "
        f"persist_failures={persists} permission_denied={denied} fk={fk}"
    )
    print(f"coverage[today]: {cov}")
    print(
        f"receipts: newest={newest_age if newest_age is not None else '?'}m "
        f"parked={len(pending) if pending is not None else '?'} "
        f"duplicates_total={dups if dups is not None else '?'}"
    )
    print(f"queue: stuck>25m={len(stuck) if stuck else 0}")
    print(f"trades[35m]: {recent_n} across {len(lanes)} lane(s)")
    print(f"flatten[today]: {flatten}")
    print(f"venue: {venue}")
    print(f"web: {web}")
    if notes:
        print("NOTES: " + "; ".join(notes))
    print("ALERTS: " + ("; ".join(alerts) if alerts else "none"))


if __name__ == "__main__":
    main()
