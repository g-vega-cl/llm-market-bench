"""Close the receipt book: one order per non-zero venue position, per account.

Extracted from `attestation.py` for the file-size ceiling. The lazy import inside
`flatten_receipts` is deliberate: attestation re-exports this function, so a module-level
import back into attestation would be circular.
"""

from __future__ import annotations

import asyncio
import re
from datetime import UTC, datetime, timedelta
from typing import Any

from core.config import logger
from core.db import get_db_client
from core.time_utils import EASTERN_TZ
from execution.alpaca_broker import AlpacaBroker
from execution.picks_close import is_trading_stamp
from execution.picks_legs import PICKS_EXIT_ET, picks_model_tracks, picks_owner_id
from execution.receipt_book import write_row as _write_attestation_row
from execution.venue_side import PRIMARY, venue_side

FLATTEN_PREFIX = "flatten"
FLATTEN_MAX_ATTEMPTS = 3
FLATTEN_MAX_ROUNDS = 3
# Stop this many seconds before the bell: a market order that arrives after it is
# accepted and fills at the next open (2026-12-14: 31 buys queued overnight). Sized for
# one REST round-trip after the last clock check, not just a tick boundary.
FLATTEN_CLOSE_MARGIN_SECONDS = 5
# A receipt book status that cannot have a live order behind it. SUBMITTED is absent on
# purpose: the book's copy of a submitted receipt lags the venue's fill by the sync
# cadence, so a submitted order is settled by the venue's open-orders read instead.
_SETTLED_RECEIPT_STATUSES = frozenset(
    {"FILLED", "REJECTED", "CANCELED", "EXPIRED", "ABANDONED", "SUPERSEDED", "DUPLICATE", "DISABLED"}
)
_FLATTEN_CID = re.compile(r"^flatten__.+__\d{8}__[AB]__\d+$")


async def flatten_receipts(  # noqa: C901 - per-account, per-symbol recovery; each branch fails closed
    *,
    broker: Any = None,
    sb: Any = None,
    now_utc: datetime | None = None,
    max_attempts: int = FLATTEN_MAX_ATTEMPTS,
    close_et: datetime | None = None,
    clock: Any = None,
) -> list[dict[str, Any]]:
    """Return every non-zero venue position to flat, both accounts in parallel.

    A flatten must send the opposite side to close, so it is the one order that can
    recreate the wash-trade condition. Three things keep it safe: it runs only after
    the last exit family (``[close-150s, close)``), it skips a symbol with any open
    order on that account (a live order may be a trade's own receipt, which is not the
    flatten's to cancel), and it sizes from a position read made after the book is quiet.
    The pass is time-boxed: each account stops at ``close - 5s`` and skips a symbol whose
    trade receipt or ledger leg has not settled yet. Rounds repeat while something was
    submitted, so a position that lands mid-pass is closed in the same call.
    """
    broker = broker or AlpacaBroker()

    clients: dict[str, Any] = dict(getattr(broker, "clients", None) or {})
    if not clients:
        single = getattr(broker, "client", None) or getattr(broker, "_client", None)
        if single is not None:
            clients = {PRIMARY: single}
    if not clients:
        logger.warning("[Alpaca] Flatten skipped: no venue clients configured")
        return []

    if hasattr(broker, "verify_accounts"):
        try:
            # The flatten budget is keyed by account number, so it must be known before
            # any row is read or written.
            await broker.verify_accounts()
        except Exception:
            logger.exception("[Alpaca] Flatten: account verification failed; budgeting by label")

    now = now_utc or datetime.now(UTC)

    def _clock() -> datetime:
        if clock is not None:
            return clock()
        return now_utc if now_utc is not None else datetime.now(UTC)

    deadline = (
        close_et.astimezone(UTC) - timedelta(seconds=FLATTEN_CLOSE_MARGIN_SECONDS) if close_et is not None else None
    )
    sb_client = sb if sb is not None else get_db_client()
    used = _flatten_attempts(sb_client, now)

    # The two accounts are independent, so one slow account must not starve the other
    # of the 150 s window (2026-12-14: the primary pass took 127 s and the secondary
    # then crossed the bell).
    accounts = [(label, client) for label, client in clients.items() if client is not None]
    results: list[dict[str, Any]] = []
    submitted_now: set[tuple[str, str]] = set()
    for _round in range(FLATTEN_MAX_ROUNDS):
        unsettled = _read_unsettled_trades(sb_client, now)
        if isinstance(unsettled, str):
            # Fail closed: a receipt book we cannot read is not a book with nothing live.
            logger.error("[Alpaca] Flatten skipped: %s", unsettled)
            break
        chunks = await asyncio.gather(
            *[
                _flatten_account(
                    broker=broker,
                    sb=sb_client,
                    label=label,
                    client=client,
                    used=used,
                    now=now,
                    deadline=deadline,
                    clock=_clock,
                    max_attempts=max_attempts,
                    submitted_now=submitted_now,
                    unsettled=unsettled,
                )
                for label, client in accounts
            ]
        )
        round_results: list[dict[str, Any]] = [row for chunk in chunks for row in chunk]
        results.extend(round_results)
        # A round that submitted nothing is waiting on a live receipt, an open order or a
        # spent budget; another read of the same state would only burn REST calls. A round
        # that did submit re-reads the book: a receipt can land mid-pass (2026-12-15: V).
        if not round_results:
            break
    if not results:
        # Nothing submitted is a state worth naming: on 2026-12-10/11 the same silence also
        # meant "this function was never reached", and the two are indistinguishable in the log.
        logger.info("[Alpaca] Flatten: no non-zero venue position to submit")
    return results


async def _flatten_account(
    *,
    broker: Any,
    sb: Any,
    label: str,
    client: Any,
    used: dict[tuple[str, str], int],
    now: datetime,
    deadline: datetime | None,
    clock: Any,
    max_attempts: int,
    submitted_now: set[tuple[str, str]],
    unsettled: list[tuple[str, str, str]],
) -> list[dict[str, Any]]:
    """Flatten one account's positions, stopping at ``deadline`` and before live legs."""
    from execution.attestation import _row, _submit, flatten_client_order_id

    results: list[dict[str, Any]] = []
    account_number = getattr(broker, "account_for_side", lambda _s: None)(_side_for_label(label))
    budget_key = str(account_number or label)
    try:
        positions = await asyncio.to_thread(client.get_all_positions)
    except Exception:
        logger.exception("[Alpaca] Could not read %s positions for the flatten", label)
        return results

    for pos in positions:
        if deadline is not None and clock() >= deadline:
            logger.warning("[Alpaca] Flatten %s stopped: past the pre-close deadline", label)
            break
        ticker = str(getattr(pos, "symbol", "") or "").upper()
        try:
            qty = int(float(getattr(pos, "qty", 0) or 0))
        except (TypeError, ValueError):
            continue
        if not ticker or qty == 0:
            continue
        if (budget_key, ticker) in submitted_now:
            # This pass already sent the closing order; let it fill before re-reading.
            continue
        reason = _receipt_conflict(sb, now, account_number or label, ticker) or _unsettled_reason(unsettled, ticker)
        if reason:
            logger.info("[Alpaca] Flatten %s on %s skipped: %s", ticker, budget_key, reason)
            continue

        seq = used.get((budget_key, ticker), 0) + 1
        if seq > max_attempts:
            logger.warning(
                "[Alpaca] Flatten %s on %s already attempted %d times today",
                ticker,
                budget_key,
                used[(budget_key, ticker)],
            )
            continue

        conflict = await _open_order_conflict(client, ticker)
        if conflict:
            logger.info("[Alpaca] Flatten %s on %s skipped: %s", ticker, budget_key, conflict)
            continue
        if deadline is not None and clock() >= deadline:
            logger.warning("[Alpaca] Flatten %s stopped: past the pre-close deadline", label)
            break

        # Re-read the position right before sizing: a fill landing between the list read
        # and the submit is either counted twice or not at all, so size from one fresh
        # read.
        try:
            held = await asyncio.to_thread(client.get_open_position, ticker)
            qty = int(float(getattr(held, "qty", 0) or 0))
        except Exception:
            qty = 0
        if qty == 0:
            continue
        side = "sell" if qty > 0 else "buy"
        if deadline is not None and clock() >= deadline:
            logger.warning("[Alpaca] Flatten %s stopped before submit: past the pre-close deadline", label)
            break

        cid = flatten_client_order_id(ticker, now, seq, "A" if label == PRIMARY else "B")
        result = await _submit(client, ticker, side, abs(qty), cid)
        used[(budget_key, ticker)] = seq
        submitted_now.add((budget_key, ticker))
        _write_attestation_row(
            sb,
            _row(
                cid,
                ticker,
                side,
                "FLATTEN",
                None,
                result["status"],
                result["order_id"],
                result["note"],
                now.isoformat(),
                kind="flatten",
                qty=abs(qty),
                venue_account=account_number or label,
            ),
        )
        logger.info(
            "[Alpaca] Flatten %s %s x%d on %s -> %s",
            side,
            ticker,
            abs(qty),
            budget_key,
            result["status"],
        )
        results.append(
            {
                **result,
                "ticker": ticker,
                "qty": abs(qty),
                "client_order_id": cid,
                "venue_account": account_number,
            }
        )
    return results


def _day_start_utc(now: datetime) -> str:
    """Midnight ET today in UTC: the oldest receipt or leg worth reading for a flatten."""
    midnight = now.astimezone(EASTERN_TZ).replace(hour=0, minute=0, second=0, microsecond=0)
    return midnight.astimezone(UTC).isoformat()


def _receipt_conflict(sb: Any, now: datetime, account: str, ticker: str) -> str | None:
    """A trade receipt for (account, ticker) that is not settled enough to flatten over.

    Only the receipt book's own transient states block: SUBMITTING (claimed, order may
    be live), PENDING_OPEN (parked for the open), ERROR (may be retried) and UNKNOWN
    (delivery unknown). A FILLED / REJECTED / CANCELED / EXPIRED row cannot collide with
    the flatten, and SUBMITTED is settled by the venue's open-orders read instead — the
    book's copy of a submitted receipt lags the fill until the next sync tick. The read
    is per symbol because it happens right before the order: a stale snapshot would not
    see a receipt claimed since the pass started.

    Only today's rows count. A transient row from an earlier session is a permanent
    gap the monitor already names (an ERROR that was never retried, a crashed claim);
    letting it suppress every later close would quietly retire the flatten for that
    account+symbol. The day bound reads ``submitted_at or refreshed_at`` because a
    claim row is written before the order gets a stamp (submitted_at stays NULL).
    """
    if sb is None:
        return "receipt book unreadable"
    day_start = now.astimezone(EASTERN_TZ).replace(hour=0, minute=0, second=0, microsecond=0)
    try:
        res = (
            sb.table("order_attestations")
            .select("symbol,venue_account,status,submitted_at,refreshed_at")
            .eq("kind", "trade")
            .eq("symbol", ticker)
            .not_.in_("status", sorted(_SETTLED_RECEIPT_STATUSES | {"SUBMITTED"}))
            .order("submitted_at", desc=True)
            .limit(20)
            .execute()
        )
    except Exception:
        logger.exception("[Alpaca] Could not read receipts before flattening %s", ticker)
        return "receipt book unreadable"
    for row in getattr(res, "data", None) or []:
        row_account = str(row.get("venue_account") or "")
        if row_account and row_account != str(account):
            continue
        status = str(row.get("status") or "").upper()
        if status in _SETTLED_RECEIPT_STATUSES or status == "SUBMITTED":
            continue
        if not _stamped_today(row, day_start):
            continue
        return f"receipt {status or '?'} submitted {row.get('submitted_at') or '?'}"
    return None


def _stamped_today(row: dict[str, Any], day_start: datetime) -> bool:
    """Whether a receipt row belongs to today's session (claim rows have no submitted_at)."""
    stamp = row.get("submitted_at") or row.get("refreshed_at")
    if not stamp:
        return False
    try:
        when = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
    except ValueError:
        return False
    return when >= day_start


def _read_unsettled_trades(sb: Any, now: datetime) -> list[tuple[str, str, str]] | str:
    """Today's ledger legs the flatten must not race yet, read once per pass.

    Two shapes block a ticker. A leg with a NULL ``alpaca_status``: ``execute_trade``
    inserts the trade and only then submits its receipt, so that gap is the one moment
    a leg exists with no receipt row to read. And, from the picks exit hour (15:57 ET),
    a ``sys-picks-*`` entry still open in today's ledger: its close is written on the
    hooks lane inside this window, after this snapshot, so the flatten must hold the
    ticker until the exit legs exist and are attested (2026-12-17: the pass sold the
    primary's KRE share at 15:57:44, the exit legs landed at 15:57:52, and the routed
    SELL was refused `42210000 asset "KRE" cannot be sold short`). Returns
    ``(ticker, side, reason)`` rows, or a string when a read failed.
    """
    if sb is None:
        return "trades unreadable"
    day_start = _day_start_utc(now)
    try:
        res = (
            sb.table("trades")
            .select("id,ticker,signal,alpaca_status")
            .is_("alpaca_status", "null")
            .gte("executed_at", day_start)
            .execute()
        )
    except Exception:
        logger.exception("[Alpaca] Could not read today's trades before flattening")
        return "trades unreadable"
    unsettled: list[tuple[str, str, str]] = []
    for row in getattr(res, "data", None) or []:
        try:
            side = venue_side(str(row.get("signal") or ""))
        except ValueError:
            continue
        unsettled.append(
            (str(row.get("ticker") or "").upper(), side, f"trade {row.get('id') or '?'} has no receipt yet")
        )
    pending = _read_pending_picks_entries(sb, now)
    if isinstance(pending, str):
        return pending
    return [*unsettled, *pending]


def _read_pending_picks_entries(sb: Any, now: datetime) -> list[tuple[str, str, str]] | str:
    """``sys-picks-*`` entries still open once the 15:57 ET exit hour is due.

    The picks close runs on the hooks lane inside the flatten window and writes its exit
    legs after this snapshot, so an open entry is the only advance signal that a receipt
    for this ticker is still to come. The selection mirrors ``execute_picks_exits``: an
    entry on a trading session on or before today closes at the next exit, including a
    leg a missed close carried over, while a phantom stamp (a session that never traded)
    is never closed by the lane and must not hold the flatten. Before the exit hour none
    of this means anything (a 13:00 ET half day has no picks close).
    """
    if now.astimezone(EASTERN_TZ).time() < PICKS_EXIT_ET:
        return []
    today = now.astimezone(EASTERN_TZ).date().isoformat()
    try:
        res = (
            sb.table("portfolios")
            .select("id,owner_id")
            .in_("owner_id", [picks_owner_id(track) for track in picks_model_tracks()])
            .execute()
        )
    except Exception:
        logger.exception("[Alpaca] Could not read the sys-picks portfolios before flattening")
        return "sys-picks portfolios unreadable"
    portfolio_ids = [str(row["id"]) for row in getattr(res, "data", None) or [] if row.get("id")]
    if not portfolio_ids:
        return []
    try:
        res = (
            sb.table("trades")
            .select("id,ticker,signal,executed_at")
            .in_("portfolio_id", portfolio_ids)
            .is_("realized_pnl", "null")
            .in_("signal", ["BUY", "SHORT"])
            .execute()
        )
    except Exception:
        logger.exception("[Alpaca] Could not read today's sys-picks entries before flattening")
        return "sys-picks entries unreadable"
    pending: list[tuple[str, str, str]] = []
    for row in getattr(res, "data", None) or []:
        try:
            side = venue_side(str(row.get("signal") or ""))
        except ValueError:
            continue
        stamp = str(row.get("executed_at") or "")
        if not is_trading_stamp(stamp) or stamp[:10] > today:
            continue
        pending.append(
            (
                str(row.get("ticker") or "").upper(),
                side,
                f"sys-picks exit for trade {row.get('id') or '?'} has no close leg yet",
            )
        )
    return pending


def _unsettled_reason(unsettled: list[tuple[str, str, str]], ticker: str) -> str | None:
    """A today's leg for ``ticker`` whose receipt is not written yet.

    Blocks the ticker on both accounts: a leg's receipt can land on either one (a
    non-shortable SELL routes to the primary long book), so the flatten's account is
    not what decides whether its sell would race that receipt.
    """
    for symbol, _row_side, reason in unsettled:
        if symbol == ticker:
            return reason
    return None


def _side_for_label(label: str) -> str:
    return "buy" if label == PRIMARY else "sell"


async def _open_order_conflict(client: Any, ticker: str) -> str | None:
    """An open order for ``ticker`` on this account; the flatten never cancels one.

    A resting order may be another lane's trade receipt: cancelling it would rewrite
    that trade's evidence as CANCELED, and sending the opposite side while it is live is
    the wash condition Alpaca rejects. A leftover flatten order means this position is
    already being closed. Either way the symbol waits for the next pass.
    """
    try:
        from alpaca.trading.enums import QueryOrderStatus
        from alpaca.trading.requests import GetOrdersRequest

        req = GetOrdersRequest(status=QueryOrderStatus.OPEN, symbols=[ticker])
        open_orders = await asyncio.to_thread(client.get_orders, filter=req)
    except Exception:
        logger.exception("[Alpaca] Could not read open orders for %s before flattening", ticker)
        return "open orders unreadable"
    if open_orders:
        first = str(getattr(open_orders[0], "client_order_id", "") or "?")
        what = "flatten order" if _FLATTEN_CID.match(first) else "trade order"
        return f"{len(open_orders)} open {what}(s) still live ({first})"
    return None


def _flatten_attempts(sb: Any, day: datetime) -> dict[tuple[str, str], int]:
    """How many flatten orders each (account, ticker) already has for the session day."""
    if sb is None:
        return {}
    day_key = day.strftime("%Y%m%d")
    try:
        res = (
            sb.table("order_attestations")
            .select("symbol,client_order_id,venue_account")
            .eq("kind", "flatten")
            .like("client_order_id", f"{FLATTEN_PREFIX}__%__{day_key}__%")
            .execute()
        )
    except Exception:
        logger.exception("[Alpaca] Failed to read today's flatten attempts")
        return {}
    counts: dict[tuple[str, str], int] = {}
    for row in getattr(res, "data", None) or []:
        symbol = str(row.get("symbol", "")).upper()
        account = str(row.get("venue_account") or "")
        if symbol:
            counts[(account, symbol)] = counts.get((account, symbol), 0) + 1
    return counts
