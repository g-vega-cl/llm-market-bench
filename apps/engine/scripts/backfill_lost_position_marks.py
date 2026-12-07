"""Re-mark ``portfolio_performance`` rows that silently dropped a position lot.

Live defect this repairs (``sys-sector-ls-consensus``, 2026-11-30..2026-12-03): the
2026-11-27 Friday exit never ran (a 13:00 half day made the 15:25 hook gate
unreachable), so the 11-23 cycle was still open on Monday. The 11-30 entry bought
XLV again, and ``_enter_sector_legs`` upserts ``portfolio_positions`` on
``(portfolio_id, ticker)``, so the older lot (13 shares @ 179.140, $2,328.82)
disappeared from the position table while its cash stayed spent. Every mark in the
window then valued one lot against two lots' cash:

    stored    9519.91 -> 7103.73 -> 6985.46 -> 7026.17 -> 6926.47   (11-27 .. 12-03)
    rebuilt   9514.23 -> 9518.10 -> 9481.64 -> 9430.05 -> 9392.94

which is what made the /portfolios 7D chip read +34.8% (it starts on the corrupted
11-30 row) instead of the ~+0.7% the strategy actually returned.

Method, per session D in the range:

* ``cash_balance`` comes from the stored row — it was never corrupted, it is the
  cash the entry actually debited;
* open positions are replayed from ``trades`` as of D (entries open, their exits
  close), because the position table is a snapshot with no history;
* each open leg is marked at D's IEX opening print, the tape ``MarketDataManager``
  reads; the marks loop writes at 09:33-09:44 ET, so the open is the closest
  non-invented number. ``realized`` is ``cash + long cost basis``, per ``RegTMetrics``.

Two gates, because a wrong price basis must stop this rather than book a fiction:

* the **control** session (the last uncorrupted row before the damage) must
  reproduce within 1% — it matched to $5.68 (0.06%) when this was written;
* every rebuilt session must sit within 10% of the uncorrupted rows bracketing the
  window, so a bad bar for one ticker on one date aborts instead of writing a
  fabricated equity (the control gate alone cannot see it).

Read-only by default; ``--apply`` writes ``total_equity`` and ``realized``.

    python scripts/backfill_lost_position_marks.py --owner sys-sector-ls-consensus \\
        --from 2026-11-30 --to 2026-12-03 --control 2026-11-27 [--apply]
"""

from __future__ import annotations

import argparse
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import requests

from core.config import ALPACA_API_KEY, ALPACA_SECRET_KEY, logger
from core.db import get_supabase_client
from execution.sector_ledger import session_day_of

BARS_URL = "https://data.alpaca.markets/v2/stocks/{ticker}/bars"
TOLERANCE = 0.01
BAND_TOLERANCE = 0.10
DAILY_MOVE_TOLERANCE = 0.05


def _session_opens(tickers: set[str], start: str, end: str) -> dict[str, dict[str, float]]:
    """IEX daily opens per ticker per session date. Missing bars raise, never default."""
    if not ALPACA_API_KEY or not ALPACA_SECRET_KEY:
        raise RuntimeError("ALPACA_API_KEY / ALPACA_SECRET_KEY are required to read the session opens")
    headers = {"APCA-API-KEY-ID": ALPACA_API_KEY, "APCA-API-SECRET-KEY": ALPACA_SECRET_KEY}
    opens: dict[str, dict[str, float]] = {}
    for ticker in sorted(tickers):
        resp = requests.get(
            BARS_URL.format(ticker=ticker),
            headers=headers,
            params={
                "timeframe": "1Day",
                "start": f"{start}T00:00:00Z",
                "end": f"{end}T23:59:59Z",
                "feed": "iex",
                "adjustment": "split",
            },
            timeout=30,
        )
        resp.raise_for_status()
        opens[ticker] = {bar["t"][:10]: float(bar["o"]) for bar in resp.json().get("bars", [])}
    return opens


def _replay(rows: list[dict[str, Any]], session_day: str) -> tuple[list[dict], list[dict]]:
    """Open (longs, shorts) for a session, replayed from the ledger in stamp order."""
    longs: list[dict[str, Any]] = []
    shorts: list[dict[str, Any]] = []
    for row in sorted(rows, key=lambda r: str(r.get("executed_at"))):
        if (session_day_of(row.get("executed_at")) or "") > session_day:
            continue
        signal = str(row.get("signal") or "").upper()
        lot = {"ticker": str(row["ticker"]).upper(), "quantity": int(row["quantity"]), "basis": float(row["price"])}
        if signal == "BUY":
            longs.append(lot)
        elif signal == "SHORT":
            shorts.append(lot)
        elif signal in ("SELL", "COVER"):
            book = longs if signal == "SELL" else shorts
            for index, open_lot in enumerate(book):
                if open_lot["ticker"] == lot["ticker"]:
                    book.pop(index)
                    break
    return longs, shorts


def _rebuild(cash: float, longs: list[dict], shorts: list[dict], opens: dict[str, dict[str, float]], day: str) -> float:
    """cash + long market value + short PnL, every leg marked at the session open."""
    if not all(day in opens[lot["ticker"]] for lot in longs + shorts):
        raise KeyError(f"No IEX open for one of {[lot['ticker'] for lot in longs + shorts]} on {day}")
    equity = cash + sum(lot["quantity"] * opens[lot["ticker"]][day] for lot in longs)
    equity += sum((lot["basis"] - opens[lot["ticker"]][day]) * lot["quantity"] for lot in shorts)
    return equity


def _neighbour_band(client: Any, portfolio_id: Any, start: str, end: str, control_equity: float) -> tuple[float, float]:
    """Uncorrupted equities bracketing the repair window: the control row and the next one after it."""
    after = (
        client.table("portfolio_performance")
        .select("date, total_equity")
        .eq("portfolio_id", portfolio_id)
        .gt("date", end)
        .order("date")
        .limit(1)
        .execute()
    )
    rows = getattr(after, "data", None) or []
    far = float(rows[0]["total_equity"]) if rows else control_equity
    return min(control_equity, far), max(control_equity, far)


def check_band(
    targets: list[str], rebuilt: dict[str, tuple[float, float]], low: float, high: float
) -> dict[str, float]:
    """Sessions whose rebuilt equity falls outside the band its uncorrupted neighbours allow.

    Empty means every rebuilt row is plausible against the rows bracketing the repair
    window. A populated result aborts the run: a bad bar for one ticker on one date
    still passes the control gate, which only checks the *other* session.
    """
    band = (low * (1.0 - BAND_TOLERANCE), high * (1.0 + BAND_TOLERANCE))
    return {d: rebuilt[d][0] for d in targets if not band[0] <= rebuilt[d][0] <= band[1]}


def check_daily_moves(series: list[tuple[str, float]]) -> dict[str, float]:
    """Sessions whose rebuilt equity jumps more than the book plausibly can.

    The neighbour band measures each row against a *distant* control, so one lot
    mispriced by 50% can still land inside it. This walks the repaired series in
    order, control first, and bounds each step: a 50/50 long/short sector book does
    not move 5% in a session, so a wrong print stands out as a step, not a level.
    """
    bad: dict[str, float] = {}
    for (_, previous), (day, value) in zip(series, series[1:], strict=False):
        if previous <= 0 or abs(value / previous - 1.0) > DAILY_MOVE_TOLERANCE:
            bad[day] = value
    return bad


def _realized(cash: float, longs: list[dict]) -> float:
    """RegTMetrics.realized: cash + cost basis of the long book (shorts excluded)."""
    return cash + sum(lot["quantity"] * lot["basis"] for lot in longs)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--owner", required=True)
    parser.add_argument("--from", dest="start", required=True, help="first session to re-mark (YYYY-MM-DD)")
    parser.add_argument("--to", dest="end", required=True, help="last session to re-mark (YYYY-MM-DD)")
    parser.add_argument("--control", required=True, help="last uncorrupted session, used as the calibration gate")
    parser.add_argument("--apply", action="store_true", help="write the corrected rows")
    args = parser.parse_args()

    client = get_supabase_client()
    portfolio = client.table("portfolios").select("id, owner_id").eq("owner_id", args.owner).limit(1).execute()
    rows = portfolio.data or []
    if not rows:
        logger.error(f"No portfolio for owner {args.owner}")
        return 1
    pid = rows[0]["id"]

    perf = (
        client.table("portfolio_performance")
        .select("date, total_equity, cash_balance, realized")
        .eq("portfolio_id", pid)
        .gte("date", args.control)
        .lte("date", args.end)
        .order("date")
        .execute()
    )
    stored = {row["date"]: row for row in (perf.data or [])}
    trades = (
        client.table("trades").select("ticker, signal, quantity, price, executed_at").eq("portfolio_id", pid).execute()
    )
    trade_rows = trades.data or []

    start = date.fromisoformat(args.start)
    span = [(start + timedelta(days=i)).isoformat() for i in range((date.fromisoformat(args.end) - start).days + 1)]
    sessions = [d for d in [args.control, *span] if d in stored]
    tickers = {str(t["ticker"]).upper() for t in trade_rows}
    opens = _session_opens(tickers, args.control, args.end)

    rebuilt: dict[str, tuple[float, float]] = {}
    print(f"\n{args.owner} ({pid})")
    print(f"{'session':12} {'stored':>10} {'rebuilt':>10} {'delta':>10} {'basis':>10} {'legs':>5}")
    for day in sessions:
        cash = float(stored[day]["cash_balance"])
        longs, shorts = _replay(trade_rows, day)
        equity = _rebuild(cash, longs, shorts, opens, day)
        rebuilt[day] = (equity, _realized(cash, longs))
        delta = equity - float(stored[day]["total_equity"])
        print(
            f"{day:12} {float(stored[day]['total_equity']):10.2f} {equity:10.2f} {delta:+10.2f} "
            f"{_realized(cash, longs):10.2f} {len(longs) + len(shorts):5}"
        )

    control_error = abs(rebuilt[args.control][0] / float(stored[args.control]["total_equity"]) - 1.0)
    if control_error > TOLERANCE:
        logger.error(
            f"ABORT: the control session {args.control} rebuilds {control_error:.2%} away from its stored, "
            "uncorrupted equity — the price basis is wrong, so nothing is written."
        )
        return 2
    print(f"\ncontrol {args.control}: rebuild is {control_error:.3%} from stored (gate {TOLERANCE:.0%})")

    targets = [d for d in span if d in rebuilt]
    low, high = _neighbour_band(client, pid, args.start, args.end, float(stored[args.control]["total_equity"]))
    outside = check_band(targets, rebuilt, low, high)
    if outside:
        logger.error(
            f"ABORT: {outside} rebuild outside the bracketing band {low * (1 - BAND_TOLERANCE):.2f}.."
            f"{high * (1 + BAND_TOLERANCE):.2f} (uncorrupted neighbours {low:.2f} / {high:.2f}) — "
            "a price for one session is wrong."
        )
        return 2
    print(f"band from neighbours {low:.2f} / {high:.2f} (gate {BAND_TOLERANCE:.0%})")

    series = [(args.control, float(stored[args.control]["total_equity"])), *((d, rebuilt[d][0]) for d in targets)]
    jumps = check_daily_moves(series)
    if jumps:
        logger.error(
            f"ABORT: {jumps} move more than {DAILY_MOVE_TOLERANCE:.0%} in one session from the previous "
            f"row of the repaired series — a per-session price is wrong."
        )
        return 2
    print(
        f"largest step {max((abs(v / p - 1) for (_, p), (_, v) in zip(series, series[1:], strict=False)), default=0):.3%} "
        f"(gate {DAILY_MOVE_TOLERANCE:.0%})"
    )

    if not args.apply:
        print(f"\nDRY RUN — would re-mark {len(targets)} rows: {targets}")
        return 0

    for day in targets:
        equity, realized = rebuilt[day]
        client.table("portfolio_performance").update(
            {"total_equity": round(equity, 2), "realized": round(realized, 2)}
        ).match({"portfolio_id": pid, "date": day}).execute()
        print(f"updated {day}: equity {equity:.2f}, realized {realized:.2f}")
    logger.info(f"Re-marked {len(targets)} portfolio_performance rows for {args.owner}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
