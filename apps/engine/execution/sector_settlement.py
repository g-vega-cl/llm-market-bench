"""Settle sector legs a missed exit left open, before a new cycle sizes against cash.

A weekly cycle's Friday exit can miss: a half day used to be unreachable, the
daemon can be down, or one leg can be unpriced. The next Monday's entry then buys
on top of the open book, and because ``_enter_sector_legs`` upserts
``portfolio_positions`` on ``(portfolio_id, ticker)`` the older lot disappears from
the position table while its cash stays spent — the mark then values one lot
against two lots' cash and the equity curve shows a phantom drawdown (live,
2026-11-30: a $2,328.82 lost lot, and a +34.8% seven-day chip built on it).

So the entry path settles first, through the lane's own exit code, at this
session's quote. Settlement is a full exit: it books the closing rows, credits
cash, clears the position and writes the snapshot, which is why it is not
reimplemented here. What this module owns is *which* owners owe a close and
*whether* any leg is still open afterwards — a lane that cannot price its stale
leg must refuse the new cycle, not trade over it.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from core.config import logger
from execution.sector_exit import open_entries_for
from execution.sector_ledger import ENTRY_SIGNALS
from execution.system_portfolios import MECHANICAL_SECTOR_OWNER_IDS, SYS_SECTOR_LS_OWNER_ID

WEEKLY_SECTOR_OWNERS = [SYS_SECTOR_LS_OWNER_ID, *MECHANICAL_SECTOR_OWNER_IDS]


def should_settle_before_entry(today: date, live_day: date) -> bool:
    """Only a run for the live Monday settles a prior cycle.

    Comparing against the *live* date, not "was a target date passed": the documented
    manual trigger ``sector-trade --action entry --target-date <today>`` is the same
    session and must settle, while a backdated date must not hand another cycle's legs
    to an exit (``plan_exits`` closes every open entry it is handed).
    """
    return today == live_day and today.weekday() == 0


def _portfolio_row(client: Any, owner_id: str) -> dict[str, Any] | None:
    """Read-only: a settlement scan must never mint a portfolio row."""
    res = client.table("portfolios").select("id, owner_id").eq("owner_id", owner_id).limit(1).execute()
    rows = getattr(res, "data", None) or []
    return rows[0] if rows and rows[0].get("id") else None


def open_legs_by_owner(client: Any, session_day: str) -> tuple[dict[str, list[dict[str, Any]]], set[str]]:
    """Weekly sector portfolios still holding entries that no exit row closes.

    Returns the legs per owner **and** the owners whose ledger could not be read whole.
    A read failure has to travel: silently skipping the owner is how a lane enters on top
    of the stranded legs this scan exists to find.
    """
    found: dict[str, list[dict[str, Any]]] = {}
    unreadable: set[str] = set()
    for owner_id in WEEKLY_SECTOR_OWNERS:
        signals = ENTRY_SIGNALS if owner_id == SYS_SECTOR_LS_OWNER_ID else ("BUY",)
        try:
            portfolio = _portfolio_row(client, owner_id)
            if not portfolio:
                continue
            legs = open_entries_for(client, portfolio["id"], session_day, signals)
        except Exception as exc:  # one unreadable lane must not freeze the other four
            logger.exception(f"Could not read open legs for {owner_id} on {session_day}: {exc}")
            unreadable.add(owner_id)
            continue
        if legs:
            found[owner_id] = legs
    return found, unreadable


async def settle_stranded_sector_cycles(
    client: Any,
    session_day: str,
    price_map: dict[str, float],
    stranded: dict[str, list[dict[str, Any]]],
    dry_run: bool = False,
) -> dict[str, Any]:
    """Close every stranded leg through the lane's exit path, then re-check the book.

    ``remaining_open`` is the post-condition, re-read from the ledger rather than
    inferred from the exits' own return values: an exit that skipped an unpriced
    leg reports success, and entering on top of that leg is the bug.
    """
    if not stranded:
        return {"status": "skipped", "reason": "No stranded legs", "settled": {}, "remaining_open": 0}

    from execution.sector_trading import execute_mechanical_sector_exit, execute_system_sector_exit

    settled: dict[str, Any] = {}
    failed: set[str] = set()
    for owner_id, legs in stranded.items():
        # Close only the legs this run identified. The exit re-plans the whole book,
        # so without the ids it would also close a partially-written same-session lot
        # and leave the week flat with a fabricated round trip.
        entry_ids = {str(leg["id"]) for leg in legs if leg.get("id")}
        unpriced = sorted({str(leg.get("ticker")) for leg in legs if not price_map.get(str(leg.get("ticker")))})
        if unpriced:
            # A partial close would book cash-only equity over a position that is still
            # open, and the leg it skipped would survive as "settled". Leave the owner
            # blocked instead; the marks loop keeps its real mark meanwhile.
            logger.error(f"{owner_id}: stranded leg(s) {unpriced} have no price on {session_day}; not settling.")
            settled[owner_id] = {"status": "error", "reason": f"unpriced legs: {unpriced}"}
            failed.add(owner_id)
            continue
        try:
            if owner_id == SYS_SECTOR_LS_OWNER_ID:
                result = await execute_system_sector_exit(
                    week_end_date=session_day,
                    price_map=price_map,
                    dry_run=dry_run,
                    only_entry_ids=entry_ids,
                )
            else:
                result = await execute_mechanical_sector_exit(
                    owner_id=owner_id,
                    week_end_date=session_day,
                    price_map=price_map,
                    dry_run=dry_run,
                    only_entry_ids=entry_ids,
                )
            settled[owner_id] = result
            if (result or {}).get("status") == "error":
                failed.add(owner_id)
        except Exception as exc:  # one bad owner must not strand the rest of the book
            logger.exception(f"Could not settle stranded sector legs for {owner_id}: {exc}")
            settled[owner_id] = {"status": "error", "reason": str(exc)}
            failed.add(owner_id)

    if dry_run:
        still_open: dict[str, list[dict[str, Any]]] = {}
        unreadable_after: set[str] = set()
    else:
        try:
            still_open, unreadable_after = open_legs_by_owner(client, session_day)
        except Exception as exc:  # the exits already wrote; never raise past this point
            logger.exception(f"Post-condition re-read failed on {session_day}: {exc}")
            still_open, unreadable_after = {}, set()
    remaining = sum(len(legs) for legs in still_open.values())
    if unreadable_after:
        logger.error(f"Sector ledger unreadable after settlement for {sorted(unreadable_after)} on {session_day}.")
    if remaining:
        logger.error(f"{remaining} sector leg(s) are still open after settlement on {session_day}.")
    return {
        "status": "success" if remaining == 0 and not failed else "error",
        "settled": settled,
        "remaining_open": remaining,
        # An exit that closed its legs and then raised on the cash write leaves the
        # ledger flat, so the open-leg re-read cannot see it: the owner's status can.
        "failed": sorted(failed | unreadable_after),
        "still_open": sorted(still_open),
        "unreadable": sorted(unreadable_after),
        "dry_run": dry_run,
    }


async def settle_before_new_cycle(client: Any, mdm: Any, session_day: str, dry_run: bool = False) -> set[str]:
    """Settle a prior cycle's stranded legs before this one sizes.

    Returns the owners whose entry must **not** run: one that still holds an open
    leg, or whose exit closed its legs but raised before crediting the cash. Empty
    means the book is flat and the entry may proceed. Blocking is per owner — an
    unpriced leg on one lane is not a reason to freeze the other four.
    """
    stranded, unreadable = open_legs_by_owner(client, session_day)
    # An owner whose ledger could not be read is blocked *before* the empty check: if it is
    # the only lane holding legs and the other four are flat, `stranded` is empty and the
    # early return would let it enter on top of them.
    if not stranded:
        return set(unreadable)
    if unreadable:
        logger.error(f"Sector ledger unreadable for {sorted(unreadable)}; those lanes will not enter.")

    tickers = sorted({str(leg["ticker"]).upper() for legs in stranded.values() for leg in legs if leg.get("ticker")})
    quotes = await mdm.get_quotes(tickers, force_refresh=True)
    price_map = {t: float(q.price) for t, q in quotes.items() if q.price and q.price > 0}
    counts = ", ".join(f"{owner}={len(legs)}" for owner, legs in stranded.items())
    logger.warning(f"Settling stranded sector legs before the {session_day} entry ({counts}).")

    settlement = await settle_stranded_sector_cycles(client, session_day, price_map, stranded, dry_run=dry_run)
    blocked = set(settlement["failed"]) | set(settlement["still_open"]) | unreadable
    if blocked:
        logger.error(
            f"Sector entry blocked for {sorted(blocked)} on {session_day}: "
            f"{settlement['remaining_open']} leg(s) still open, {len(settlement['failed'])} owner(s) failed."
        )
    return blocked
