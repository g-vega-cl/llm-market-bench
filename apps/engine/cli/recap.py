"""Deterministic daily-recap CLI command for portfolio returns, receipts, SPY, and trade reasoning."""

from __future__ import annotations

import argparse
import json
import logging
import statistics as st
from collections import Counter
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from core.config import ARCHIVED_PORTFOLIO_OWNER_IDS
from core.db import get_db_client

logger = logging.getLogger(__name__)

COMMAND_DAILY_RECAP = "daily-recap"
NY_TZ = ZoneInfo("America/New_York")
ATTESTATION_BATCH_SIZE = 40
DEFAULT_TRADE_LIMIT = 2000


def _to_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _session_utc_bounds(session_date: str) -> tuple[str, str]:
    day = date.fromisoformat(session_date[:10])
    start_et = datetime.combine(day, time.min, tzinfo=NY_TZ)
    end_et = datetime.combine(day + timedelta(days=1), time.min, tzinfo=NY_TZ)
    return start_et.astimezone(ZoneInfo("UTC")).isoformat(), end_et.astimezone(ZoneInfo("UTC")).isoformat()


def compute_portfolio_returns(
    portfolios: list[dict[str, Any]],
    perf_rows: list[dict[str, Any]],
    *,
    archived_owner_ids: frozenset[str] | set[str] | None = None,
) -> tuple[list[dict[str, Any]], int, list[str]]:
    """Compute open-vs-now returns for active portfolios while excluding archived owners."""
    archived = ARCHIVED_PORTFOLIO_OWNER_IDS if archived_owner_ids is None else archived_owner_ids
    perf_by_pid = {str(r.get("portfolio_id")): r for r in perf_rows if r.get("portfolio_id")}

    results: list[dict[str, Any]] = []
    notes: list[str] = []
    archived_excluded = 0

    for port in portfolios:
        owner_id = str(port.get("owner_id") or "").strip()
        if owner_id in archived:
            archived_excluded += 1
            continue
        pid = str(port.get("id") or "")
        perf = perf_by_pid.get(pid) or {}
        open_eq = _to_float(perf.get("open_equity"))
        curr_eq = _to_float(perf.get("total_equity"))
        if curr_eq is None:
            curr_eq = _to_float(port.get("total_equity"))

        if open_eq is not None and open_eq > 0 and curr_eq is not None:
            ret_pct: float | None = round(((curr_eq - open_eq) / open_eq) * 100.0, 4)
            basis = "open_equity"
        else:
            ret_pct = None
            basis = "missing_open_equity"
            notes.append(f"{owner_id or pid[:8]}: open_equity missing; open-vs-now return unavailable.")

        results.append(
            {
                "portfolio_id": pid,
                "owner_id": owner_id,
                "open_equity": open_eq,
                "total_equity": curr_eq,
                "return_pct": ret_pct,
                "return_basis": basis,
            }
        )

    results.sort(key=lambda r: (r["return_pct"] is None, -(r["return_pct"] or 0.0), r["owner_id"]))
    return results, archived_excluded, notes


def summarize_receipt_coverage(
    trades: list[dict[str, Any]],
    attestations: list[dict[str, Any]],
) -> dict[str, Any]:
    """Summarize broker receipt coverage from order_attestations joined onto ledger trades."""
    trade_ids = [str(t["id"]) for t in trades if t.get("id") is not None]
    seen_receipt_ids = {str(a["trade_id"]) for a in attestations if a.get("trade_id") is not None}
    filled_ids = {
        str(a["trade_id"]) for a in attestations if a.get("trade_id") is not None and a.get("status") == "FILLED"
    }
    verified_filled = sum(1 for tid in trade_ids if tid in filled_ids)
    no_receipt = sum(1 for tid in trade_ids if tid not in seen_receipt_ids)
    coverage_pct = round(100.0 * verified_filled / len(trade_ids), 2) if trade_ids else None
    return {
        "total_trades": len(trade_ids),
        "verified_filled_count": verified_filled,
        "no_receipt_count": no_receipt,
        "coverage_pct": coverage_pct,
        "attestation_status_counts": dict(Counter(str(a.get("status") or "UNKNOWN") for a in attestations)),
        "trade_alpaca_status_counts": dict(Counter(str(t.get("alpaca_status") or "NONE") for t in trades)),
    }


def summarize_spy_benchmark(spy_rows: list[dict[str, Any]], session_date: str) -> dict[str, Any]:
    """Extract SPY open, close, and current mark plus open-vs-close/current percentage move."""
    if not spy_rows:
        return {
            "date": session_date,
            "open": None,
            "close": None,
            "current": None,
            "fetched_at": None,
            "open_to_close_pct": None,
            "open_to_current_pct": None,
        }
    ordered = sorted(spy_rows, key=lambda r: str(r.get("fetched_at") or ""))
    first, latest = ordered[0], ordered[-1]
    open_px = _to_float(first.get("open"))
    close_px = _to_float(latest.get("close"))
    curr_px = _to_float(latest.get("price"))
    if curr_px is None:
        curr_px = close_px
    if close_px is None:
        close_px = curr_px
    open_to_close = round(((close_px - open_px) / open_px) * 100.0, 4) if open_px and open_px > 0 and close_px else None
    open_to_curr = round(((curr_px - open_px) / open_px) * 100.0, 4) if open_px and open_px > 0 and curr_px else None
    return {
        "date": session_date,
        "open": open_px,
        "close": close_px,
        "current": curr_px,
        "fetched_at": latest.get("fetched_at"),
        "open_to_close_pct": open_to_close,
        "open_to_current_pct": open_to_curr,
    }


def attach_trade_reasoning(trades: list[dict[str, Any]], owner_by_pid: dict[str, str]) -> list[dict[str, Any]]:
    """Attach owner_id and write-once trades.reasoning snapshot fields to each trade row."""
    return [
        {
            "id": t.get("id"),
            "portfolio_id": t.get("portfolio_id"),
            "owner_id": owner_by_pid.get(str(t.get("portfolio_id") or "")),
            "ticker": t.get("ticker"),
            "signal": t.get("signal"),
            "quantity": t.get("quantity"),
            "price": _to_float(t.get("price")),
            "executed_at": t.get("executed_at"),
            "alpaca_status": t.get("alpaca_status"),
            "alpaca_order_id": t.get("alpaca_order_id"),
            "reasoning": t.get("reasoning"),
            "reasoning_source": t.get("reasoning_source"),
        }
        for t in trades
    ]


def _summarize_portfolios(rows: list[dict[str, Any]]) -> dict[str, Any]:
    rets = [r["return_pct"] for r in rows if r["return_pct"] is not None]
    return {
        "active_count": len(rows),
        "with_open_equity": len(rets),
        "missing_open_equity": len(rows) - len(rets),
        "median_return_pct": round(st.median(rets), 4) if rets else None,
        "mean_return_pct": round(st.mean(rets), 4) if rets else None,
        "best_return_pct": max(rets) if rets else None,
        "worst_return_pct": min(rets) if rets else None,
    }


def _fetch_attestations(client: Any, trade_ids: list[str]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for i in range(0, len(trade_ids), ATTESTATION_BATCH_SIZE):
        batch = trade_ids[i : i + ATTESTATION_BATCH_SIZE]
        res = (
            client.table("order_attestations")
            .select("trade_id,status,kind,venue_account,filled_at")
            .in_("trade_id", batch)
            .execute()
        )
        rows.extend(res.data or [])
    return rows


def build_daily_recap(
    target_date: str | None = None,
    *,
    client: Any = None,
    archived_owner_ids: frozenset[str] | set[str] | None = None,
) -> dict[str, Any]:
    """Fetch read-only tables and assemble the structured daily recap payload."""
    session_date = (target_date or datetime.now(NY_TZ).date().isoformat())[:10]
    sb = client if client is not None else get_db_client()
    start_utc, end_utc = _session_utc_bounds(session_date)

    portfolios = sb.table("portfolios").select("id,owner_id,total_equity,cash_balance").execute().data or []
    perf_rows = (
        sb.table("portfolio_performance")
        .select("portfolio_id,date,open_equity,total_equity,cash_balance")
        .eq("date", session_date)
        .execute()
        .data
        or []
    )
    trades = (
        sb.table("trades")
        .select(
            "id,portfolio_id,ticker,signal,quantity,price,executed_at,"
            "alpaca_status,alpaca_order_id,reasoning,reasoning_source"
        )
        .gte("executed_at", start_utc)
        .lte("executed_at", end_utc)
        .order("executed_at", desc=False)
        .limit(DEFAULT_TRADE_LIMIT)
        .execute()
        .data
        or []
    )
    trade_ids = [str(t["id"]) for t in trades if t.get("id") is not None]
    attestations = _fetch_attestations(sb, trade_ids) if trade_ids else []
    spy_rows = (
        sb.table("price_history")
        .select("ticker,open,close,price,fetched_at")
        .eq("ticker", "SPY")
        .gte("fetched_at", f"{session_date}T00:00:00Z")
        .lte("fetched_at", f"{session_date}T23:59:59Z")
        .order("fetched_at", desc=False)
        .execute()
        .data
        or []
    )

    portfolio_rows, archived_excluded, notes = compute_portfolio_returns(
        portfolios, perf_rows, archived_owner_ids=archived_owner_ids
    )
    spy = summarize_spy_benchmark(spy_rows, session_date)
    if spy["open"] is None:
        notes.append(f"No SPY price_history bar with open price found for {session_date}.")
    owner_by_pid = {str(p.get("id") or ""): str(p.get("owner_id") or "") for p in portfolios}

    return {
        "date": session_date,
        "archived_excluded_count": archived_excluded,
        "portfolio_summary": _summarize_portfolios(portfolio_rows),
        "portfolios": portfolio_rows,
        "spy": spy,
        "receipt_coverage": summarize_receipt_coverage(trades, attestations),
        "trades": attach_trade_reasoning(trades, owner_by_pid),
        "notes": notes,
    }


def format_daily_recap_text(report: dict[str, Any]) -> str:
    """Format a concise plain-text daily recap."""
    spy = report["spy"]
    cov = report["receipt_coverage"]
    summary = report["portfolio_summary"]
    lines = [
        f"Daily Recap {report['date']} (active={summary['active_count']}, archived_excluded={report['archived_excluded_count']})",
        f"SPY: open={spy['open']} close={spy['close']} current={spy['current']} open_to_close_pct={spy['open_to_close_pct']}",
        f"Receipts: {cov['verified_filled_count']}/{cov['total_trades']} FILLED ({cov['coverage_pct']}%), no_receipt={cov['no_receipt_count']}",
    ]
    for row in report["portfolios"]:
        ret = f"{row['return_pct']:+.2f}%" if row["return_pct"] is not None else "n/a (missing open_equity)"
        lines.append(f"  - {row['owner_id']}: {ret} (eq={row['total_equity']}, open={row['open_equity']})")
    if report["trades"]:
        lines.append("Trades:")
        for tr in report["trades"]:
            note = tr["reasoning"] or "(no reasoning snapshot)"
            lines.append(
                f"  - {tr['owner_id']} {tr['signal']} {tr['quantity']} {tr['ticker']} @ {tr['price']} "
                f"[{tr['alpaca_status']}] — {note}"
            )
    for note in report["notes"]:
        lines.append(f"NOTE: {note}")
    return "\n".join(lines)


def handle_daily_recap(args: argparse.Namespace) -> None:
    """CLI handler for daily-recap."""
    report = build_daily_recap(target_date=getattr(args, "target_date", None))
    if getattr(args, "json", False):
        print(json.dumps(report, indent=2))
    else:
        print(format_daily_recap_text(report))
