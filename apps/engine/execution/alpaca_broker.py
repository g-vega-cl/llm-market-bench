"""Alpaca paper trading broker integration for third-party audit.

Supabase remains the source of truth. Alpaca is fire-and-forget.
Every executed trade is mirrored as a DAY limit order, tagged with agent metadata.
"""

import asyncio
import logging
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from alpaca.common.exceptions import APIError
from alpaca.trading.client import TradingClient
from alpaca.trading.enums import OrderSide, TimeInForce
from alpaca.trading.requests import LimitOrderRequest, MarketOrderRequest

from core.config import (
    ALPACA_API_KEY,
    ALPACA_API_KEY_ACC0002,
    ALPACA_ENABLED,
    ALPACA_PAPER_ENDPOINT,
    ALPACA_SECRET_KEY,
    ALPACA_SECRET_KEY_ACC0002,
    SECONDARY_ACCOUNT_ENABLED,
)
from core.db import get_db_client
from execution.crypto_receipt import compute_crypto_target_attest_qty, resolve_attest_qty
from execution.receipt_book import RECEIPT_UNKNOWN, SUBMITTING, claim_receipt, existing_receipt
from execution.receipt_book import write_row as _write_receipt_row
from execution.shortability import not_shortable
from execution.venue_side import PRIMARY, SECONDARY, account_for, account_for_side, venue_side

logger = logging.getLogger("engine")

_MAX_NOTE_LEN = 240

# Account numbers, resolved once per process by verify_accounts(). Brokers are built per
# submission in five paths, so a per-instance cache would mean a get_account() round-trip
# on every order — inside the exit window, where that latency costs fills. The process
# cache lets those short-lived brokers stamp the number the startup check already learned.
_ACCOUNT_NUMBERS: dict[str, str] = {}


def _resolve_order_side(signal: str) -> OrderSide:
    """Map an engine signal string onto an Alpaca OrderSide via the shared mapper."""
    return OrderSide.BUY if venue_side(signal) == "buy" else OrderSide.SELL


def _label_for(side: str) -> str:
    """Account label for a venue side (``buy``/``sell``) or a ledger signal (``COVER``)."""
    token = (side or "").upper().strip()
    if token in ("BUY", "SELL"):
        return account_for_side(token)
    return account_for(token)


def _is_terminal_rejection(exc: APIError) -> bool:
    """Return True when Alpaca rejected the request before creating an order."""
    status_code = getattr(exc, "status_code", None)
    if not (isinstance(status_code, int) and 400 <= status_code < 500):
        return False
    if status_code in (408, 429):
        return False
    return not (status_code == 422 and "client_order_id" in str(exc).lower())


def _format_alpaca_error(exc: Exception) -> str:
    """Format a concise single-line reason for trades.alpaca_note."""
    status_code = getattr(exc, "status_code", None)
    msg = " ".join(str(exc).split())
    prefix = f"HTTP {status_code}: " if status_code is not None else f"{type(exc).__name__}: "
    detail = f"{prefix}{msg}" if msg else prefix.rstrip(": ")
    return detail[:_MAX_NOTE_LEN]


class AlpacaBroker:
    """Thin wrapper around Alpaca Trading API for limit order submission."""

    def __init__(
        self,
        client: TradingClient | None = None,
        sb_client: Any = None,
        secondary: TradingClient | None = None,
    ):
        self._client: TradingClient | None = None
        self._clients: dict[str, TradingClient] = {}
        self._accounts: dict[str, str] = {}
        self._sb = sb_client

        # The kill switch governs every path, including an injected client: a caller that
        # builds its own TradingClient must not be able to mirror while ALPACA_ENABLED is off.
        if not ALPACA_ENABLED:
            logger.info("[Alpaca] Disabled via ALPACA_ENABLED constant.")
            return

        primary = client if client is not None else self._build(ALPACA_API_KEY, ALPACA_SECRET_KEY)
        if primary is None:
            logger.warning("[Alpaca] API keys missing. Alpaca mirroring disabled.")
            return
        self._clients[PRIMARY] = primary
        self._client = primary

        # An injected primary never suppresses the secondary: trading/runner.py injects a
        # client it built itself, and that used to leave the lane single-account.
        second = (
            secondary
            if secondary is not None
            else (self._build(ALPACA_API_KEY_ACC0002, ALPACA_SECRET_KEY_ACC0002) if SECONDARY_ACCOUNT_ENABLED else None)
        )
        if second is None:
            logger.warning(
                "[Alpaca] No secondary account configured: sell receipts will be refused, not sent to the primary."
            )
        else:
            # Identity is not the test: two key pairs can hand back the same object in
            # fixtures. verify_accounts() refuses a pair whose account numbers match,
            # which is the only thing that actually makes routing meaningless.
            self._clients[SECONDARY] = second
        logger.info(
            "[Alpaca] Broker initialized (paper endpoint). Accounts: %s",
            ", ".join(sorted(self._clients)) or "none",
        )

    @staticmethod
    def _build(key: str | None, secret: str | None) -> TradingClient | None:
        """A paper TradingClient, or None when the pair is missing or cannot be built."""
        if not key or not secret:
            return None
        try:
            return TradingClient(key, secret, paper=True, url_override=ALPACA_PAPER_ENDPOINT)
        except Exception:
            # Construction failure must degrade to "no mirror", never abort the caller's
            # startup: ten trading lanes share this path and the ledger does not need it.
            logger.exception("[Alpaca] Trading client construction failed. Alpaca mirroring disabled.")
            return None

    @property
    def client(self) -> TradingClient | None:
        """The primary paper TradingClient (None when disabled or keys missing)."""
        return self._client

    def client_for_side(self, side: str) -> TradingClient | None:
        """The client that owns ``side`` — accepts ``buy``/``sell`` or a ledger signal."""
        return self._clients.get(_label_for(side))

    def client_for_account(self, label: str) -> TradingClient | None:
        """The client for an account label (``primary``/``secondary``)."""
        return self._clients.get(label)

    def account_for_label(self, label: str) -> str | None:
        """The venue account number for an account label."""
        return self._accounts.get(label) or _ACCOUNT_NUMBERS.get(label)

    def account_for_side(self, side: str) -> str | None:
        """The venue account number for ``side``.

        Reads this broker's cache first, then the process-wide one that any
        ``verify_accounts()`` in this process populated. Never calls the venue: brokers are
        constructed per submission, so resolving here would put a ``get_account``
        round-trip on every order.
        """
        return self.account_for_label(_label_for(side))

    @property
    def clients(self) -> dict[str, TradingClient]:
        """Label → client, for callers that must cover every account (flatten, cancel)."""
        return dict(self._clients)

    async def verify_accounts(self) -> dict[str, str]:
        """Resolve both account numbers and refuse to trade on a bad pair.

        Cheap once, fatal early: two accounts that resolve to the same number, or a
        secondary that cannot short, would fail every sell receipt *after* the ledger
        committed the trade. Raises before the first entry instead.
        """
        accounts: dict[str, str] = {}
        for label, client in self._clients.items():
            account = await asyncio.to_thread(client.get_account)
            number = str(getattr(account, "account_number", "") or "")
            # alpaca-py types this as AccountStatus, whose str() is "AccountStatus.ACTIVE";
            # comparing that to "ACTIVE" rejected every healthy account. Read the value.
            raw_status = getattr(account, "status", "")
            status = str(getattr(raw_status, "value", raw_status) or "").upper()
            if not number:
                raise RuntimeError(f"[Alpaca] {label} account has no account_number")
            if getattr(account, "account_blocked", False):
                raise RuntimeError(f"[Alpaca] {label} account {number} is blocked")
            if status and status != "ACTIVE":
                raise RuntimeError(f"[Alpaca] {label} account {number} is {status}")
            if label == SECONDARY and not getattr(account, "shorting_enabled", True):
                raise RuntimeError(f"[Alpaca] {label} account {number} cannot short")
            accounts[label] = number

        if len(set(accounts.values())) != len(accounts):
            raise RuntimeError(f"[Alpaca] accounts are not distinct: {accounts}")

        self._accounts = accounts
        _ACCOUNT_NUMBERS.update(accounts)
        logger.info("[Alpaca] Accounts verified: %s", accounts)
        return accounts

    def try_get_alpaca_position(self, ticker: str) -> float | None:
        """Position quantity, or None when the broker cannot answer.

        `get_alpaca_position` collapses every failure to 0.0, which is correct for
        the SELL guard but indistinguishable from a genuinely flat book. Callers
        that record *evidence* (e.g. BROKER_POSITION_MISMATCH) must use this.
        """
        if not self._clients:
            return None

        total = 0.0
        answered = False
        # Alpaca's /v2/positions/{symbol} path is unencoded, so spot crypto pairs must omit '/'.
        lookup_symbol = str(ticker).upper().replace("/", "") if "/" in str(ticker) else ticker
        for label, client in self._clients.items():
            try:
                position = client.get_open_position(lookup_symbol)
            except APIError as exc:
                if getattr(exc, "status_code", None) == 404:
                    answered = True
                    continue
                logger.warning(f"[Alpaca] API error reading position for {ticker} on {label}: {exc}")
                continue
            except Exception as exc:
                logger.warning(f"[Alpaca] Unexpected error reading position for {ticker} on {label}: {exc}")
                continue
            try:
                total += float(position.qty) if position.qty else 0.0
                answered = True
            except (TypeError, ValueError):
                continue
        return total if answered else None

    def get_alpaca_position(self, ticker: str) -> float:
        """Query Alpaca for the current quantity held for a ticker (0.0 on flat or error)."""
        qty = self.try_get_alpaca_position(ticker)
        return qty if qty is not None else 0.0

    async def _check_prior_receipt(
        self, book: Any, trade_id: UUID | str, venue_account: str | None
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        """Inspect existing receipt for ``trade_id``; returns ``(prior, early_response)``."""
        prior = existing_receipt(book, trade_id)
        if prior is None:
            return None, None
        status = prior.get("status")
        if status == RECEIPT_UNKNOWN:
            logger.warning("[Alpaca] Receipt for trade %s unreadable; refusing to send another", trade_id)
            return prior, {
                "status": RECEIPT_UNKNOWN,
                "order_id": None,
                "skipped": "receipt_unreadable",
                "venue_account": venue_account,
            }
        if status == SUBMITTING:
            logger.warning("[Alpaca] Trade %s already has a SUBMITTING receipt; not claiming another", trade_id)
            return prior, {
                "status": SUBMITTING,
                "order_id": prior.get("order_id"),
                "skipped": "already_claimed",
                "venue_account": venue_account,
            }
        if status not in (None, "ERROR"):
            logger.info("[Alpaca] Trade %s already has receipt %s; not sending another", trade_id, status)
            await self._update_trade(trade_id, prior.get("order_id"), str(status))
            return prior, {
                "status": str(status),
                "order_id": prior.get("order_id"),
                "skipped": "already_attested",
                "venue_account": venue_account,
            }
        return prior, None

    def _park_pending_open_order(
        self,
        *,
        book: Any,
        client_order_id: str,
        trade_id: UUID | str,
        ticker: str,
        side: OrderSide,
        signal: str,
        attest_qty: int,
        venue_account: str,
        is_error_retry: bool,
    ) -> dict[str, Any]:
        from execution.attestation import PENDING_OPEN

        claimed_pending = claim_receipt(
            book,
            {
                "client_order_id": client_order_id,
                "trade_id": str(trade_id) if trade_id else None,
                "symbol": str(ticker).upper(),
                "side": "buy" if side == OrderSide.BUY else "sell",
                "ledger_signal": str(signal).upper(),
                "attest_qty": attest_qty,
                "venue_account": venue_account,
                "status": PENDING_OPEN,
                "kind": "trade",
                "submitted_at": None,
            },
            replace=is_error_retry,
        )
        if not claimed_pending:
            logger.warning(
                "[Alpaca] Receipt %s already claimed while parking; not recording PENDING_OPEN",
                client_order_id,
            )
            return {
                "status": SUBMITTING,
                "order_id": None,
                "skipped": "already_claimed",
                "venue_account": venue_account,
            }
        logger.info("[Alpaca] Receipt parked as PENDING_OPEN for %s %s: session closed", signal, ticker)
        return {"status": PENDING_OPEN, "order_id": None, "venue_account": venue_account}

    async def _submit_order(
        self,
        *,
        trade_id: UUID | str,
        ticker: str,
        quantity: int | float,
        signal: str,
        agent_id: str,
        guard_sells: bool,
        build_request: Any,
        log_description: str,
        reference_price: float | None = None,
    ) -> dict[str, Any]:
        """Shared submission path for market and limit orders."""
        is_crypto = "/" in str(ticker or "")
        client_order_id = f"{agent_id}__{ticker}__{signal}__{str(trade_id)}"
        side = _resolve_order_side(signal)
        # Crypto cannot be shorted on Alpaca paper accounts; equity sells check shortability.
        sell_client = self._clients.get(SECONDARY)
        not_shortable_asset = is_crypto or (
            side == OrderSide.SELL and sell_client is not None and not_shortable(sell_client, ticker)
        )
        account = account_for(signal, can_short=not not_shortable_asset)
        # The process-wide number, not this broker's cache: brokers are built per
        # submission, so reporting from `_accounts` alone told callers None even after the
        # daemon verified.
        venue_account = self.account_for_label(account)
        book = self._receipt_book()
        # Receipt book: 1 share for equities, dynamic min-notional (~$12, fallback DEFAULT_CRYPTO_ATTEST_QTY) for crypto.
        # Refine crypto SELL balance after _check_prior_receipt to avoid wasted venue calls on retries.
        attest_qty: int | float = compute_crypto_target_attest_qty(reference_price) if is_crypto else 1

        if not self._clients:
            if trade_id:
                await self._update_trade(trade_id, None, "DISABLED")
                self._record_receipt(
                    book,
                    client_order_id,
                    trade_id,
                    ticker,
                    side,
                    signal,
                    "DISABLED",
                    None,
                    venue_account,
                    attest_qty=attest_qty,
                )
            return {"status": "DISABLED", "order_id": None, "venue_account": None}

        client = self._clients.get(account)
        if client is None:
            # Fail closed: sending a sell to the primary would put both sides of the
            # symbol on one account again, which is the fault this change removes.
            reason = f"no {account} account configured"
            logger.warning("[Alpaca] %s order refused for %s: %s", log_description, ticker, reason)
            persisted = bool(await self._update_trade(trade_id, None, "REJECTED", note=reason))
            self._record_receipt(
                book,
                client_order_id,
                trade_id,
                ticker,
                side,
                signal,
                "REJECTED",
                None,
                None,
                attest_qty=attest_qty,
            )
            return {"status": "REJECTED", "order_id": None, "persisted": persisted, "venue_account": None}

        if book is None:
            # No book means no lock. Sending anyway is how one trade gets two orders,
            # so the lane records the refusal instead.
            reason = "no receipt book configured"
            logger.error("[Alpaca] %s refused for %s: %s", log_description, ticker, reason)
            persisted = bool(await self._update_trade(trade_id, None, "ERROR", note=reason))
            return {"status": "ERROR", "order_id": None, "persisted": persisted, "venue_account": venue_account}

        # Two spellings of one portfolio (owner_id vs uuid) build two cids, so the
        # trade_id is the only key both agree on.
        prior, early = await self._check_prior_receipt(book, trade_id, venue_account)
        if early is not None:
            return early

        is_error_retry = bool(prior is not None and prior.get("status") == "ERROR")
        if is_error_retry and prior.get("client_order_id"):
            client_order_id = str(prior["client_order_id"])

        from execution.attestation import session_is_open

        if not is_crypto and not session_is_open():
            return self._park_pending_open_order(
                book=book,
                client_order_id=client_order_id,
                trade_id=trade_id,
                ticker=ticker,
                side=side,
                signal=signal,
                attest_qty=attest_qty,
                venue_account=venue_account,
                is_error_retry=is_error_retry,
            )

        if side == OrderSide.SELL and str(signal).upper() == "SHORT" and not_shortable_asset:
            reason = f"asset {ticker} is not shortable at the venue (preflight)"
            logger.warning("[Alpaca] %s order refused for %s: %s", log_description, ticker, reason)
            persisted = bool(await self._update_trade(trade_id, None, "REJECTED", note=reason))
            self._record_receipt(
                book,
                client_order_id,
                trade_id,
                ticker,
                side,
                signal,
                "REJECTED",
                None,
                venue_account,
                attest_qty=attest_qty,
            )
            return {"status": "REJECTED", "order_id": None, "persisted": persisted, "venue_account": venue_account}

        attest_qty = await resolve_attest_qty(
            client=client,
            ticker=ticker,
            is_crypto=is_crypto,
            is_sell=(side == OrderSide.SELL),
            reference_price=reference_price,
        )

        # Claim before the order. `client_order_id` is UNIQUE and is the lock: the
        # unattested sweep reads this row 60 s later and must find evidence, not a gap.
        claim_row: dict[str, Any] = {
            "client_order_id": client_order_id,
            "trade_id": str(trade_id) if trade_id else None,
            "symbol": str(ticker).upper(),
            "side": "buy" if side == OrderSide.BUY else "sell",
            "ledger_signal": str(signal).upper(),
            "attest_qty": attest_qty,
            "venue_account": venue_account,
            "status": SUBMITTING,
            "kind": "trade",
            "submitted_at": None,
        }
        if is_error_retry:
            claim_row["attempts"] = int((prior or {}).get("attempts") or 1) + 1
        claimed = claim_receipt(book, claim_row, replace=is_error_retry)
        if not claimed:
            logger.warning("[Alpaca] Receipt %s already claimed; not sending another", client_order_id)
            return {
                "status": SUBMITTING,
                "order_id": None,
                "venue_account": venue_account,
                "skipped": "already_claimed",
            }

        order_request = build_request(attest_qty, side, client_order_id)

        try:
            order = await asyncio.to_thread(client.submit_order, order_request)
            order_id_str = str(order.id) if order.id else None
            persisted = bool(await self._update_trade(trade_id, order_id_str, "SUBMITTED"))
            self._record_receipt(
                book,
                client_order_id,
                trade_id,
                ticker,
                side,
                signal,
                "SUBMITTED",
                order_id_str,
                venue_account,
                attest_qty=attest_qty,
            )
            logger.info(
                f"[Alpaca] Submitted receipt {log_description} {signal} {attest_qty} {ticker} "
                f"to {account} (OrderID: {order_id_str}, ClientOrderID: {client_order_id})"
            )
            return {
                "status": "SUBMITTED",
                "order_id": order_id_str,
                "persisted": persisted,
                "venue_account": venue_account,
            }
        except APIError as exc:
            if getattr(exc, "status_code", None) == 422 and "client_order_id" in str(exc).lower():
                # A duplicate cid means our first attempt reached the venue after all.
                # Adopt the order instead of burying a live fill under ERROR forever.
                adopted = await self._order_by_client_id(client, client_order_id)
                if adopted is not None:
                    order_id_str = str(getattr(adopted, "id", "") or "") or None
                    persisted = bool(await self._update_trade(trade_id, order_id_str, "SUBMITTED"))
                    self._record_receipt(
                        book,
                        client_order_id,
                        trade_id,
                        ticker,
                        side,
                        signal,
                        "SUBMITTED",
                        order_id_str,
                        venue_account,
                        attest_qty=attest_qty,
                    )
                    return {
                        "status": "SUBMITTED",
                        "order_id": order_id_str,
                        "persisted": persisted,
                        "venue_account": venue_account,
                    }
            target_status = "REJECTED" if _is_terminal_rejection(exc) else "ERROR"
            reason = _format_alpaca_error(exc)
            logger.warning(f"[Alpaca] {log_description} order {target_status} for {ticker}: {reason}")
            persisted = bool(await self._update_trade(trade_id, None, target_status, note=reason))
            self._record_receipt(
                book,
                client_order_id,
                trade_id,
                ticker,
                side,
                signal,
                target_status,
                None,
                venue_account,
                attest_qty=attest_qty,
            )
            return {
                "status": target_status,
                "order_id": None,
                "persisted": persisted,
                "venue_account": venue_account,
            }
        except Exception as exc:
            reason = _format_alpaca_error(exc)
            logger.exception(f"[Alpaca] Failed to submit {log_description} order for {ticker}")
            persisted = bool(await self._update_trade(trade_id, None, "ERROR", note=reason))
            self._record_receipt(
                book,
                client_order_id,
                trade_id,
                ticker,
                side,
                signal,
                "ERROR",
                None,
                venue_account,
                attest_qty=attest_qty,
            )
            return {
                "status": "ERROR",
                "order_id": None,
                "persisted": persisted,
                "venue_account": venue_account,
            }

    async def _order_by_client_id(self, client: Any, cid: str) -> Any:
        """The venue's order for a cid, or None. Used only to adopt a duplicate."""
        try:
            return await asyncio.to_thread(client.get_order_by_client_id, cid)
        except Exception:
            logger.warning("[Alpaca] Could not look up order for %s after a duplicate cid", cid)
            return None

    def _receipt_book(self) -> Any:
        """The book every submit writes to; `self._sb` is None on the non-runner paths."""
        if self._sb is not None:
            return self._sb
        try:
            return get_db_client()
        except Exception:
            logger.exception("[Alpaca] No receipt book available; this order will not be recorded")
            return None

    def _record_receipt(
        self,
        book: Any,
        cid: str,
        trade_id: UUID | str,
        ticker: str,
        side: OrderSide,
        signal: str,
        status: str,
        order_id: str | None,
        venue_account: str | None,
        attest_qty: int | float = 1,
    ) -> None:
        """Upsert the order's receipt row. `attempts` is omitted on purpose: a re-write
        must not reset a counter the retry path already advanced."""
        if book is None:
            return
        _write_receipt_row(
            book,
            {
                "client_order_id": cid,
                "trade_id": str(trade_id) if trade_id else None,
                "symbol": str(ticker).upper(),
                "side": "buy" if side == OrderSide.BUY else "sell",
                "ledger_signal": str(signal).upper(),
                "attest_qty": attest_qty,
                "venue_account": venue_account,
                "status": status,
                "kind": "trade",
                "order_id": order_id,
                "submitted_at": datetime.now(UTC).isoformat() if status != "DISABLED" else None,
            },
        )

    async def submit_limit_order(
        self,
        trade_id: UUID | str,
        ticker: str,
        quantity: int,
        signal: str,
        limit_price: float,
        agent_id: str,
        guard_sells: bool = True,
    ) -> dict[str, Any]:
        """Fire-and-forget DAY limit order submission to Alpaca.

        Tags the order with agent metadata (client_order_id) for audit filtering.
        Updates the trades row asynchronously after submission attempt.

        Every order is a one-share receipt. ``guard_sells`` is retained for callers
        that still pass it, but nothing is guarded or capped any more: at one share
        the position guard has nothing to protect, and a rejection is the evidence.
        """
        rounded_price = round(limit_price, 2)
        return await self._submit_order(
            trade_id=trade_id,
            ticker=ticker,
            quantity=quantity,
            signal=signal,
            agent_id=agent_id,
            guard_sells=guard_sells,
            build_request=lambda qty, side, cid: LimitOrderRequest(
                symbol=ticker,
                qty=qty,
                side=side,
                limit_price=rounded_price,
                time_in_force=TimeInForce.DAY,
                client_order_id=cid,
            ),
            log_description=f"limit @ ${rounded_price:.2f}",
        )

    async def _update_trade(
        self,
        trade_id: UUID | str,
        order_id: str | None,
        status: str,
        note: str | None = None,
    ) -> bool:
        """Update the trades row with Alpaca metadata (never downgrading FILLED)."""
        try:
            db = self._sb or get_db_client()
            if status in ("PENDING_OPEN", SUBMITTING, "SUBMITTED", "ERROR"):
                existing = await asyncio.to_thread(
                    lambda: db.table("trades").select("alpaca_status").eq("id", str(trade_id)).limit(1).execute()
                )
                rows = getattr(existing, "data", None)
                if (
                    isinstance(rows, list)
                    and rows
                    and isinstance(rows[0], dict)
                    and str(rows[0].get("alpaca_status") or "").upper() == "FILLED"
                ):
                    logger.info("[Alpaca] Preserving FILLED status on trade %s (ignoring %s)", trade_id, status)
                    return False
            payload: dict = {"alpaca_status": status}
            if status != "DISABLED":
                payload["alpaca_submitted_at"] = datetime.now(UTC).isoformat()
            if order_id:
                payload["alpaca_order_id"] = str(order_id)
            if note:
                payload["alpaca_note"] = note

            await asyncio.to_thread(lambda: db.table("trades").update(payload).eq("id", str(trade_id)).execute())
            return True
        except Exception as exc:
            logger.error(f"[Alpaca] Failed to update trade {trade_id} status: {exc}")
            return False

    async def submit_market_order(
        self,
        trade_id: UUID | str,
        ticker: str,
        quantity: int | float,
        signal: str,
        agent_id: str,
        time_in_force: TimeInForce = TimeInForce.DAY,
        guard_sells: bool = True,
        reference_price: float | None = None,
    ) -> dict[str, Any]:
        """Fire-and-forget market order submission to Alpaca (supports DAY, OPG, and GTC for crypto).

        Returns the outcome so the caller can record it against the ledger trade:
        ``{"status": SUBMITTED|REJECTED|ERROR|SKIPPED_NO_POSITION|DISABLED, "order_id": str|None}``.
        """
        effective_tif = (
            TimeInForce.GTC if ("/" in str(ticker or "") and time_in_force == TimeInForce.DAY) else time_in_force
        )
        return await self._submit_order(
            trade_id=trade_id,
            ticker=ticker,
            quantity=quantity,
            signal=signal,
            agent_id=agent_id,
            guard_sells=guard_sells,
            build_request=lambda qty, side, cid: MarketOrderRequest(
                symbol=ticker,
                qty=qty,
                side=side,
                time_in_force=effective_tif,
                client_order_id=cid,
            ),
            log_description=f"market ({effective_tif.value})",
            reference_price=reference_price,
        )

    async def cancel_open_orders_for_agent(self, agent_id: str, ticker: str | None = None) -> int:
        """Cancel open Alpaca orders belonging to a specific agent."""
        if not self._clients:
            return 0

        try:
            from alpaca.trading.enums import QueryOrderStatus
            from alpaca.trading.requests import GetOrdersRequest

            req = GetOrdersRequest(status=QueryOrderStatus.OPEN, symbols=[ticker] if ticker else None)
            cancelled_count = 0
            prefix = f"{agent_id}__"
            for label, client in self._clients.items():
                open_orders = await asyncio.to_thread(client.get_orders, filter=req)
                for order in open_orders:
                    client_id = getattr(order, "client_order_id", "") or ""
                    if client_id.startswith(prefix):
                        await asyncio.to_thread(client.cancel_order_by_id, order.id)
                        cancelled_count += 1
                        logger.info(
                            f"[Alpaca] Cancelled open order {order.id} for agent {agent_id} on {label} ({client_id})"
                        )
            return cancelled_count
        except Exception:
            logger.exception(f"[Alpaca] Failed to cancel open orders for agent {agent_id}")
            return 0

    def _get_supabase_position(self, ticker: str, agent_id: str) -> int:
        """Check Supabase portfolio_positions for a ticker held by an agent.

        Used as a fallback source of truth when Alpaca shows 0 shares for a SELL.
        Matches the agent_id to a portfolio via the portfolios table, then looks up
        the position quantity for the given ticker.
        """
        try:
            db = get_db_client()
            portfolio_res = db.table("portfolios").select("id").eq("owner_id", agent_id).execute()
            if not portfolio_res.data:
                logger.debug(f"[Alpaca] No portfolio found for agent '{agent_id}'")
                return 0
            portfolio_id = portfolio_res.data[0]["id"]
            pos_res = (
                db.table("portfolio_positions")
                .select("quantity")
                .eq("portfolio_id", portfolio_id)
                .eq("ticker", ticker)
                .execute()
            )
            if pos_res.data:
                qty = int(pos_res.data[0]["quantity"])
                logger.debug(f"[Alpaca] Supabase position for {ticker} (agent {agent_id}): {qty}")
                return qty
            return 0
        except Exception as exc:
            logger.warning(f"[Alpaca] Failed to query Supabase position for {ticker}: {exc}")
            return 0
