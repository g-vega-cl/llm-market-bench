"""Close the receipt book: one order per non-zero venue position, per account.

The primary is the long book: when the venue will not short a ticker, a later long-exit
receipt is routed there, so the flatten leaves one share per open long leg in that
ticker instead of selling it (2026-12-18: XBI's exit hit a flat primary four days after
the entry's receipt share was flattened). Every other position returns to zero.

Extracted from `attestation.py` for the file-size ceiling. The lazy import inside
`flatten_receipts` is deliberate: attestation re-exports this function, so a module-level
import back into attestation would be circular.
"""

from __future__ import annotations

import asyncio
import re
import time
from collections import Counter
from datetime import UTC, datetime, timedelta
from typing import Any

from core.config import is_archived_portfolio, logger
from core.db import get_db_client
from core.time_utils import EASTERN_TZ
from execution.alpaca_broker import AlpacaBroker
from execution.picks_close import is_trading_stamp
from execution.picks_legs import PICKS_EXIT_ET, picks_model_tracks, picks_owner_id
from execution.receipt_book import SUBMITTING, claim_receipt
from execution.receipt_book import write_row as _write_attestation_row
from execution.venue_side import PRIMARY, SECONDARY, venue_side

FLATTEN_PREFIX = "flatten"
FLATTEN_MAX_ATTEMPTS = 3
FLATTEN_MAX_ROUNDS = 3
# Shortability is venue-global and stable intraday; the receipt loop re-enters the
# flatten every 5 s inside the window, so an uncached asset read per open leg would
# spend dozens of calls a second. Tests clear this map in conftest.
_SHORTABLE_TTL_SECONDS = 3600
_SHORTABLE_CACHE: dict[str, tuple[float, bool]] = {}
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
    if used is None:
        # Fail closed: never allow unlimited flatten retries when attempt counts are unreadable.
        logger.error("[Alpaca] Flatten skipped: today's flatten attempts unreadable")
        return []

    # The two accounts are independent, so one slow account must not starve the other
    # of the 150 s window (2026-12-14: the primary pass took 127 s and the secondary
    # then crossed the bell).
    accounts = [(label, client) for label, client in clients.items() if client is not None]
    primary_client = clients.get(PRIMARY)
    results: list[dict[str, Any]] = []
    submitted_now: set[tuple[str, str]] = set()
    for _round in range(FLATTEN_MAX_ROUNDS):
        keep: dict[str, int] = {}
        if primary_client is not None:
            targets = await asyncio.to_thread(keep_targets, sb_client, primary_client)
            if targets is None:
                # Fail closed: a keep set we cannot read is not an empty keep set, and selling
                # the shares it would name is exactly the 422 this pass exists to prevent.
                logger.error("[Alpaca] Flatten skipped: open long legs unreadable")
                break
            keep = targets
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
                    keep=keep,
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


async def _claim_and_submit_flatten(
    sb: Any,
    client: Any,
    *,
    label: str,
    account_number: str | None,
    budget_key: str,
    ticker: str,
    side: str,
    qty: int,
    seq: int,
    now: datetime,
    used: dict[tuple[str, str], int],
    submitted_now: set[tuple[str, str]],
) -> dict[str, Any] | None:
    """Atomically claim a flatten receipt row before submitting the closing order."""
    from execution.attestation import _row, _submit, flatten_client_order_id

    cid = flatten_client_order_id(ticker, now, seq, "A" if label == PRIMARY else "B")
    claim_row = _row(
        cid,
        ticker,
        side,
        "FLATTEN",
        None,
        SUBMITTING,
        None,
        None,
        None,
        kind="flatten",
        qty=qty,
        venue_account=account_number or label,
    )
    if not claim_receipt(sb, claim_row, replace=False):
        logger.warning("[Alpaca] Flatten %s already claimed by another caller; skipping", cid)
        return None
    result = await _submit(client, ticker, side, qty, cid)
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
            qty=qty,
            venue_account=account_number or label,
        ),
    )
    logger.info("[Alpaca] Flatten %s %s x%d on %s -> %s", side, ticker, qty, budget_key, result["status"])
    return {**result, "ticker": ticker, "qty": qty, "client_order_id": cid, "venue_account": account_number}


_KNOWN_SLASHLESS_CRYPTO = frozenset({"BTCUSD", "BTC-USD", "ETHUSD", "ETH-USD", "SOLUSD", "SOL-USD"})


def _is_crypto_ticker(symbol: str) -> bool:
    """Return True for spot crypto symbols that equity DAY flatten/top-up must never touch."""
    return "/" in symbol or symbol in _KNOWN_SLASHLESS_CRYPTO


def _is_crypto_position(pos: Any, symbol: str) -> bool:
    """Return True for spot crypto positions that the equity DAY flatten must never touch."""
    asset_class = str(getattr(pos, "asset_class", "") or "").lower()
    if "crypto" in asset_class:
        return True
    return _is_crypto_ticker(symbol)


def _nonzero_positions(positions: list[Any]) -> dict[str, None]:
    listed: dict[str, None] = {}
    for pos in positions:
        symbol = str(getattr(pos, "symbol", "") or "").upper()
        if not symbol or _is_crypto_position(pos, symbol):
            continue
        try:
            held_qty = float(getattr(pos, "qty", 0) or 0)
        except (TypeError, ValueError):
            continue
        if held_qty != 0:
            listed[symbol] = None
    return listed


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
    keep: dict[str, int] | None = None,
) -> list[dict[str, Any]]:
    """Flatten one account's positions to zero — except the receipt shares ``keep`` names."""
    results: list[dict[str, Any]] = []
    account_number = getattr(broker, "account_for_side", lambda _s: None)(_side_for_label(label))
    budget_key = str(account_number or label)
    targets: dict[str, int] = keep if (label == PRIMARY and keep) else {}
    try:
        positions = await asyncio.to_thread(client.get_all_positions)
    except Exception:
        logger.exception("[Alpaca] Could not read %s positions for the flatten", label)
        return results
    listed = _nonzero_positions(positions)
    extra = [t for t in sorted(targets) if t not in listed]
    for ticker in [*listed, *extra]:
        if deadline is not None and clock() >= deadline:
            logger.warning("[Alpaca] Flatten %s stopped: past the pre-close deadline", label)
            break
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
        # read. A ticker only the keep set names has no position to read (0 held).
        qty = await _fresh_qty(client, ticker, listed)
        if qty is None:
            continue
        delta = qty - targets.get(ticker, 0)
        if delta == 0:
            continue
        side = "sell" if delta > 0 else "buy"
        if deadline is not None and clock() >= deadline:
            logger.warning("[Alpaca] Flatten %s stopped before submit: past the pre-close deadline", label)
            break

        outcome = await _claim_and_submit_flatten(
            sb,
            client,
            label=label,
            account_number=account_number,
            budget_key=budget_key,
            ticker=ticker,
            side=side,
            qty=abs(delta),
            seq=seq,
            now=now,
            used=used,
            submitted_now=submitted_now,
        )
        if outcome is not None:
            results.append(outcome)
    return results


def _day_start_utc(now: datetime) -> str:
    """Midnight ET today in UTC: the oldest receipt or leg worth reading for a flatten."""
    midnight = now.astimezone(EASTERN_TZ).replace(hour=0, minute=0, second=0, microsecond=0)
    return midnight.astimezone(UTC).isoformat()


async def _fresh_qty(client: Any, ticker: str, listed: dict[str, None]) -> int | None:
    """Re-read one venue position before sizing; 0 when unlisted, None on a failed read."""
    if ticker not in listed:
        return 0
    try:
        held = await asyncio.to_thread(client.get_open_position, ticker)
        return int(float(getattr(held, "qty", 0) or 0))
    except Exception:
        logger.warning("[Alpaca] Could not re-read %s position before flattening", ticker)
        return None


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
    label_fallback = str(account) in (PRIMARY, SECONDARY)
    for row in getattr(res, "data", None) or []:
        row_account = str(row.get("venue_account") or "")
        # Fail closed when account verification fell back to a label ("primary"/"secondary").
        if not label_fallback and row_account and row_account != str(account):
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


def _flatten_attempts(sb: Any, day: datetime) -> dict[tuple[str, str], int] | None:
    """How many flatten orders each (account, ticker) already has for the session day (None on read error)."""
    if sb is None:
        return None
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
        return None
    counts: dict[tuple[str, str], int] = {}
    for row in getattr(res, "data", None) or []:
        symbol = str(row.get("symbol", "")).upper()
        account = str(row.get("venue_account") or "")
        if symbol:
            counts[(account, symbol)] = counts.get((account, symbol), 0) + 1
    return counts


def _not_shortable_for_keep(client: Any, ticker: str) -> bool:
    """Whether the venue says the asset cannot be shorted; an unknown read counts as non-shortable.

    Routing may fail open (`execution.shortability.not_shortable`: let the venue answer the
    order), but the keep set cannot: dropping the ticker because the asset read failed sells
    the very share a later exit needs. So an unreadable asset keeps the share, and a
    successful read is cached per process (`_SHORTABLE_CACHE`) because the receipt loop
    re-enters the flatten every 5 s inside the window. A 404 is not a read failure: the
    ledger writes class shares with a hyphen (`BRK-B`) while the venue knows them with a
    dot (`BRK.B`), so the lookup retries that form and a symbol the venue knows in neither
    form is unkeepable (no order could carry it).
    """
    cached = _SHORTABLE_CACHE.get(ticker)
    now = time.monotonic()
    if cached is not None and cached[0] > now:
        return cached[1]
    symbols = (ticker, ticker.replace("-", ".")) if "-" in ticker else (ticker,)
    asset = None
    for symbol in symbols:
        try:
            asset = client.get_asset(symbol)
            break
        except Exception as exc:
            if getattr(exc, "status_code", None) != 404:
                logger.warning("[Alpaca] Could not read %s shortability; keeping any receipt share", ticker)
                return True
    if asset is None:
        logger.warning("[Alpaca] Venue knows no asset for %s; not keeping a receipt share", ticker)
        return False
    status = getattr(asset, "status", None)
    status_text = str(getattr(status, "value", status)).lower() if status is not None else ""
    if status_text and status_text != "active":
        logger.warning("[Alpaca] %s is %s; not keeping a receipt share", ticker, status_text)
        _SHORTABLE_CACHE[ticker] = (now + _SHORTABLE_TTL_SECONDS, False)
        return False
    if getattr(asset, "tradable", None) is False:
        logger.warning("[Alpaca] %s is not tradable; not keeping a receipt share", ticker)
        _SHORTABLE_CACHE[ticker] = (now + _SHORTABLE_TTL_SECONDS, False)
        return False
    shortable = getattr(asset, "shortable", None)
    if shortable is None:
        logger.warning("[Alpaca] %s asset has no shortable flag; keeping any receipt share", ticker)
        return True
    value = not bool(shortable)
    _SHORTABLE_CACHE[ticker] = (now + _SHORTABLE_TTL_SECONDS, value)
    return value


def keep_targets(sb: Any, client: Any) -> dict[str, int] | None:
    """Receipt shares the primary must retain: one per open long leg in a non-shortable ticker.

    A non-shortable long exit is routed to the primary (the only account that can sell
    the share), so the share must survive the close: the flatten sold the entry's
    receipt share and a later exit hit a flat account (2026-12-18: XBI, four days after
    the entry). One share per open long leg covers that exit's 1-share receipt; a
    ticker the venue will short needs none (its exit sells on the secondary). Returns
    None when the ledger cannot be read, so the caller leaves the pass alone rather
    than selling a keep set it does not know.
    """
    if sb is None:
        return None
    try:
        portfolios = sb.table("portfolios").select("id,owner_id,cohort").execute().data or []
        positions = sb.table("portfolio_positions").select("portfolio_id,ticker,quantity").execute().data or []
    except Exception:
        logger.exception("[Alpaca] Could not read open long legs before flattening")
        return None
    active = {
        str(p["id"])
        for p in portfolios
        if p.get("id")
        and not is_archived_portfolio(p.get("owner_id"))
        and not str(p.get("owner_id") or "").strip().lower().startswith("swarm-")
        and str(p.get("cohort") or "").strip().lower() != "swarm"
    }
    counts: Counter[str] = Counter()
    for row in positions:
        ticker = str(row.get("ticker") or "").upper()
        if not ticker or _is_crypto_ticker(ticker) or str(row.get("portfolio_id") or "") not in active:
            continue
        try:
            quantity = float(row.get("quantity") or 0)
        except (TypeError, ValueError):
            continue
        if quantity > 0:
            counts[ticker] += 1
    if not counts:
        return {}
    return {ticker: count for ticker, count in counts.items() if _not_shortable_for_keep(client, ticker)}


def _open_qty(client: Any, ticker: str) -> int | None:
    """Venue quantity for ``ticker``: 0 when flat, None when the read failed."""
    try:
        held = client.get_open_position(ticker)
        return int(float(getattr(held, "qty", 0) or 0))
    except Exception as exc:
        text = str(exc).lower()
        if "position does not exist" in text or getattr(exc, "status_code", None) == 404:
            return 0
        logger.warning("[Alpaca] Could not read %s position: %s", ticker, exc)
        return None


async def top_up_receipt_shares(
    *,
    broker: Any = None,
    sb: Any = None,
    apply: bool = False,
    now_utc: datetime | None = None,
) -> list[dict[str, Any]]:
    """Buy the primary's missing receipt shares for open non-shortable long legs.

    Dry-run unless ``apply``: prints the plan and submits nothing. Buys only, never
    sells. Used on demand for legs that predate the flatten keeping their share and
    after a miss; the close flatten re-runs the same target check every session.
    """
    from execution.attestation import _row, _submit, flatten_client_order_id

    broker = broker or AlpacaBroker()
    sb_client = sb if sb is not None else get_db_client()
    now = now_utc or datetime.now(UTC)
    if hasattr(broker, "verify_accounts"):
        try:
            # The flatten budget is keyed by account number: a fresh-process broker that
            # never resolved it would stamp the label instead, miss today's flatten rows,
            # restart seq at 1 and collide on the same day's client_order_id.
            await broker.verify_accounts()
        except Exception:
            logger.exception("[Alpaca] Receipt share top-up skipped: account verification failed")
            return []
    primary = (getattr(broker, "clients", None) or {}).get(PRIMARY)
    if primary is None:
        logger.warning("[Alpaca] Receipt share top-up skipped: no primary client configured")
        return []
    account_number = getattr(broker, "account_for_side", lambda _s: None)("buy")
    if not account_number:
        logger.error("[Alpaca] Receipt share top-up skipped: primary account number unknown")
        return []
    budget_key = str(account_number)
    used = _flatten_attempts(sb_client, now)
    if used is None:
        logger.error("[Alpaca] Receipt share top-up skipped: today's flatten attempts unreadable")
        return []
    targets = await asyncio.to_thread(keep_targets, sb_client, primary)
    if targets is None:
        return []
    plan: list[dict[str, Any]] = []
    for ticker, target in sorted(targets.items()):
        held = await asyncio.to_thread(_open_qty, primary, ticker)
        if held is None or held >= target:
            continue
        missing = target - held
        row: dict[str, Any] = {"ticker": ticker, "target": target, "held": held, "qty": missing}
        plan.append(row)
        logger.info(
            "[Alpaca] Receipt share top-up %s on %s: target %d held %d -> buy %d",
            ticker,
            budget_key,
            target,
            held,
            missing,
        )
        if not apply:
            continue
        seq = used.get((budget_key, ticker), 0) + 1
        cid = flatten_client_order_id(ticker, now, seq, "A")
        result = await _submit(primary, ticker, "buy", missing, cid)
        used[(budget_key, ticker)] = seq
        _write_attestation_row(
            sb_client,
            _row(
                cid,
                ticker,
                "buy",
                "FLATTEN",
                None,
                result["status"],
                result["order_id"],
                result["note"],
                now.isoformat(),
                kind="flatten",
                qty=missing,
                venue_account=account_number or PRIMARY,
            ),
        )
        row["result"] = result
    return plan
