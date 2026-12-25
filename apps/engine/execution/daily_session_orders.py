"""Live daily session orders for the `sys-daily-spy*` and `sys-daily-tlt-close-*` portfolios.

One entry at 09:31 ET, one exit minutes before the close (15:57 for `sys-daily-spy-*`,
15:50 for the `-close-` families and for TLT), both priced off a *fresh* provider quote at
the instant the order is placed, and both stamped with that instant — a late tick records a
late fill rather than pretending it ran on the minute. The lane is driven by the daemon
(`trading.runner`), not by a GitHub ingestion run, so a skipped workflow cannot leave a leg
open overnight.

SPY and TLT share this implementation and differ only by configuration (`Lane`). They
diverged once, as two separate modules, and the bond lane drifted into writing a
pre-market row that a post-close batch deleted and rebuilt from OHLC — so there is one
code path and a table, not two files.

Money-moving writes live in `daily_session_ledger`, queries in `daily_session_reads`.
Recovery is one mechanism, not a branch per shape: `_reconcile_pending` sweeps every exit
row that still records a pending balance, which covers an interrupted long exit, an
interrupted cover whose short is already stamped, and an interrupted orphan whose BUY is
hidden by the SELL it wrote.

Failure handling, because a three-minute exit window is unforgiving:

- every portfolio is isolated, so one bad row never blocks the rest of the book;
- the long exit is keyed on the ledger, not the position row, so a crash between
  "SELL written" and "position cleared" is finished rather than sold twice;
- an entry first settles any leg left open by an earlier session instead of overwriting
  its position and locking the portfolio out of trading;
- a BUY row with no position row — what the retired pre-market path wrote, and what a
  crash at entry leaves behind — is settled too, because nothing else can see it.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

from core.config import (
    SYS_DAILY_SPY_CLOSE_OWNER_PREFIX,
    SYS_DAILY_SPY_OWNER_PREFIX,
    SYS_DAILY_TLT_CLOSE_OWNER_PREFIX,
    is_allowed_daily_spy_model,
    logger,
    portfolio_owner_for_model,
    resolve_daily_spy_owners,
)
from core.db import get_db_client
from execution import daily_session_reads as reads
from execution.daily_session_ledger import (
    close_long,
    close_short,
    ledger_marker,
    open_leg,
    parse_entry_marker,
    set_cash_only,
    settle_orphan_buy,
)
from execution.daily_session_reconcile import reconcile_pending, stamp_entry_pnl
from execution.daily_trading import get_or_create_system_portfolio
from trading.market_calendar import session_bounds

ET = ZoneInfo("America/New_York")

ENTRY_AFTER_OPEN_MINUTES = 1
ENTRY_WINDOW_MINUTES = 5
EXIT_BEFORE_CLOSE_MINUTES = 3
CLOSE_FAMILY_EXIT_BEFORE_CLOSE_MINUTES = 10


class DeferredLeg(RuntimeError):
    """A close or settlement declined to move money. Fail the tick; do not trade over it."""


# A lane that skipped for one of these reasons had nothing to do; anything else means it
# wanted to trade and could not, which must not be reported as a healthy tick.
BENIGN_SKIPS = ("Not a US trading day", "Outside the ", "No daily ")


@dataclass(frozen=True)
class Lane:
    """One instrument's daily session: who trades it, when it leaves, how it settles.

    `mirror` is False for instruments the house never sends at insert time; those rows are
    still attested later as 1-share venue receipts (that is the attestation drain's policy
    for every unmapped lane), so the flag controls the receipt we submit here, not whether
    the leg ever reaches a broker. `allowed_model` of None means every prediction row is
    traded, as the bond lane always did.
    """

    key: str
    ticker: str
    owner_prefix: str
    exit_before_close: Callable[[str], int]
    mirror: bool = True
    allowed_model: Callable[[str], bool] | None = None
    owners_for: Callable[[str, float | None], list[str]] | None = None

    def owners(self, model_name: str, expected_return_pct: float | None) -> list[str]:
        if self.owners_for is not None:
            return self.owners_for(model_name, expected_return_pct)
        return [f"{self.owner_prefix}{portfolio_owner_for_model(model_name)}"]


def _spy_exit_minutes(owner_id: str) -> int:
    """`sys-daily-spy-close-*` sells ten minutes early; the intraday lane at close-3."""
    if owner_id.startswith(SYS_DAILY_SPY_CLOSE_OWNER_PREFIX):
        return CLOSE_FAMILY_EXIT_BEFORE_CLOSE_MINUTES
    return EXIT_BEFORE_CLOSE_MINUTES


SPY_LANE = Lane(
    key="spy",
    ticker="SPY",
    owner_prefix=SYS_DAILY_SPY_OWNER_PREFIX,
    exit_before_close=_spy_exit_minutes,
    allowed_model=is_allowed_daily_spy_model,
    owners_for=resolve_daily_spy_owners,
)

# TLT's documented exit is the 3:50 PM MOC, which is close-10 on a regular day.
TLT_LANE = Lane(
    key="tlt",
    ticker="TLT",
    owner_prefix=SYS_DAILY_TLT_CLOSE_OWNER_PREFIX,
    exit_before_close=lambda _owner: CLOSE_FAMILY_EXIT_BEFORE_CLOSE_MINUTES,
    mirror=True,
)

LANES: tuple[Lane, ...] = (SPY_LANE, TLT_LANE)


def lane_for_ticker(ticker: str, owner_id: str | None = None) -> Lane:
    """Resolve a lane by ticker, or by owner when only the portfolio is known."""
    wanted = (ticker or "").strip().upper()
    for lane in LANES:
        if lane.ticker == wanted:
            return lane
    if owner_id is not None:
        for lane in LANES:
            if owner_id.startswith(lane.owner_prefix):
                return lane
    raise ValueError(f"No daily session lane for ticker {ticker!r} / owner {owner_id!r}")


def _coerce_et(now_dt: datetime | None) -> datetime:
    if now_dt is None:
        return datetime.now(ET)
    return now_dt.replace(tzinfo=ET) if now_dt.tzinfo is None else now_dt.astimezone(ET)


def _stamp(now: datetime) -> str:
    """The instant the order acted, not the session edge it was scheduled for."""
    return now.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def leg_trade_id(portfolio_id: str, day: date | str, leg: str) -> str:
    """Deterministic trade id for one leg of one session.

    Idempotency by *identity*, not by "a SELL exists today": the morning's stale-leg
    settlement and the afternoon's exit share a date, so a date-keyed lookup mistakes
    one for the other. `leg` is "SELL", "COVER", "SETTLE-SELL" or "SETTLE-COVER".
    """
    day_str = day.isoformat() if isinstance(day, date) else str(day)[:10]
    return str(uuid5(NAMESPACE_URL, f"daily-session:{portfolio_id}:{day_str}:{leg}"))


def exit_minutes_before_close(lane: Lane, owner_id: str) -> int:
    return lane.exit_before_close(owner_id)


def entry_window(session: tuple[datetime, datetime]) -> tuple[datetime, datetime]:
    """`[open+1m, open+6m)` — 09:31 through 09:35 ET."""
    open_at, _ = session
    return (
        open_at + timedelta(minutes=ENTRY_AFTER_OPEN_MINUTES),
        open_at + timedelta(minutes=ENTRY_AFTER_OPEN_MINUTES + ENTRY_WINDOW_MINUTES),
    )


def exit_window(session: tuple[datetime, datetime], lane: Lane, owner_id: str) -> tuple[datetime, datetime]:
    """`[close-n, close]` for this owner's family; the close is a hard ceiling."""
    _, close_at = session
    return close_at - timedelta(minutes=exit_minutes_before_close(lane, owner_id)), close_at


async def _session_quote(lane: Lane) -> float:
    """A fresh provider quote, or 0.0. Never the cached / 24h-old fallback price."""
    from execution.market_data import MarketDataManager

    quote = await MarketDataManager().get_fresh_quote(lane.ticker)
    price = float(quote.price) if quote and getattr(quote, "price", None) else 0.0
    return price if price > 0 else 0.0


# the pending-exit sweep lives in `daily_session_reconcile`


# --------------------------------------------------------------------------- broker


async def _submit(client: Any, lane: Lane, trade_id: str, owner_id: str, signal: str, quantity: int) -> str:
    """Submit the one-share broker receipt; a failure is evidence, never a rollback."""
    if not lane.mirror:
        return "NO_MIRROR"
    try:
        from execution.alpaca_broker import AlpacaBroker

        result = await AlpacaBroker().submit_market_order(
            trade_id=trade_id,
            ticker=lane.ticker,
            quantity=quantity,
            signal=signal,
            agent_id=owner_id,
        )
        status = str(result.get("status") or "SUBMITTED") if isinstance(result, dict) else "SUBMITTED"
        # The broker already persisted the trade row; writing again here let a late
        # `already_claimed` (SUBMITTING) or a local exception overwrite a real verdict.
        return status
    except Exception as exc:
        logger.exception(f"[daily-session] broker submission failed for {owner_id} ({signal} {quantity})")
        client.table("trades").update({"alpaca_status": "ERROR", "alpaca_note": str(exc)[:500]}).eq(
            "id", trade_id
        ).execute()
        return "ERROR"


async def _cancel_open_orders(lane: Lane, owner_id: str) -> None:
    if not lane.mirror:
        return
    try:
        from execution.alpaca_broker import AlpacaBroker

        await AlpacaBroker().cancel_open_orders_for_agent(agent_id=owner_id, ticker=lane.ticker)
    except Exception:
        logger.exception(f"[daily-session] failed to cancel open orders for {owner_id}")


# ---------------------------------------------------------------------------- exit


async def _exit_one(
    lane: Lane,
    client: Any,
    portfolio: dict[str, Any],
    price: float,
    day: date,
    dry_run: bool,
    now: datetime,
) -> dict[str, Any] | None:
    """Close this portfolio's open leg, or finish a close an earlier tick started."""
    from execution.mirror_guard import require_session

    require_session(now)
    portfolio_id = str(portfolio["id"])
    owner_id = str(portfolio["owner_id"])

    if dry_run:
        # Before any branch: the recovery paths write too, and a rehearsal that clears a
        # position or books PnL is worse than no rehearsal at all.
        position = reads.position(client, portfolio_id, lane)
        if position is not None:
            return {"owner_id": owner_id, "signal": "SELL", "quantity": int(position["quantity"])}
        short_trade = reads.open_short(client, portfolio_id, lane)
        if short_trade is not None:
            return {"owner_id": owner_id, "signal": "COVER", "quantity": int(short_trade["quantity"])}
        orphan = reads.orphan_buy(client, portfolio_id, lane, day, include_today=True)
        if orphan is not None:
            return {"owner_id": owner_id, "signal": "SELL", "quantity": int(orphan["quantity"])}
        return None

    completed, unresolved = reconcile_pending(client, portfolio, lane, day)
    if unresolved:
        # The sweep could not decide where the balance should be. Clearing the position on
        # the strength of that row would drop the proceeds silently, so fail the tick.
        raise RuntimeError(f"unreconciled pending exit(s) for {owner_id}: {unresolved}")
    if completed:
        logger.info(f"[daily-session] reconciled {completed} pending exit(s) for {owner_id}")
    day_trades = reads.trades_for_session(client, portfolio_id, day)
    position = reads.position(client, portfolio_id, lane)
    sell_id = leg_trade_id(portfolio_id, day, "SELL")
    cover_id = leg_trade_id(portfolio_id, day, "COVER")

    if position is not None:
        already = reads.exit_already_recorded(client, portfolio_id, "BUY", "SELL")
        if already is not None:
            # Sold on an earlier session and the delete never ran: clear it, never re-sell.
            logger.warning(
                f"[daily-session] {owner_id} long was sold on {str(already['executed_at'])[:10]}; clearing it"
            )
            stamp_entry_pnl(
                client, portfolio_id, date.fromisoformat(str(already["executed_at"])[:10]), already.get("realized_pnl")
            )
            client.table("portfolio_positions").delete().eq("portfolio_id", portfolio_id).eq(
                "ticker", lane.ticker
            ).execute()
            if lane.mirror and already.get("alpaca_status") is None:
                # The deferred tick deliberately skipped the receipt; finishing the ledger
                # without it would book a sale the paper venue never made.
                await _submit(client, lane, str(already["id"]), owner_id, "SELL", int(already["quantity"]))
            return {
                "owner_id": owner_id,
                "signal": "SELL",
                "pnl": already.get("realized_pnl"),
                "recovered": True,
            }
        await _cancel_open_orders(lane, owner_id)
        entry_trade = next((t for t in day_trades if t.get("signal") == "BUY"), None)
        if entry_trade is None:
            entry_trade = reads.latest_trade(client, portfolio_id, "BUY")
        realized, trade_id, _ok = close_long(
            lane, client, portfolio, position, price, day, entry_trade, _stamp(now), trade_id=sell_id
        )
        await _submit(client, lane, trade_id, owner_id, "SELL", int(position["quantity"]))
        return {"owner_id": owner_id, "signal": "SELL", "shares": int(position["quantity"]), "pnl": realized}

    short_trade = reads.open_short(client, portfolio_id, lane)
    if short_trade is not None:
        realized, trade_id, _ok = close_short(
            lane, client, portfolio, short_trade, price, day, _stamp(now), trade_id=cover_id
        )
        await _submit(client, lane, trade_id, owner_id, "COVER", int(short_trade["quantity"]))
        return {"owner_id": owner_id, "signal": "COVER", "shares": int(short_trade["quantity"]), "pnl": realized}

    orphan = reads.orphan_buy(client, portfolio_id, lane, day, include_today=True)
    if orphan is None:
        return None
    realized, trade_id, ok = settle_orphan_buy(
        lane,
        client,
        portfolio,
        orphan,
        price,
        _stamp(now),
        leg_trade_id(portfolio_id, str(orphan["executed_at"])[:10], "SELL"),
        day,
    )
    if not ok:
        return {"owner_id": owner_id, "signal": "SELL", "deferred": True}
    await _submit(client, lane, trade_id, owner_id, "SELL", int(orphan["quantity"]))
    return {"owner_id": owner_id, "signal": "SELL", "shares": int(orphan["quantity"]), "pnl": realized}


async def execute_daily_session_exit(
    now_et: datetime | None = None,
    dry_run: bool = False,
    lane: Lane = SPY_LANE,
) -> dict[str, Any]:
    """Close every open leg in `lane` at its family's exit minute, never after the bell.

    Not filtered by the allowlist: a model dropped from it — or a portfolio archived —
    must still be able to give its shares back, otherwise the leg has no automated path
    out. Only portfolios with an open leg do anything.
    """
    from execution.mirror_guard import require_session

    now = _coerce_et(now_et)
    require_session(now)
    day = now.date()
    session = session_bounds(day)
    if session is None:
        return {"status": "skipped", "reason": f"Not a US trading day: {day.isoformat()}", "exits": []}
    _, close_at = session
    if now > close_at:
        return {"status": "skipped", "reason": "After the session close", "exits": []}

    client = get_db_client()
    portfolios = (
        client.table("portfolios")
        .select("id, owner_id, cash_balance")
        .like("owner_id", f"{lane.owner_prefix}%")
        .execute()
    ).data or []

    exits: list[dict[str, Any]] = []
    failures = 0
    price = 0.0
    for portfolio in portfolios:
        owner_id = str(portfolio.get("owner_id") or "")
        window_start, _ = exit_window(session, lane, owner_id)
        if now < window_start:
            continue
        try:
            if price <= 0:
                price = await _session_quote(lane)
                if price <= 0:
                    logger.warning(f"[daily-session] no fresh {lane.ticker} quote for the {day} exit")
                    return {"status": "skipped", "reason": f"No {lane.ticker} price", "exits": exits}
            exit_row = await _exit_one(lane, client, portfolio, price, day, dry_run, now)
        except Exception:
            logger.exception(f"[daily-session] exit failed for {owner_id} on {day}; continuing with the rest")
            failures += 1
            continue
        if exit_row is not None:
            exits.append(exit_row)

    if failures:
        # Any portfolio that needed a close and raised leaves a leg open, so neither the
        # all-failed nor the partial case may report success: the loop turns this into a
        # loop error, which is the only place an operator would see it.
        return {
            "status": "error",
            "reason": f"{failures} portfolio(s) failed to close ({len(exits)} closed)",
            "exits": exits,
        }
    return {"status": "success", "exits": exits, "failures": 0}


# --------------------------------------------------------------------------- entry


async def _settle_stale_leg(
    lane: Lane,
    client: Any,
    portfolio: dict[str, Any],
    price: float,
    today: date,
    stamp: str,
) -> bool:
    """Close a leg left open by an earlier session, before sizing a new one.

    Only earlier sessions: a leg opened today is meant to run to the close, and selling it
    at the entry quote would book a round trip nobody asked for. Without this, a missed exit
    is unrecoverable — the cash is already spent, so the next entry sizes zero shares and
    the portfolio silently stops trading while the stranded leg stays on the book.
    """
    portfolio_id = str(portfolio["id"])
    _completed, unresolved = reconcile_pending(client, portfolio, lane, today)
    if unresolved:
        raise RuntimeError(f"unreconciled pending exit(s) for {portfolio['owner_id']}: {unresolved}")
    position = reads.position(client, portfolio_id, lane)
    if position is not None:
        entry_trade = reads.latest_trade(client, portfolio_id, "BUY")
        if entry_trade is not None and str(entry_trade["executed_at"])[:10] >= today.isoformat():
            return False
        already = reads.exit_already_recorded(client, portfolio_id, "BUY", "SELL")
        if already is not None:
            logger.warning(
                f"[daily-session] {portfolio['owner_id']} long was already sold on "
                f"{str(already['executed_at'])[:10]}; clearing the stale position row only"
            )
            stamp_entry_pnl(
                client,
                portfolio_id,
                date.fromisoformat(str(already["executed_at"])[:10]),
                already.get("realized_pnl"),
            )
            client.table("portfolio_positions").delete().eq("portfolio_id", portfolio_id).eq(
                "ticker", lane.ticker
            ).execute()
            if lane.mirror and already.get("alpaca_status") is None:
                # A row written before the atomic close could have been booked without its
                # receipt; finishing the ledger alone would leave the venue long.
                await _submit(
                    client, lane, str(already["id"]), str(portfolio["owner_id"]), "SELL", int(already["quantity"])
                )
            return True
        logger.warning(f"[daily-session] settling a stale long for {portfolio['owner_id']} at {price:.2f}")
        qty = int(position["quantity"])
        realized, trade_id, _ok = close_long(
            lane,
            client,
            portfolio,
            position,
            price,
            today,
            entry_trade,
            stamp,
            trade_id=leg_trade_id(portfolio_id, today, "SETTLE-SELL"),
            reasoning=f"Stale long settlement ({today})",
        )
        await _submit(client, lane, trade_id, str(portfolio["owner_id"]), "SELL", qty)
        logger.warning(f"[daily-session] stale long settled: {qty} @ {price:.2f} (pnl {realized:.2f})")
        return True

    short_trade = reads.open_short(client, portfolio_id, lane)
    if short_trade is not None:
        if str(short_trade["executed_at"])[:10] >= today.isoformat():
            return False
        settle_id = leg_trade_id(portfolio_id, today, "SETTLE-COVER")
        logger.warning(f"[daily-session] settling a stale short for {portfolio['owner_id']} at {price:.2f}")
        close_short(lane, client, portfolio, short_trade, price, today, stamp, trade_id=settle_id)
        await _submit(client, lane, settle_id, str(portfolio["owner_id"]), "COVER", int(short_trade["quantity"]))
        return True

    orphan = reads.orphan_buy(client, portfolio_id, lane, today)
    if orphan is None:
        return False
    _realized, trade_id, ok = settle_orphan_buy(
        lane,
        client,
        portfolio,
        orphan,
        price,
        stamp,
        leg_trade_id(portfolio_id, str(orphan["executed_at"])[:10], "SELL"),
        today,
    )
    if not ok:
        # The cost basis is unknown, so opening a new position would trade over a leg whose
        # ownership nobody can prove. Stop the entry for this portfolio.
        raise DeferredLeg(f"orphan settlement for {portfolio['owner_id']} was refused")
    await _submit(client, lane, trade_id, str(portfolio["owner_id"]), "SELL", int(orphan["quantity"]))
    return True


async def _complete_entry(
    lane: Lane,
    client: Any,
    portfolio: dict[str, Any],
    entry: dict[str, Any],
) -> bool:
    """Finish an entry whose cash write or position upsert never ran.

    The BUY row records the balance the debit should produce. If the portfolio is still
    above it, the debit did not land: set it and make sure the position exists. Without
    this the signal-keyed dedupe reports success and the portfolio sits flat all session.
    """
    recorded = parse_entry_marker(ledger_marker(entry))
    if recorded is None:
        return False
    # Read the balance, don't trust the object: it was loaded before this tick's writes.
    fresh = await reads.portfolio_row(client, str(portfolio["owner_id"])) or portfolio
    portfolio["cash_balance"] = fresh.get("cash_balance")
    cash_now = float(fresh.get("cash_balance") or 0.0)
    notional = int(entry["quantity"]) * float(entry["price"])
    # Only the exact post-entry *and pre-debit* figure proves the debit never ran. Any other
    # surplus is somebody else's money (a reconciled exit earlier in this same tick) and
    # re-debiting it would take cash the portfolio still owns.
    if abs(cash_now - (recorded + notional)) > 0.01:
        return False
    logger.warning(f"[daily-session] completing an interrupted entry for {portfolio['owner_id']}")
    set_cash_only(client, portfolio, recorded)
    portfolio["cash_balance"] = recorded
    if reads.position(client, str(portfolio["id"]), lane) is None and entry.get("signal") == "BUY":
        client.table("portfolio_positions").upsert(
            {
                "portfolio_id": str(portfolio["id"]),
                "ticker": lane.ticker,
                "quantity": int(entry["quantity"]),
                "average_cost_basis": float(entry["price"]),
                "last_updated_at": datetime.now(UTC).isoformat(),
            },
            on_conflict="portfolio_id,ticker",
        ).execute()
    return True


async def _enter_one(
    lane: Lane,
    client: Any,
    owner_id: str,
    direction: str,
    price: float,
    day: date,
    dry_run: bool,
    now: datetime,
    skip_settle: bool = False,
    reasoning: str | None = None,
) -> dict[str, Any] | None:
    from execution.mirror_guard import require_session

    require_session(now)
    if dry_run:
        portfolio = await reads.portfolio_row(client, owner_id)
        if portfolio is None:
            logger.info(f"[daily-session] dry run: {owner_id} has no portfolio row yet")
            return None
    else:
        loaded = await get_or_create_system_portfolio(owner_id)
        if not loaded.id:
            logger.warning(f"[daily-session] no portfolio row for {owner_id}")
            return None
        portfolio = {"id": str(loaded.id), "owner_id": owner_id, "cash_balance": loaded.cash_balance}

    signal = "BUY" if direction == "UP" else "SHORT"
    existing = reads.entry_for_day(client, str(portfolio["id"]), day, signal)
    if existing is not None:
        # Keyed on the entry leg, not "any trade today": the morning's stale-leg settlement
        # is stamped today too, and would otherwise block the entry it was clearing for.
        if not dry_run and await _complete_entry(lane, client, portfolio, existing):
            return {"owner_id": owner_id, "signal": signal, "recovered": True}
        logger.info(f"[daily-session] {owner_id} already has a {day} {signal}; not entering twice.")
        return None

    if not dry_run:
        if not skip_settle:
            await _settle_stale_leg(lane, client, portfolio, price, day, _stamp(now))
        # The row, not the object: a settlement in this tick (or the sweep before it) has
        # already moved the cash, and an object loaded earlier still holds the old figure.
        portfolio = await reads.portfolio_row(client, owner_id) or portfolio

    cash = float(portfolio.get("cash_balance") or 0.0)
    shares = int(cash // price) if price > 0 else 0
    if shares <= 0:
        logger.info(f"[daily-session] insufficient cash (${cash:.2f}) for {owner_id} at ${price:.2f}")
        return None

    # Deterministic id: the primary key is the claim, so a second writer (a manual
    # `daily-trade` dispatch racing the daemon inside the window) fails the insert
    # instead of both passing a read-then-insert check and buying twice.
    trade_id = leg_trade_id(portfolio["id"], day, signal)

    if dry_run:
        return {"owner_id": owner_id, "signal": signal, "shares": shares, "price": price, "dry_run": True}

    # One transaction: trade row, cash debit, position. The broker receipt follows and is
    # evidence about the venue, not part of the book.
    open_leg(lane, client, portfolio, signal, shares, price, _stamp(now), trade_id, day, reasoning, "daily_prediction")

    # Both directions submit at the open: a DOWN leg is a SHORT receipt on the secondary
    # account, which is the whole point of splitting the receipt book by side. Passing
    # `signal` (already BUY or SHORT above) keeps the row and the order in agreement.
    status = await _submit(client, lane, trade_id, owner_id, signal, shares)
    return {"owner_id": owner_id, "signal": signal, "shares": shares, "price": price, "alpaca_status": status}


async def _settle_lane_only(
    lane: Lane, client: Any, now: datetime, handled: set[str] | None = None, blocked: set[str] | None = None
) -> int:
    """Settle stale legs before anything is entered, whether or not today has a signal.

    Runs for every lane portfolio rather than only those with a prediction: a model whose
    forecast was gated or withdrawn is exactly the one whose previous leg would otherwise
    stay open, and gating the sweep on "the lane has zero predictions" misses it whenever a
    neighbour is still predicting. Returns the number of portfolios that failed, so the tick
    cannot report success while a leg is stuck.
    """
    portfolios = (
        client.table("portfolios")
        .select("id, owner_id, cash_balance")
        .like("owner_id", f"{lane.owner_prefix}%")
        .execute()
    ).data or []
    price = 0.0
    failures = 0
    for portfolio in portfolios:
        owner_id = str(portfolio.get("owner_id") or "")
        try:
            if price <= 0:
                price = await _session_quote(lane)
                if price <= 0:
                    return failures
            await _settle_stale_leg(lane, client, portfolio, price, now.date(), _stamp(now))
            if handled is not None:
                handled.add(owner_id)
        except Exception:
            logger.exception(f"[daily-session] stale-leg settlement failed for {owner_id}")
            if blocked is not None:
                blocked.add(owner_id)  # refused: do not trade over it
            failures += 1
    return failures


async def execute_daily_session_entry(
    now_et: datetime | None = None,
    dry_run: bool = False,
    lane: Lane = SPY_LANE,
) -> dict[str, Any]:
    """Enter every allowed `lane` portfolio once, at 09:31 ET."""
    from execution.mirror_guard import require_session

    now = _coerce_et(now_et)
    require_session(now)
    day = now.date()
    session = session_bounds(day)
    if session is None:
        return {"status": "skipped", "reason": f"Not a US trading day: {day.isoformat()}", "entries": []}

    window_start, window_end = entry_window(session)
    if not window_start <= now < window_end:
        return {
            "status": "skipped",
            "reason": f"Outside the {window_start:%H:%M}-{window_end:%H:%M} ET entry window",
            "entries": [],
        }

    client = get_db_client()
    handled: set[str] = set()
    blocked: set[str] = set()
    sweep_failures = 0 if dry_run else await _settle_lane_only(lane, client, now, handled, blocked)

    predictions = (
        client.table("daily_predictions")
        .select("model_name, predicted_direction, expected_return_pct, rationale")
        .eq("target_date", day.isoformat())
        .eq("ticker", lane.ticker)
        .execute()
    ).data or []
    if not predictions:
        if sweep_failures:
            return {
                "status": "error",
                "reason": f"{sweep_failures} portfolio(s) failed to settle",
                "entries": [],
            }
        return {"status": "skipped", "reason": f"No daily {lane.ticker} predictions", "entries": []}

    price = await _session_quote(lane)
    if price <= 0:
        logger.warning(f"[daily-session] no fresh {lane.ticker} quote for the {day} entry")
        return {"status": "skipped", "reason": f"No {lane.ticker} price", "entries": []}

    entries: list[dict[str, Any]] = []
    failures = sweep_failures
    for pred in predictions:
        model_name = str(pred.get("model_name") or "").strip()
        if lane.allowed_model is not None and not lane.allowed_model(model_name):
            continue
        direction = str(pred.get("predicted_direction") or "").strip().upper()
        if direction not in ("UP", "DOWN"):
            logger.info(f"[daily-session] {lane.key} {model_name} predicted {direction or 'nothing'}; no entry.")
            continue
        for owner_id in lane.owners(model_name, pred.get("expected_return_pct")):
            if owner_id in blocked:
                continue
            try:
                entry = await _enter_one(
                    lane,
                    client,
                    owner_id,
                    direction,
                    price,
                    day,
                    dry_run,
                    now,
                    skip_settle=owner_id in handled,
                    reasoning=pred.get("rationale"),
                )
            except Exception:
                logger.exception(f"[daily-session] entry failed for {owner_id} on {day}; continuing")
                failures += 1
                continue
            if entry is not None:
                entries.append(entry)

    if failures:
        # A lane where every model raised must not report a healthy tick; the runner only
        # sees this status.
        return {
            "status": "error",
            "reason": f"{failures} portfolio(s) failed to enter or settle ({len(entries)} entered)",
            "entries": entries,
        }
    return {"status": "success", "entries": entries}


def merge_session_outcomes(outcomes: list[dict[str, Any]]) -> dict[str, Any]:
    """One verdict for a tick across lanes.

    A lane that wants to trade and cannot must not be hidden by its neighbour: "success"
    requires every lane to have succeeded or to have had nothing to do. Anything else is
    `partial`, which the runner records as a loop warning rather than a healthy tick.
    """
    errors = [o for o in outcomes if o.get("status") == "error"]
    if errors:
        return {"status": "error", "reason": "; ".join(str(o.get("reason") or "error") for o in errors)}

    stuck = [
        o for o in outcomes if o.get("status") != "success" and not str(o.get("reason") or "").startswith(BENIGN_SKIPS)
    ]
    if stuck:
        return {"status": "partial", "reason": "; ".join(str(o.get("reason") or "skipped") for o in stuck)}

    if any(o.get("status") == "success" for o in outcomes):
        return {"status": "success"}
    return {"status": "skipped", "reason": "; ".join(str(o.get("reason") or "") for o in outcomes)}


__all__ = [
    "ENTRY_AFTER_OPEN_MINUTES",
    "ENTRY_WINDOW_MINUTES",
    "LANES",
    "SPY_LANE",
    "TLT_LANE",
    "Lane",
    "entry_window",
    "execute_daily_session_entry",
    "execute_daily_session_exit",
    "exit_minutes_before_close",
    "exit_window",
    "lane_for_ticker",
    "leg_trade_id",
    "merge_session_outcomes",
]
