"""Settle daily stock-picker legs a missed close left open, before a new session sizes.

The 15:57-16:00 ET exit window can miss — the daemon can be restarting, one leg can
be unpriced, or a build without the exchange-calendar gate can fill on a holiday. A
leg stamped on an earlier session is then invisible to ``execute_picks_exits`` (it
selected ``executed_at startswith(session_date)``), while ``execute_picks_entries``
refused every later session with ``unclosed prior legs (<date>)``. One missed window
was therefore permanent and silent: live, 2026-11-26 phantom Thanksgiving fills
froze all four ``sys-picks-*`` books for eight sessions while the marks loop kept
writing current-looking snapshots.

So the entry path settles first, through the lane's own exit code, at the current
session's print; the exit path itself now closes any leg stamped on or before its
own session, so a missed window heals on the next run rather than latching. What
this module owns is *which* owners owe a close and *whether* any leg is still open
afterwards — a lane that cannot price its stale leg must refuse to enter, not trade
over it.

A leg stamped on a session that never traded is **not** settled here: it has no
legitimate print, and closing it at the next session's quote would book a fabricated
round trip before the void repair can run. Those owners are blocked and reported.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time
from typing import Any

from core.config import logger
from trading.market_calendar import is_us_trading_day

PICKS_ENTRY_SIGNALS = ("BUY", "SHORT")
STUCK_LANE_TITLE = "Picks lane blocked by stranded legs"
# One of the four types the audits page renders (`DB_ANOMALY | DATA_QUALITY | CODE_ERROR`,
# plus `SYSTEM_LOG`): a type the page does not know about is a row no operator ever sees.
STUCK_LANE_AUDIT_TYPE = "DB_ANOMALY"


def should_settle_before_entry(session_date: str, live_date: str) -> bool:
    """Only a run for the live session settles a prior one.

    Comparing against the *live* date, not "was a target date passed": a manual
    ``picks-trade --action entry --target-date <today>`` is the same session and must
    settle, while a backdated run must not hand an older cycle's legs to an exit.
    """
    return session_date[:10] == live_date[:10]


def _is_trading_session(day: str) -> bool:
    try:
        return is_us_trading_day(date.fromisoformat(day[:10]))
    except ValueError:
        return False


def _portfolio_id(client: Any, owner_id: str) -> str | None:
    """Read-only: a settlement scan must never mint a portfolio row."""
    res = client.table("portfolios").select("id").eq("owner_id", owner_id).limit(1).execute()
    rows = getattr(res, "data", None) or []
    return str(rows[0]["id"]) if rows and rows[0].get("id") else None


def _legs_by_owner(client: Any, before_date: str, tradable: bool) -> dict[str, list[dict[str, Any]]]:
    """Open entry legs stamped before ``before_date``, split by whether their session traded."""
    from execution.stock_picks_trading import picks_model_tracks, picks_owner_id

    found: dict[str, list[dict[str, Any]]] = {}
    for model_name in picks_model_tracks():
        owner_id = picks_owner_id(model_name)
        portfolio_id = _portfolio_id(client, owner_id)
        if not portfolio_id:
            continue
        open_trades = (
            client.table("trades")
            .select("id, ticker, signal, quantity, price, executed_at")
            .eq("portfolio_id", portfolio_id)
            .is_("realized_pnl", "null")
            .execute()
            .data
            or []
        )
        legs = [
            t
            for t in open_trades
            if t.get("signal") in PICKS_ENTRY_SIGNALS
            and str(t.get("executed_at", ""))[:10]
            and str(t.get("executed_at", ""))[:10] < before_date[:10]
            and _is_trading_session(str(t.get("executed_at", ""))[:10]) is tradable
        ]
        if legs:
            found[owner_id] = legs
    return found


def open_legs_by_owner(client: Any, session_date: str) -> dict[str, list[dict[str, Any]]]:
    """Picks portfolios holding entries stamped on an earlier *trading* session."""
    return _legs_by_owner(client, session_date, tradable=True)


def phantom_legs_by_owner(client: Any, session_date: str) -> dict[str, list[dict[str, Any]]]:
    """Picks portfolios holding entries stamped on a session that never traded.

    These cannot be settled at any print; they are voided by
    ``apps/engine/scripts/void_phantom_legs.py``.
    """
    return _legs_by_owner(client, session_date, tradable=False)


async def settle_stranded_picks_legs(
    client: Any,
    session_date: str,
    price_map: dict[str, float],
    stranded: dict[str, list[dict[str, Any]]],
    dry_run: bool = False,
    at: time | None = None,
    get_or_create_system_portfolio_fn: Any | None = None,
) -> dict[str, Any]:
    """Close every stranded leg through the lane's exit path, then re-check the book.

    ``remaining_open`` is the post-condition, re-read from the ledger rather than
    inferred from the exits' own return values: an exit that skipped an unpriced leg
    reports success, and entering on top of that leg is the bug.
    """
    from execution.stock_picks_trading import SESSION_OPEN_ET, execute_picks_exits

    if not stranded:
        return {"status": "skipped", "reason": "No stranded legs", "settled": {}, "remaining_open": 0}

    settled: dict[str, Any] = {}
    failed: set[str] = set()
    for owner_id, legs in stranded.items():
        # Close only the legs this run identified: the exit re-plans the whole book,
        # so without the ids it would also close a later session's lot.
        entry_ids = {str(leg["id"]) for leg in legs if leg.get("id")}
        unpriced = sorted({str(leg.get("ticker")) for leg in legs if not price_map.get(str(leg.get("ticker")))})
        if unpriced:
            # A partial close would book cash-only equity over a position that is still
            # open, and the leg it skipped would survive as "settled". Leave the owner
            # blocked instead; the marks loop keeps its real mark meanwhile.
            logger.error(f"[{owner_id}] Stranded leg(s) {unpriced} have no price on {session_date}; not settling.")
            settled[owner_id] = {"status": "error", "reason": f"unpriced legs: {unpriced}"}
            failed.add(owner_id)
            continue
        try:
            result = await execute_picks_exits(
                session_date,
                price_map,
                dry_run=dry_run,
                get_supabase_client_fn=lambda: client,
                get_or_create_system_portfolio_fn=get_or_create_system_portfolio_fn,
                only_entry_ids=entry_ids,
                at=at or SESSION_OPEN_ET,
            )
            settled[owner_id] = {
                "status": result.get("status"),
                "portfolio": (result.get("portfolios") or {}).get(owner_id),
                "skipped": (result.get("skipped") or {}).get(owner_id),
            }
            if result.get("status") == "error" or owner_id not in (result.get("portfolios") or {}):
                failed.add(owner_id)
        except Exception as exc:  # one bad owner must not strand the rest of the book
            logger.exception(f"Could not settle stranded picks legs for {owner_id}: {exc}")
            settled[owner_id] = {"status": "error", "reason": str(exc)}
            failed.add(owner_id)

    still_open = {} if dry_run else open_legs_by_owner(client, session_date)
    remaining = sum(len(legs) for legs in still_open.values())
    if remaining:
        logger.error(f"{remaining} picks leg(s) are still open after settlement on {session_date}.")
    return {
        "status": "success" if remaining == 0 and not failed else "error",
        "settled": settled,
        "remaining_open": remaining,
        # An exit that closed its legs and then raised on the cash write leaves the
        # ledger flat, so the open-leg re-read cannot see it: the owner's status can.
        "failed": sorted(failed),
        "still_open": sorted(still_open),
        "dry_run": dry_run,
    }


async def settle_before_entries(
    client: Any,
    session_date: str,
    live_date: str,
    price_map: dict[str, float],
    dry_run: bool = False,
    get_or_create_system_portfolio_fn: Any | None = None,
) -> set[str]:
    """Settle a prior session's stranded legs before this one sizes.

    Returns the owners whose entry must **not** run: one that still holds an open
    leg, one whose exit closed its legs but raised before crediting the cash, or one
    holding a leg stamped on a session that never traded (void-only). Empty means the
    book is flat and the entry may proceed. Blocking is per owner — an unpriced leg on
    one lane is not a reason to freeze the other four.
    """
    if not should_settle_before_entry(session_date, live_date):
        return set()

    stranded = open_legs_by_owner(client, session_date)
    phantoms = phantom_legs_by_owner(client, session_date)
    if not stranded and not phantoms:
        # The books are clean. That is also the shape the void repair leaves behind, so
        # the OPEN row it was blocking on has to close here — otherwise the documented
        # heal path leaves a permanent HIGH alert describing books that are trading.
        if not dry_run:
            _repair_flat_cash(client, session_date, get_or_create_system_portfolio_fn)
            resolve_stuck_lane_alerts(client)
        return set()

    settlement: dict[str, Any] = {"failed": [], "still_open": [], "remaining_open": 0}
    if stranded:
        counts = ", ".join(f"{owner}={len(legs)}" for owner, legs in stranded.items())
        logger.warning(f"Settling stranded picks legs before the {session_date} entry ({counts}).")
        settlement = await settle_stranded_picks_legs(
            client,
            session_date,
            price_map,
            stranded,
            dry_run=dry_run,
            get_or_create_system_portfolio_fn=get_or_create_system_portfolio_fn,
        )

    phantom_dates = sorted({str(leg.get("executed_at", ""))[:10] for legs in phantoms.values() for leg in legs})
    if phantoms:
        logger.error(
            f"Picks legs stamped on a non-trading session {phantom_dates} cannot be settled; "
            "void them with apps/engine/scripts/void_phantom_legs.py --session <date>."
        )

    blocked = set(settlement["failed"]) | set(settlement["still_open"]) | set(phantoms)
    if blocked:
        # Error, not warning: a latched lane is invisible on the card (the marks loop is
        # a different process) and used to stay latched for weeks.
        logger.error(
            f"Picks entry blocked for {sorted(blocked)} on {session_date}: "
            f"{settlement['remaining_open']} leg(s) still open, {len(settlement['failed'])} owner(s) failed, "
            f"{len(phantoms)} phantom."
        )
        alert_stuck_lane(
            client, session_date, sorted(blocked), settlement["remaining_open"], phantom_dates, dry_run=dry_run
        )
    elif not dry_run:
        # The lane healed: a stale HIGH row must not outlive the block it describes.
        resolve_stuck_lane_alerts(client)
    return blocked


def _repair_flat_cash(client: Any, session_date: str, portfolio_getter: Any | None) -> None:
    """Re-derive cash for every flat book before an entry sizes on it.

    A settlement that closed its legs and then raised on the balance write leaves the
    book flat with the credit missing. Without this check the next tick declares the
    lane clean, resolves the alert and sizes at half notional on money that never
    arrived — the block would last exactly one tick.
    """
    from types import SimpleNamespace

    from execution.picks_close import reconcile_flat_cash
    from execution.stock_picks_trading import picks_model_tracks, picks_owner_id

    for model_name in picks_model_tracks():
        owner_id = picks_owner_id(model_name)
        portfolio_id = _portfolio_id(client, owner_id)
        if not portfolio_id:
            continue
        rows = (
            client.table("portfolios").select("id, cash_balance").eq("id", portfolio_id).limit(1).execute().data or []
        )
        if not rows:
            continue
        portfolio = SimpleNamespace(cash_balance=float(rows[0].get("cash_balance") or 0.0), id=portfolio_id)
        reconcile_flat_cash(client, portfolio, portfolio_id, owner_id, session_date)


def resolve_stuck_lane_alerts(client: Any, resolved_by: str = "SYSTEM") -> None:
    """Close any OPEN stuck-lane row once the books are flat again (best-effort)."""
    try:
        open_rows = (
            client.table("system_audits")
            .select("id, description")
            .eq("audit_type", STUCK_LANE_AUDIT_TYPE)
            .eq("title", STUCK_LANE_TITLE)
            .eq("status", "OPEN")
            .execute()
            .data
            or []
        )
        for row in open_rows:
            # The audits page renders every row regardless of `status`, so the card itself
            # has to say it healed: a HIGH "refusing to enter" card for a trading book
            # teaches an operator to ignore the surface.
            resolved_at = datetime.now(UTC).isoformat()
            description = str(row.get("description") or "")
            healed = description if description.startswith("RESOLVED") else f"RESOLVED {resolved_at} — {description}"
            client.table("system_audits").update(
                {
                    "status": "RESOLVED",
                    "severity": "LOW",
                    "description": healed,
                    "resolved_at": resolved_at,
                    "resolved_by": resolved_by,
                }
            ).eq("id", row["id"]).execute()
        if open_rows:
            logger.info(f"Resolved {len(open_rows)} stuck picks-lane alert(s) after a clean settlement.")
    except Exception as exc:  # best-effort: resolution must never block an entry
        logger.exception(f"Could not resolve the stuck picks-lane alert: {exc}")


def alert_stuck_lane(
    client: Any,
    session_date: str,
    owners: list[str],
    remaining: int,
    phantom_dates: list[str] | None = None,
    dry_run: bool = False,
) -> None:
    """Open (or refresh) one ``system_audits`` row so a blocked lane is visible.

    The auditor is not the monitor: it runs only on a manual dispatch, is read-only,
    and its ``unliquidated_picks_legs`` finding reaches nothing. The lane that refuses
    to trade is the one that knows, so it reports the fact where an operator looks.
    ``source_id`` is a UUID column, so the session key lives in ``metadata`` and the
    dedupe is "one OPEN row for this lane", refreshed in place. Best-effort — a failed
    alert must never abort the settlement that precedes it.
    """
    progress = f"{remaining} leg(s) still open" if remaining else "no settleable legs"
    description = (
        f"{len(owners)} picks book(s) could not settle prior legs on {session_date} "
        f"({progress}) and are refusing to enter: {', '.join(owners)}."
    )
    if phantom_dates:
        description += f" Legs stamped on non-trading session(s) {', '.join(phantom_dates)} must be voided."
    if remaining or not phantom_dates:
        description += (
            " A leg with no price on a trading session cannot be settled: supply a price, or void it with "
            "apps/engine/scripts/void_phantom_legs.py --allow-trading-day after review."
        )
    metadata = {
        "session_date": session_date,
        "owners": owners,
        "remaining_open": remaining,
        "phantom_sessions": phantom_dates or [],
    }
    if dry_run:
        logger.warning(f"[DRY RUN] Would surface a blocked picks lane on {session_date}: {', '.join(owners)}.")
        return
    try:
        existing = (
            client.table("system_audits")
            .select("id")
            .eq("audit_type", STUCK_LANE_AUDIT_TYPE)
            .eq("title", STUCK_LANE_TITLE)
            .eq("status", "OPEN")
            .limit(1)
            .execute()
            .data
            or []
        )
        if existing:
            client.table("system_audits").update(
                {"description": description, "metadata": metadata, "severity": "HIGH"}
            ).eq("id", existing[0]["id"]).execute()
            return
        client.table("system_audits").insert(
            {
                "audit_type": STUCK_LANE_AUDIT_TYPE,
                "severity": "HIGH",
                "title": STUCK_LANE_TITLE,
                "description": description,
                "status": "OPEN",
                "source_table": "trades",
                "source_id": None,
                "metadata": metadata,
                "analysis_method": "runtime-guard",
                "created_by": "SYSTEM",
            }
        ).execute()
    except Exception as exc:  # alerting is best-effort; the ledger stays the source of truth
        logger.exception(f"Could not record the stuck picks-lane alert for {session_date}: {exc}")
