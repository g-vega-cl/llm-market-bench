#!/usr/bin/env python3
"""Silent market-open health check for benchify.dev and the public trade feed.

Runs as a Hermes cron `no_agent` script at 09:40 ET on weekdays. Prints NOTHING
while the stack is healthy (empty stdout sends no message); prints a compact
failure block otherwise. Always exits 0 — a non-zero exit would send the
scheduler's own error alert instead of this formatted one.

What it checks, all read-only:
  1. `trade_watch.py`  — containers (local + miniPC), worker exceptions, trade
     attestation coverage, receipts, queue, flatten, Alpaca, web 200.
  2. trades executed in the open window (default 09:25 ET -> now).
  3. trade_broadcasts rows created in that window: sent / failed per channel,
     worst executed_at -> sent_at latency.
  4. stuck rows: pending/sending older than 5 minutes.
  5. the relay container on the miniPC (market-bench-trade-broadcast).

No trades executed in the window means there was nothing to deliver, so it
stays silent — a quiet day is not a failure.

Manual use:  python3 market_open_check.py --verbose
             python3 market_open_check.py --start 09:25 --end 10:00 --verbose
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
REPO = Path(__file__).resolve().parents[3]
ENGINE = REPO / "apps" / "engine"
MINIPC = "192.168.88.7"
RELAY = "market-bench-trade-broadcast"
PG = [
    "docker",
    "exec",
    "market-bench-archive-db",
    "psql",
    "-U",
    "postgres",
    "-d",
    "market_bench_archive",
    "-tAF",
    "|",
    "-c",
]
STUCK_MINUTES = 5


def sh(cmd: str | list[str], timeout: int = 60) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, shell=isinstance(cmd, str), capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout + p.stderr).strip()
    except subprocess.TimeoutExpired:
        return 124, f"timeout after {timeout}s"
    except Exception as exc:  # noqa: BLE001 - a watchdog must report, never crash
        return 1, f"{type(exc).__name__}: {exc}"


def sql(query: str) -> list[list[str]]:
    rc, out = sh(PG + [query], timeout=60)
    if rc != 0:
        raise RuntimeError(out or f"psql exit {rc}")
    return [line.split("|") for line in out.splitlines() if line.strip()]


def at_time(now_et: datetime, hhmm: str) -> datetime:
    hour, minute = (int(x) for x in hhmm.split(":"))
    return now_et.replace(hour=hour, minute=minute, second=0, microsecond=0)


def trade_watch_alerts() -> list[str]:
    rc, out = sh(f"cd {ENGINE} && {sys.executable} scripts/trade_watch.py", timeout=180)
    if rc != 0:
        last = out.splitlines()[-1] if out else "no output"
        return [f"trade_watch.py failed (exit {rc}): {last}"]
    line = next((ln for ln in reversed(out.splitlines()) if ln.startswith("ALERTS:")), "")
    if not line:
        return ["trade_watch.py produced no ALERTS line — its report shape changed"]
    detail = line.split(":", 1)[1].strip()
    if not detail or detail == "none":
        return []
    return [f"trade_watch: {item.strip()}" for item in detail.split(";") if item.strip()]


def report(now_et: datetime, start: datetime, end: datetime, alerts: list[str], facts: list[str]) -> None:
    print(f"MARKET OPEN CHECK FAILED ({now_et:%H:%M} ET, window {start:%H:%M}-{end:%H:%M})")
    for a in alerts:
        print(f"- {a}")
    for f in facts:
        print(f"· {f}")


def _ensure_engine_python() -> None:
    """Re-exec under `apps/engine/.venv` when a non-engine interpreter starts this file.

    In production the cron launcher (`~/.hermes/scripts/market_open_check.py`, which the
    scheduler's bare-filename rule forces to live there) already execs the venv. This is the
    guard for a hand-run `python3 scripts/market_open_check.py`: `trade_watch.py` imports
    `execution.attestation`, and every child inherits `sys.executable`.
    """
    engine_python = Path(__file__).resolve().parents[1] / ".venv" / "bin" / "python3"
    if not engine_python.exists():
        return
    if Path(sys.executable).resolve() == engine_python.resolve():
        return
    os.execv(str(engine_python), [str(engine_python), str(Path(__file__).resolve()), *sys.argv[1:]])


def main() -> int:  # noqa: C901 - a linear report of independent checks, not nested logic
    _ensure_engine_python()
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="09:25", help="window start HH:MM ET (default 09:25)")
    ap.add_argument("--end", default="", help="window end HH:MM ET (default now)")
    ap.add_argument("--verbose", action="store_true", help="print facts even when healthy (manual use)")
    args = ap.parse_args()

    now_et = datetime.now(ET)
    start = at_time(now_et, args.start)
    end = at_time(now_et, args.end) if args.end else now_et
    if start > end:  # manual run before the open
        start -= timedelta(days=1)
    s_iso, e_iso = start.isoformat(), end.isoformat()

    alerts: list[str] = []
    facts: list[str] = []

    # 1. full-stack watcher -----------------------------------------------------
    alerts += trade_watch_alerts()

    # 2. trades executed in the window -----------------------------------------
    try:
        rows = sql(f"select count(*) from public.trades where executed_at >= '{s_iso}' and executed_at < '{e_iso}'")
        trades = int(rows[0][0]) if rows else 0
    except Exception as exc:  # noqa: BLE001
        print(f"OPEN CHECK ERROR ({now_et:%H:%M} ET) — trades table unreadable: {exc}")
        return 0

    if trades == 0:
        if args.verbose:
            print(
                f"open-check {start:%H:%M}-{end:%H:%M} ET: no trades executed; feed not exercised; "
                f"stack alerts={len(alerts)}"
            )
            for a in alerts:
                print(f"- {a}")
        elif alerts:
            report(now_et, start, end, alerts, facts)
        return 0

    # 3. feed delivery for the window -----------------------------------------
    try:
        by_channel = sql(
            "select channel, status, count(*), "
            "count(*) filter (where provider_message_id is not null), "
            "coalesce(max(round(extract(epoch from (sent_at - executed_at)))),0) "
            "from public.trade_broadcasts "
            f"where created_at >= '{s_iso}' and created_at < '{e_iso}' group by 1,2 order by 1,2"
        )
    except Exception as exc:  # noqa: BLE001
        print(f"OPEN CHECK ERROR ({now_et:%H:%M} ET) — trade_broadcasts unreadable: {exc}")
        return 0

    queued = sent = worst = 0
    for row in by_channel:
        channel, status, count, delivered, slowest = (row + ["0"] * 5)[:5]
        count_i, delivered_i = int(count), int(delivered)
        queued += count_i
        sent += count_i if status == "sent" else 0
        worst = max(worst, int(float(slowest or 0)))
        facts.append(
            f"{channel} {status}={count_i}" + (f" (provider id on {delivered_i})" if delivered_i != count_i else "")
        )
        if status in ("failed", "canceled", "stuck"):
            alerts.append(f"{channel}: {count_i} {status}")

    if queued == 0:
        alerts.append(f"{trades} trades executed in the window but 0 broadcast rows were queued")
    elif sent == 0:
        alerts.append(f"{trades} trades executed, {queued} queued, 0 sent")

    try:
        for channel, error, count in sql(
            "select channel, coalesce(left(error,90),'no error text'), count(*) "
            "from public.trade_broadcasts where status in ('failed','canceled') "
            f"and created_at >= '{s_iso}' and created_at < '{e_iso}' group by 1,2 order by 3 desc limit 3"
        ):
            facts.append(f"failure: {channel} {count}x {error}")
    except Exception:  # noqa: BLE001, S110 - a missing failure sample is not itself a failure
        pass

    # 4. stuck backlog ---------------------------------------------------------
    try:
        stuck = sql(
            "select channel, status, count(*), "
            "min(round(extract(epoch from (now() - created_at)))) "
            "from public.trade_broadcasts where status in ('pending','sending') group by 1,2"
        )
    except Exception:  # noqa: BLE001
        stuck = []
    for channel, status, count, age in [(r + ["0"] * 4)[:4] for r in stuck]:
        age_s = int(float(age or 0))
        if age_s > STUCK_MINUTES * 60:
            alerts.append(f"backlog {channel}: {count} {status} for {age_s // 60}m")

    # 5. relay container -------------------------------------------------------
    rc, out = sh(
        f"ssh -o BatchMode=yes -o ConnectTimeout=8 cv-minipc@{MINIPC} "
        f"'docker inspect -f \"{{{{.State.Status}}}} {{{{if .State.Health}}}}{{{{.State.Health.Status}}}}{{{{end}}}}\" {RELAY}'",
        timeout=30,
    )
    if rc != 0:
        alerts.append(f"relay unreachable over ssh: {out.splitlines()[-1] if out else rc}")
    elif "running" not in out or "healthy" not in out:
        alerts.append(f"relay container state: {out.strip()}")
    else:
        facts.append("relay running healthy")

    facts.insert(0, f"{trades} trades executed, {queued} queued, {sent} sent, worst latency {worst}s")

    if alerts:
        report(now_et, start, end, alerts, facts)
    elif args.verbose:
        print(f"open-check {start:%H:%M}-{end:%H:%M} ET: clean")
        for f in facts:
            print(f"  {f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
