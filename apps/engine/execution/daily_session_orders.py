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

Money-moving writes live in `daily_session_ledger`: the ordering rules and the credit
marker that makes an interrupted close recoverable are documented there.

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
    resolve_daily_spy_owners,
)
from core.db import get_supabase_client
from execution.daily_session_ledger import (
    already_credited,
    close_long,
    close_short,
    credit_and_report,
    mark_credited,
    settle_orphan_buy,
)
from execution.daily_trading import get_or_create_system_portfolio
from trading.market_calendar import session_bounds

ET = ZoneInfo("America/New_York")

ENTRY_AFTER_OPEN_MINUTES = 1
ENTRY_WINDOW_MINUTES = 5
EXIT_BEFORE_CLOSE_MINUTES = 3
CLOSE_FAMILY_EXIT_BEFORE_CLOSE_MINUTES = 10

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
        return [f"{self.owner_prefix}{model_name}"]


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
    mirror=False,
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


# --------------------------------------------------------------------------- reads


def _trades_for_session(client: Any, portfolio_id: str, day: date) -> list[dict[str, Any]]:
    res = (
        client.table("trades")
        .select("id, signal, quantity, price, executed_at, realized_pnl, alpaca_status, reasoning")
        .eq("portfolio_id", str(portfolio_id))
        .gte("executed_at", f"{day.isoformat()}T00:00:00Z")
        .lte("executed_at", f"{day.isoformat()}T23:59:59Z")
        .execute()
    )
    return res.data or []


def _position(client: Any, portfolio_id: str, lane: Lane) -> dict[str, Any] | None:
    rows = (
        client.table("portfolio_positions")
        .select("id, quantity, average_cost_basis")
        .eq("portfolio_id", str(portfolio_id))
        .eq("ticker", lane.ticker)
        .execute()
    ).data or []
    if rows and int(rows[0]["quantity"]) > 0:
        return rows[0]
    return None


def _latest_trade(client: Any, portfolio_id: str, signal: str) -> dict[str, Any] | None:
    rows = (
        client.table("trades")
        .select("id, signal, quantity, price, executed_at, realized_pnl, reasoning")
        .eq("portfolio_id", str(portfolio_id))
        .eq("signal", signal)
        .execute()
    ).data or []
    if not rows:
        return None
    return max(rows, key=lambda r: str(r["executed_at"]))


def _exit_already_recorded(
    client: Any, portfolio_id: str, entry_signal: str, exit_signal: str
) -> dict[str, Any] | None:
    """The newest exit is newer than the newest entry: this leg is sold, the row is stale.

    Catches a crash that left "SELL written, cash not credited" across a *day* boundary,
    which a date-keyed id cannot see — otherwise the next morning re-sells the position and
    books two exits against one entry.
    """
    entry = _latest_trade(client, portfolio_id, entry_signal)
    exit_row = _latest_trade(client, portfolio_id, exit_signal)
    if entry is None or exit_row is None:
        return None
    return exit_row if str(exit_row["executed_at"]) > str(entry["executed_at"]) else None


def _open_short(client: Any, portfolio_id: str, lane: Lane) -> dict[str, Any] | None:
    """The oldest uncovered short.

    Ordered, because more than one can be open: a session with no directional prediction
    never settles the previous leg, and a crash mid-cover leaves its entry unstamped.
    Covering whichever row the database happened to return first books the wrong entry
    price and leaves the intended leg open for another day.
    """
    rows = (
        client.table("trades")
        .select("id, signal, quantity, price, executed_at, realized_pnl")
        .eq("portfolio_id", str(portfolio_id))
        .eq("ticker", lane.ticker)
        .eq("signal", "SHORT")
        .is_("realized_pnl", "null")
        .order("executed_at", desc=False)
        .limit(1)
        .execute()
    ).data or []
    return rows[0] if rows else None


def _orphan_buy(client: Any, portfolio_id: str, lane: Lane) -> dict[str, Any] | None:
    """A BUY with no position row and no exit: invisible to every other close path.

    The retired pre-market lane wrote exactly this shape (trade row, no cash debit, no
    position) and so does a crash between the lane's insert and its position upsert. If
    nothing settles it, the portfolio silently keeps a leg on the book forever.
    """
    if _position(client, portfolio_id, lane) is not None:
        return None
    buy = _latest_trade(client, portfolio_id, "BUY")
    if buy is None:
        return None
    sell = _latest_trade(client, portfolio_id, "SELL")
    if sell is not None and str(sell["executed_at"]) >= str(buy["executed_at"]):
        return None
    return buy


def _covers_for(client: Any, portfolio_id: str, short_trade: dict[str, Any]) -> list[dict[str, Any]]:
    rows = (
        client.table("trades")
        .select("id, quantity, price, realized_pnl, executed_at, reasoning")
        .eq("portfolio_id", str(portfolio_id))
        .eq("signal", "COVER")
        .gte("executed_at", short_trade["executed_at"])
        .execute()
    ).data or []
    return rows


async def _portfolio_row(client: Any, owner_id: str) -> dict[str, Any] | None:
    rows = client.table("portfolios").select("id, owner_id, cash_balance").eq("owner_id", owner_id).limit(1).execute()
    return (rows.data or [None])[0]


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
        return str(result.get("status") or "SUBMITTED")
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


def _finish_credited_exit(client: Any, portfolio_id: str, lane: Lane) -> None:
    """The sale is booked and paid for; only the position row is left over."""
    client.table("portfolio_positions").delete().eq("portfolio_id", portfolio_id).eq("ticker", lane.ticker).execute()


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
    portfolio_id = str(portfolio["id"])
    owner_id = str(portfolio["owner_id"])
    day_trades = _trades_for_session(client, portfolio_id, day)
    position = _position(client, portfolio_id, lane)
    sell_id = leg_trade_id(portfolio_id, day, "SELL")
    cover_id = leg_trade_id(portfolio_id, day, "COVER")

    if dry_run:
        # Before any branch: the recovery paths write too, and a rehearsal that clears a
        # position or books PnL is worse than no rehearsal at all.
        if position is not None:
            return {"owner_id": owner_id, "signal": "SELL", "quantity": int(position["quantity"])}
        short_trade = _open_short(client, portfolio_id, lane)
        if short_trade is not None:
            return {"owner_id": owner_id, "signal": "COVER", "quantity": int(short_trade["quantity"])}
        orphan = _orphan_buy(client, portfolio_id, lane)
        if orphan is not None:
            return {"owner_id": owner_id, "signal": "SELL", "quantity": int(orphan["quantity"])}
        return None

    if position is not None:
        sell = next((t for t in day_trades if t.get("id") == sell_id), None)
        if sell is not None:
            # This session's own sale landed but the position was never cleared. Whether the
            # cash landed is not guessable from that state alone — the marker says it.
            logger.warning(f"[daily-session] finishing an interrupted exit for {owner_id} on {day}")
            if not already_credited(sell):
                credit_and_report(client, portfolio, int(sell["quantity"]) * float(sell["price"]), day)
                mark_credited(client, sell_id)
            _finish_credited_exit(client, portfolio_id, lane)
            return {
                "owner_id": owner_id,
                "signal": "SELL",
                "shares": int(sell["quantity"]),
                "pnl": sell.get("realized_pnl"),
                "recovered": True,
            }
        await _cancel_open_orders(lane, owner_id)
        entry_trade = next((t for t in day_trades if t.get("signal") == "BUY"), None)
        realized, trade_id = close_long(
            lane, client, portfolio, position, price, day, entry_trade, _stamp(now), trade_id=sell_id
        )
        await _submit(client, lane, trade_id, owner_id, "SELL", int(position["quantity"]))
        return {"owner_id": owner_id, "signal": "SELL", "shares": int(position["quantity"]), "pnl": realized}

    short_trade = _open_short(client, portfolio_id, lane)
    if short_trade is not None:
        cover = next((t for t in _covers_for(client, portfolio_id, short_trade) if t.get("id") == cover_id), None)
        if cover is not None:
            if short_trade.get("realized_pnl") is None:
                logger.warning(f"[daily-session] finishing an interrupted cover for {owner_id} on {day}")
                client.table("trades").update({"realized_pnl": cover["realized_pnl"]}).eq(
                    "id", short_trade["id"]
                ).execute()
                if not already_credited(cover):
                    credit_and_report(client, portfolio, float(cover["realized_pnl"] or 0.0), day)
                    mark_credited(client, cover_id)
                return {
                    "owner_id": owner_id,
                    "signal": "COVER",
                    "shares": int(short_trade["quantity"]),
                    "pnl": cover.get("realized_pnl"),
                    "recovered": True,
                }
            return None

        realized, _trade_id = close_short(
            lane, client, portfolio, short_trade, price, day, _stamp(now), trade_id=cover_id
        )
        return {"owner_id": owner_id, "signal": "COVER", "shares": int(short_trade["quantity"]), "pnl": realized}

    orphan = _orphan_buy(client, portfolio_id, lane)
    if orphan is None:
        return None
    orphan_id = leg_trade_id(portfolio_id, str(orphan["executed_at"])[:10], "SELL")
    realized = settle_orphan_buy(lane, client, portfolio, orphan, price, _stamp(now), orphan_id)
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
    now = _coerce_et(now_et)
    day = now.date()
    session = session_bounds(day)
    if session is None:
        return {"status": "skipped", "reason": f"Not a US trading day: {day.isoformat()}", "exits": []}
    _, close_at = session
    if now > close_at:
        return {"status": "skipped", "reason": "After the session close", "exits": []}

    client = get_supabase_client()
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

    Without this, a missed exit is unrecoverable: the long's cash is already spent, so
    the next entry sizes zero shares and the portfolio silently stops trading while one
    stranded leg stays on the book. The settlement is stamped with the instant it ran, not
    a session edge, because it is not a scheduled execution — and it emits the same broker
    receipt as a normal exit, or the ledger closes while the paper account stays long.
    """
    portfolio_id = str(portfolio["id"])
    position = _position(client, portfolio_id, lane)
    if position is not None:
        already = _exit_already_recorded(client, portfolio_id, "BUY", "SELL")
        if already is not None:
            logger.warning(
                f"[daily-session] {portfolio['owner_id']} long was already sold on "
                f"{str(already['executed_at'])[:10]}; clearing the stale position row only"
            )
            if not already_credited(already):
                credit_and_report(client, portfolio, int(already["quantity"]) * float(already["price"]), today)
                mark_credited(client, already["id"])
            _finish_credited_exit(client, portfolio_id, lane)
            return True
        logger.warning(f"[daily-session] settling a stale long for {portfolio['owner_id']} at {price:.2f}")
        qty = int(position["quantity"])
        realized, trade_id = close_long(
            lane,
            client,
            portfolio,
            position,
            price,
            today,
            None,
            stamp,
            trade_id=leg_trade_id(portfolio_id, today, "SETTLE-SELL"),
        )
        await _submit(client, lane, trade_id, str(portfolio["owner_id"]), "SELL", qty)
        logger.warning(f"[daily-session] stale long settled: {qty} @ {price:.2f} (pnl {realized:.2f})")
        return True

    short_trade = _open_short(client, portfolio_id, lane)
    if short_trade is not None and str(short_trade["executed_at"])[:10] < today.isoformat():
        settle_id = leg_trade_id(portfolio_id, today, "SETTLE-COVER")
        existing = _exit_already_recorded(client, portfolio_id, "SHORT", "COVER")
        if existing is None:
            existing = next(
                (c for c in _covers_for(client, portfolio_id, short_trade) if c.get("id") == settle_id), None
            )
        if existing is not None:
            # The cover landed last time and the entry row was never stamped: finish, don't re-cover.
            if short_trade.get("realized_pnl") is None:
                client.table("trades").update({"realized_pnl": existing["realized_pnl"]}).eq(
                    "id", short_trade["id"]
                ).execute()
                if not already_credited(existing):
                    credit_and_report(client, portfolio, float(existing["realized_pnl"] or 0.0), today)
                    mark_credited(client, existing["id"])
            return True

        logger.warning(f"[daily-session] settling a stale short for {portfolio['owner_id']} at {price:.2f}")
        close_short(lane, client, portfolio, short_trade, price, today, stamp, trade_id=settle_id)
        return True

    orphan = _orphan_buy(client, portfolio_id, lane)
    if orphan is None:
        return False
    orphan_id = leg_trade_id(portfolio_id, str(orphan["executed_at"])[:10], "SELL")
    settle_orphan_buy(lane, client, portfolio, orphan, price, stamp, orphan_id)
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
) -> dict[str, Any] | None:
    if dry_run:
        portfolio = await _portfolio_row(client, owner_id)
        if portfolio is None:
            logger.info(f"[daily-session] dry run: {owner_id} has no portfolio row yet")
            return None
    else:
        loaded = await get_or_create_system_portfolio(owner_id)
        if not loaded.id:
            logger.warning(f"[daily-session] no portfolio row for {owner_id}")
            return None
        portfolio = {"id": str(loaded.id), "owner_id": owner_id, "cash_balance": loaded.cash_balance}

    if _trades_for_session(client, str(portfolio["id"]), day):
        logger.info(f"[daily-session] {owner_id} already has a {day} trade; not entering twice.")
        return None

    if not dry_run:
        await _settle_stale_leg(lane, client, portfolio, price, day, _stamp(now))
        portfolio = await _portfolio_row(client, owner_id) or portfolio

    cash = float(portfolio.get("cash_balance") or 0.0)
    shares = int(cash // price) if price > 0 else 0
    if shares <= 0:
        logger.info(f"[daily-session] insufficient cash (${cash:.2f}) for {owner_id} at ${price:.2f}")
        return None

    signal = "BUY" if direction == "UP" else "SHORT"
    # Deterministic id: the primary key is the claim, so a second writer (a manual
    # `daily-trade` dispatch racing the daemon inside the window) fails the insert
    # instead of both passing a read-then-insert check and buying twice.
    trade_id = leg_trade_id(portfolio["id"], day, signal)
    payload: dict[str, Any] = {
        "id": trade_id,
        "portfolio_id": str(portfolio["id"]),
        "ticker": lane.ticker,
        "signal": signal,
        "quantity": shares,
        "price": price,
        "total_cost": shares * price,
        "executed_at": _stamp(now),
    }
    if direction != "UP" or not lane.mirror:
        # Virtual short legs are never sent to the broker; the flag keeps sync/repair off them.
        payload["alpaca_status"] = "NO_MIRROR"

    if dry_run:
        return {"owner_id": owner_id, "signal": signal, "shares": shares, "price": price, "dry_run": True}

    client.table("trades").insert(payload).execute()

    if direction != "UP":
        return {"owner_id": owner_id, "signal": signal, "shares": shares, "price": price}

    # Cash moves before the position row exists: if the upsert fails, the ledger shows a
    # paid-for leg with no position, which `_orphan_buy` can settle. The reverse order
    # would show a position the portfolio never paid for, and the exit would credit the
    # full proceeds onto an undebited balance.
    remaining = max(0.0, cash - shares * price)
    client.table("portfolios").update(
        {"cash_balance": remaining, "total_equity": cash, "last_updated_at": datetime.now(UTC).isoformat()}
    ).eq("id", str(portfolio["id"])).execute()
    client.table("portfolio_positions").upsert(
        {
            "portfolio_id": str(portfolio["id"]),
            "ticker": lane.ticker,
            "quantity": shares,
            "average_cost_basis": price,
            "last_updated_at": datetime.now(UTC).isoformat(),
        },
        on_conflict="portfolio_id,ticker",
    ).execute()

    status = await _submit(client, lane, trade_id, owner_id, "BUY", shares)
    return {"owner_id": owner_id, "signal": signal, "shares": shares, "price": price, "alpaca_status": status}


async def execute_daily_session_entry(
    now_et: datetime | None = None,
    dry_run: bool = False,
    lane: Lane = SPY_LANE,
) -> dict[str, Any]:
    """Enter every allowed `lane` portfolio once, at 09:31 ET."""
    now = _coerce_et(now_et)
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

    client = get_supabase_client()
    predictions = (
        client.table("daily_predictions")
        .select("model_name, predicted_direction, expected_return_pct")
        .eq("target_date", day.isoformat())
        .eq("ticker", lane.ticker)
        .execute()
    ).data or []
    if not predictions:
        # Settlement still runs: a portfolio whose prediction was withdrawn or gated must
        # not keep yesterday's leg open just because today has nothing to trade.
        await _settle_lane_only(lane, client, now)
        return {"status": "skipped", "reason": f"No daily {lane.ticker} predictions", "entries": []}

    price = await _session_quote(lane)
    if price <= 0:
        logger.warning(f"[daily-session] no fresh {lane.ticker} quote for the {day} entry")
        return {"status": "skipped", "reason": f"No {lane.ticker} price", "entries": []}

    entries: list[dict[str, Any]] = []
    for pred in predictions:
        model_name = str(pred.get("model_name") or "").strip()
        if lane.allowed_model is not None and not lane.allowed_model(model_name):
            continue
        direction = str(pred.get("predicted_direction") or "").strip().upper()
        if direction not in ("UP", "DOWN"):
            logger.info(f"[daily-session] {lane.key} {model_name} predicted {direction or 'nothing'}; no entry.")
            continue
        for owner_id in lane.owners(model_name, pred.get("expected_return_pct")):
            try:
                entry = await _enter_one(lane, client, owner_id, direction, price, day, dry_run, now)
            except Exception:
                logger.exception(f"[daily-session] entry failed for {owner_id} on {day}; continuing")
                continue
            if entry is not None:
                entries.append(entry)

    return {"status": "success", "entries": entries}


async def _settle_lane_only(lane: Lane, client: Any, now: datetime) -> None:
    """Settle stale legs when there is nothing to enter, so a flat day is not a stuck day."""
    portfolios = (
        client.table("portfolios")
        .select("id, owner_id, cash_balance")
        .like("owner_id", f"{lane.owner_prefix}%")
        .execute()
    ).data or []
    price = 0.0
    for portfolio in portfolios:
        try:
            if price <= 0:
                price = await _session_quote(lane)
                if price <= 0:
                    return
            await _settle_stale_leg(lane, client, portfolio, price, now.date(), _stamp(now))
        except Exception:
            logger.exception(f"[daily-session] stale-leg settlement failed for {portfolio.get('owner_id')}")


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
