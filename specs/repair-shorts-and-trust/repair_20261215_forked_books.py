"""Repair the 2026-12-15 pre-rename forks and orphan rows.

Sessions applied (all 2026-12-15):

    books   trades moved  repair
    sys-picks-gpt-6-luna (1544…) -> sys-picks-gpt-luna (dcec…)
            6 entry legs closed at the official close, 5 bps slip, stamp
            2026-12-15T20:57:00Z (the picks lane's 15:57 ET edge); the close
            rows are NO_MIRROR because the venue was already shut
    sys-daily-spy-MiniMax-M3.1-Flash (2593…) -> sys-daily-spy-minimax-flash (9749…)
    sys-daily-spy-close-MiniMax-M3.1-Flash (623d…) -> sys-daily-spy-close-minimax-flash (c048…)
            2 closed trades each; slot equity moves by the day's realized P&L
    portfolio_performance of deleted 74ae… (no portfolio row) removed.

Close prices (official 2026-12-15 EOD, `price_history`): AVGO 356.45499,
GLD 339.80, NVDA 120.26, ORCL 109.35, USO 127.46, UUP 30.255.

Run from the main checkout, dry-run first:

    ./apps/engine/.venv/bin/python3 .agents/skills/ship/scripts/run_spec_in_worktree.py \
        .worktrees/repair-shorts-and-trust specs/repair-shorts-and-trust/repair_20261215_forked_books.py
    ... same with --apply
"""

from __future__ import annotations

import sys
from datetime import time
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "apps" / "engine"))

from core.db import get_db_client  # noqa: E402
from execution.picks_close import persist_close  # noqa: E402
from execution.picks_legs import _write_close_legs, trade_timestamp  # noqa: E402
from execution.system_portfolios import INITIAL_PORTFOLIO_CASH  # noqa: E402

APPLY = "--apply" in sys.argv
SESSION = "2026-12-15"
SLIP = 0.0005
EXIT_TS = trade_timestamp(SESSION, time(15, 57))
CLOSES = {
    "AVGO": 356.45499,
    "GLD": 339.80,
    "NVDA": 120.26,
    "ORCL": 109.35,
    "USO": 127.46,
    "UUP": 30.255,
}

GPT_SLOT = "dcec6ef8-9ba0-4b63-8a11-53d9580994f6"
GPT_STRAY = "1544fc36-3d11-470b-b629-e2dfc6255b39"
DAILY_PAIRS = [
    ("9749c526-1c18-4ec9-8e52-96975864c922", "25939c96-0451-4b78-b95f-ccbb07e4e593"),
    ("c04839ac-69aa-4892-a9a5-a8e419f35907", "623d31d4-e36e-4b29-9f3b-27978593b3cd"),
]
ORPHAN_PERF_ID = "74aece7b-af92-4ea4-a94c-9fe33ce8d8de"

client = get_db_client()


def rows(table, **filters):
    q = client.table(table).select("*")
    for key, value in filters.items():
        q = q.eq(key, value) if not isinstance(value, list) else q.in_(key, value)
    return q.execute().data or []


def portfolio(pid):
    found = rows("portfolios", id=pid)
    return found[0] if found else None


def trades_for(pid):
    return client.table("trades").select("*").eq("portfolio_id", pid).execute().data or []


def print_plan():
    print(f"== repair plan for {SESSION} (apply={APPLY}) ==")
    slot, stray = portfolio(GPT_SLOT), portfolio(GPT_STRAY)
    if stray is None and slot is not None:
        print("gpt picks: already merged (stray absent)")
    else:
        assert slot and stray, "gpt picks portfolios missing"
        stray_trades = trades_for(GPT_STRAY)
        entries = [t for t in stray_trades if t["signal"] in ("BUY", "SHORT") and t["realized_pnl"] is None]
        assert len(entries) == 6 and all(str(t["executed_at"])[:10] == SESSION for t in entries), entries
        assert not [t for t in trades_for(GPT_SLOT) if str(t["executed_at"])[:10] == SESSION]
        legs, _lp, _sp, pnl = _write_close_legs(client, GPT_SLOT, entries, CLOSES, SLIP, EXIT_TS, dry_run=True)
        expected = INITIAL_PORTFOLIO_CASH + sum(
            float(t["realized_pnl"]) for t in trades_for(GPT_SLOT) if t["signal"] in ("SELL", "COVER") and t.get("realized_pnl") is not None
        ) + pnl
        print(f"gpt picks: move {len(entries)} entries to slot, close {len(legs)} legs, pnl {pnl:+.2f}, eq -> {expected:.2f}")
        if APPLY:
            _apply_gpt(slot, stray, entries)
    for slot_id, dup_id in DAILY_PAIRS:
        slot_row, dup = portfolio(slot_id), portfolio(dup_id)
        if dup is None:
            print(f"daily-spy {slot_id[:8]}: duplicate gone")
            continue
        dup_trades = trades_for(dup_id)
        pnl = sum(float(t["realized_pnl"]) for t in dup_trades if t["signal"] in ("SELL", "COVER"))
        print(
            f"daily-spy {slot_row['owner_id']}: move {len(dup_trades)} trades, "
            f"day pnl {pnl:+.2f}, eq {float(slot_row['total_equity']):.2f} -> {float(slot_row['total_equity']) + pnl:.2f}"
        )
        if APPLY:
            _apply_daily(slot_row, dup, dup_trades, pnl)
    orphan = rows("portfolio_performance", portfolio_id=ORPHAN_PERF_ID)
    if orphan:
        print(f"orphan perf row for {ORPHAN_PERF_ID[:8]}: {len(orphan)} row(s) -> delete")
        if APPLY:
            client.table("portfolio_performance").delete().eq("portfolio_id", ORPHAN_PERF_ID).execute()
    negative = client.table("portfolio_positions").select("id,portfolio_id,ticker,quantity").lt("quantity", 0).execute().data or []
    print(f"negative portfolio_positions remaining: {len(negative)}")


def _apply_gpt(slot, stray, entries):
    slot_id, stray_id = slot["id"], stray["id"]
    entry_ids = [t["id"] for t in entries]
    long_cost = sum(float(t["price"]) * int(t["quantity"]) for t in entries if t["signal"] == "BUY")
    pre_close_cash = float(slot["cash_balance"]) - long_cost
    # 1. Move the six open legs to the slot book.
    client.table("trades").update({"portfolio_id": slot_id}).in_("id", entry_ids).execute()
    # 2. Remove every position row from the stray (longs + the duplicate negative shorts).
    client.table("portfolio_positions").delete().eq("portfolio_id", stray_id).execute()
    # 3. Close the moved legs with the pure ledger writer; no venue order after hours.
    moved = [t for t in trades_for(slot_id) if t["id"] in entry_ids]
    legs, long_proceeds, short_pnl, pnl = _write_close_legs(client, slot_id, moved, CLOSES, SLIP, EXIT_TS, dry_run=False)
    exit_ids = [leg["trade_id"] for leg in legs if leg.get("trade_id")]
    if exit_ids:
        client.table("trades").update({"alpaca_status": "NO_MIRROR"}).in_("id", exit_ids).execute()
    state = persist_close(client, SimpleNamespace(cash_balance=pre_close_cash), slot_id, SESSION, False, long_proceeds, short_pnl)
    # 4. Remove the stray (its perf rows first; its only rows were today's).
    client.table("portfolio_performance").delete().eq("portfolio_id", stray_id).execute()
    assert not trades_for(stray_id), "stray still owns trades"
    client.table("portfolios").delete().eq("id", stray_id).execute()
    print(f"  gpt applied: exits={len(exit_ids)} pnl={pnl:+.2f} session_eq={state['session_equity']:.2f}")


def _apply_daily(slot_row, dup, dup_trades, pnl):
    slot_id, dup_id = slot_row["id"], dup["id"]
    slot_equity = float(slot_row["total_equity"])
    new_equity = round(slot_equity + pnl, 10)
    ids = [t["id"] for t in dup_trades]
    client.table("trades").update({"portfolio_id": slot_id}).in_("id", ids).execute()
    client.table("portfolios").update(
        {
            "cash_balance": new_equity,
            "total_equity": new_equity,
            "realized": new_equity,
            "buying_power": new_equity,
            "excess_liquidity": new_equity,
        }
    ).eq("id", slot_id).execute()
    existing = (
        client.table("portfolio_performance")
        .select("portfolio_id")
        .eq("portfolio_id", slot_id)
        .eq("date", SESSION)
        .execute()
        .data
        or []
    )
    perf = {"portfolio_id": slot_id, "date": SESSION, "total_equity": new_equity, "cash_balance": new_equity,
            "buying_power": new_equity, "realized": new_equity}
    if existing:
        client.table("portfolio_performance").update(perf).eq("portfolio_id", slot_id).eq("date", SESSION).execute()
    else:
        client.table("portfolio_performance").insert(perf).execute()
    client.table("portfolio_performance").delete().eq("portfolio_id", dup_id).execute()
    client.table("portfolio_positions").delete().eq("portfolio_id", dup_id).execute()
    assert not trades_for(dup_id)
    client.table("portfolios").delete().eq("id", dup_id).execute()
    print(f"  daily applied: slot eq -> {new_equity:.2f}, duplicate {dup_id[:8]} removed")


print_plan()
if APPLY:
    print("== apply complete ==")
