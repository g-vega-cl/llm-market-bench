"""eToro 2-sleeve trade mirror (gemini-flash-lite long-only + sys-max-pain intraday).

Runs exclusively from the MiniPC daemon so real eToro keys never leave the host.
Only touches positions recorded in public.etoro_orders; pre-existing personal eToro
positions are never modified or closed.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal
from typing import Any
from uuid import UUID, uuid5

from core.config import ETORO_PRIVATE_KEY, ETORO_PUBLIC_KEY, logger
from execution.etoro_client import EtoroClient, EtoroOrderStatus

# Named runtime constants (env vars carry secrets only — see concepts/env-vars-for-secrets-only).
# Flip ETORO_MODE to "real" only after reviewing Demo smoke test results.
ETORO_ENABLED = True
ETORO_MODE = "demo"
ETORO_MIRROR_START_AT = "2026-12-24T15:30:00+00:00"
ETORO_TRADE_FRESHNESS_MINUTES = 15

ETORO_SLEEVE_BUDGETS: dict[str, Decimal] = {
    "gemini-flash-lite": Decimal("1500.00"),
    "sys-max-pain": Decimal("1500.00"),
}
ETORO_SLEEVE_ALLOW_SHORTS: frozenset[str] = frozenset({"sys-max-pain"})
# eToro returned errorCode 797 ("User is blocked from CFD - opening position") on direct
# SPY short. Map intraday sys-max-pain shorts onto 1x real-equity inverse ETFs instead.
ETORO_SHORT_PROXY_MAP: dict[str, str] = {
    "SPY": "SH",
    "QQQ": "PSQ",
}

ETORO_MIN_ORDER_USD = Decimal("25.00")
ETORO_MAX_ORDER_USD = Decimal("1500.00")
ETORO_CASH_RESERVE_BUFFER_USD = Decimal("50.00")

_ETORO_NS = UUID("9f4c13b8-5e22-4f9d-8b5a-3c2a7d1e6f01")
_CENT = Decimal("0.01")
_UNIT_Q = Decimal("0.000001")


def _dec(val: Any, default: Decimal = Decimal("0")) -> Decimal:
    if val is None or val == "":
        return default
    return Decimal(str(val))


def build_etoro_client(mode: str | None = None) -> EtoroClient | None:
    """Construct an EtoroClient from env secrets, or return None when disabled/unconfigured."""
    if not ETORO_ENABLED:
        return None
    if not ETORO_PUBLIC_KEY or not ETORO_PRIVATE_KEY:
        logger.warning("[eToro] ETORO_PUBLIC_KEY / ETORO_PRIVATE_KEY missing; mirror disabled.")
        return None
    return EtoroClient(api_key=ETORO_PUBLIC_KEY, user_key=ETORO_PRIVATE_KEY, mode=mode or ETORO_MODE)


def _deterministic_request_id(mode: str, trade_id: str) -> str:
    return str(uuid5(_ETORO_NS, f"req|{mode}|{trade_id}"))


def _load_allowlisted_portfolios(sb: Any) -> dict[str, dict[str, Any]]:
    """Fail-closed lookup of allowlisted portfolio rows keyed by portfolio_id."""
    owners = sorted(ETORO_SLEEVE_BUDGETS.keys())
    resp = sb.table("portfolios").select("id,owner_id,total_equity,cash_balance").in_("owner_id", owners).execute()
    rows = getattr(resp, "data", None)
    if rows is None:
        raise RuntimeError("Failed to load allowlisted portfolios from DB")
    return {str(r["id"]): r for r in rows if r.get("owner_id") in ETORO_SLEEVE_BUDGETS}


def _existing_trade_ids(sb: Any, mode: str, trade_ids: list[str]) -> set[str]:
    if not trade_ids:
        return set()
    resp = sb.table("etoro_orders").select("trade_id").eq("mode", mode).in_("trade_id", trade_ids).execute()
    rows = getattr(resp, "data", None)
    if rows is None:
        raise RuntimeError("Failed to load existing etoro_orders")
    return {str(r["trade_id"]) for r in rows}


def _sleeve_deployed_usd(sb: Any, mode: str, owner_id: str) -> Decimal:
    resp = (
        sb.table("etoro_orders")
        .select("amount_usd,remaining_amount_usd,status")
        .eq("mode", mode)
        .eq("owner_id", owner_id)
        .eq("execution_action", "OPEN_LONG")
        .in_("status", ["SUBMITTING", "SUBMITTED", "FILLED"])
        .is_("closed_at", "null")
        .execute()
    )
    rows = getattr(resp, "data", None)
    if rows is None:
        raise RuntimeError(f"Failed to load deployed USD for {owner_id}")
    total = Decimal("0")
    for r in rows:
        rem = r.get("remaining_amount_usd")
        amt = rem if rem is not None else r.get("amount_usd")
        total += max(Decimal("0"), _dec(amt))
    return total.quantize(_CENT, rounding=ROUND_HALF_UP)


def _has_pending_open(
    sb: Any,
    *,
    mode: str,
    owner_id: str,
    source_ticker: str,
    entry_signal: str,
) -> bool:
    resp = (
        sb.table("etoro_orders")
        .select("id")
        .eq("mode", mode)
        .eq("owner_id", owner_id)
        .eq("source_ticker", source_ticker)
        .eq("source_signal", entry_signal)
        .eq("execution_action", "OPEN_LONG")
        .in_("status", [EtoroOrderStatus.SUBMITTING.value, EtoroOrderStatus.SUBMITTED.value])
        .is_("closed_at", "null")
        .execute()
    )
    rows = getattr(resp, "data", None)
    if rows is None:
        raise RuntimeError(f"Failed to check pending eToro opens for {owner_id}/{source_ticker}")
    return len(rows) > 0


def _load_open_managed_rows(
    sb: Any,
    *,
    mode: str,
    owner_id: str,
    source_ticker: str,
    entry_signal: str,
) -> list[dict[str, Any]]:
    resp = (
        sb.table("etoro_orders")
        .select("*")
        .eq("mode", mode)
        .eq("owner_id", owner_id)
        .eq("source_ticker", source_ticker)
        .eq("source_signal", entry_signal)
        .eq("execution_action", "OPEN_LONG")
        .eq("status", "FILLED")
        .is_("closed_at", "null")
        .order("created_at", desc=False)
        .execute()
    )
    rows = getattr(resp, "data", None)
    if rows is None:
        raise RuntimeError(f"Failed to load open managed eToro positions for {owner_id}/{source_ticker}")
    return [r for r in rows if r.get("etoro_position_id") is not None]


def _claim_order_row(sb: Any, row: dict[str, Any]) -> dict[str, Any] | None:
    """Insert an idempotent claim row before submitting to eToro; return None on duplicate."""
    try:
        resp = sb.table("etoro_orders").insert(row).execute()
        data = getattr(resp, "data", None) or []
        return data[0] if data else row
    except Exception as exc:
        if "duplicate" in str(exc).lower() or "unique" in str(exc).lower():
            logger.info("[eToro] Trade %s already claimed for mode=%s", row.get("trade_id"), row.get("mode"))
            return None
        raise


def _update_order_row(sb: Any, row_id: str, patch: dict[str, Any]) -> None:
    payload = {**patch, "updated_at": datetime.now(UTC).isoformat()}
    sb.table("etoro_orders").update(payload).eq("id", row_id).execute()


def _record_skipped(
    sb: Any,
    *,
    trade_id: str,
    mode: str,
    owner_id: str,
    source_ticker: str,
    source_signal: str,
    execution_ticker: str,
    execution_action: str,
    reason: str,
) -> None:
    _claim_order_row(
        sb,
        {
            "trade_id": trade_id,
            "mode": mode,
            "owner_id": owner_id,
            "source_ticker": source_ticker,
            "source_signal": source_signal,
            "execution_ticker": execution_ticker,
            "execution_action": execution_action,
            "x_request_id": _deterministic_request_id(mode, trade_id),
            "status": EtoroOrderStatus.SKIPPED.value,
            "error_message": reason[:240],
        },
    )


def _live_position_map(portfolio_snapshot: dict[str, Any]) -> dict[int, dict[str, Any]]:
    """Index live eToro positions by integer positionID (fail-closed on malformed payloads)."""
    if not isinstance(portfolio_snapshot, dict) or "positions" not in portfolio_snapshot:
        raise RuntimeError("Malformed eToro portfolio snapshot: missing positions key")
    positions = portfolio_snapshot["positions"]
    if not isinstance(positions, list):
        raise RuntimeError("Malformed eToro portfolio snapshot: positions is not a list")
    result: dict[int, dict[str, Any]] = {}
    for pos in positions:
        if not isinstance(pos, dict):
            raise RuntimeError("Malformed eToro portfolio snapshot: position entry is not an object")
        raw_pid = pos.get("positionID") if pos.get("positionID") is not None else pos.get("positionId")
        if raw_pid is None:
            raise RuntimeError("Malformed eToro portfolio snapshot: position missing positionID")
        result[int(raw_pid)] = pos
    return result


def _managed_open_value_usd(sb: Any, mode: str, live_positions: dict[int, dict[str, Any]]) -> Decimal:
    """Sum open value of Benchify-managed positions only (excludes personal eToro holdings)."""
    resp = (
        sb.table("etoro_orders")
        .select("etoro_position_id,amount_usd,remaining_amount_usd,status")
        .eq("mode", mode)
        .eq("execution_action", "OPEN_LONG")
        .in_("status", ["SUBMITTING", "SUBMITTED", "FILLED"])
        .is_("closed_at", "null")
        .execute()
    )
    rows = getattr(resp, "data", None)
    if rows is None:
        raise RuntimeError(f"Failed to load managed open eToro positions for mode={mode}")
    total = Decimal("0")
    for r in rows:
        raw_pid = r.get("etoro_position_id")
        if raw_pid is not None:
            pid = int(raw_pid)
            if pid in live_positions:
                total += max(Decimal("0"), _dec(live_positions[pid].get("amount")))
            elif r.get("status") != EtoroOrderStatus.FILLED.value:
                rem = r.get("remaining_amount_usd")
                total += max(Decimal("0"), _dec(rem if rem is not None else r.get("amount_usd")))
        elif r.get("status") != EtoroOrderStatus.FILLED.value:
            rem = r.get("remaining_amount_usd")
            total += max(Decimal("0"), _dec(rem if rem is not None else r.get("amount_usd")))
    return total.quantize(_CENT, rounding=ROUND_HALF_UP)


def _compute_open_amount_usd(
    *,
    owner_id: str,
    paper_notional: Decimal,
    paper_equity: Decimal,
    deployed_usd: Decimal,
    free_credit: Decimal,
    managed_open_value_usd: Decimal = Decimal("0"),
) -> tuple[Decimal, str | None]:
    sleeve_cap = ETORO_SLEEVE_BUDGETS[owner_id]
    if paper_equity <= Decimal("0") or paper_notional <= Decimal("0"):
        return Decimal("0"), "Non-positive paper equity or trade notional"
    sleeve_count = Decimal(max(1, len(ETORO_SLEEVE_BUDGETS)))
    live_sleeve_equity = min(sleeve_cap, max(Decimal("0"), (free_credit + managed_open_value_usd) / sleeve_count))
    weight = min(Decimal("1"), paper_notional / paper_equity)
    target = (live_sleeve_equity * weight).quantize(_CENT, rounding=ROUND_DOWN)
    sleeve_room = max(Decimal("0"), sleeve_cap - deployed_usd)
    spendable_credit = max(Decimal("0"), free_credit - ETORO_CASH_RESERVE_BUFFER_USD)
    amount = min(target, sleeve_room, spendable_credit, ETORO_MAX_ORDER_USD).quantize(_CENT, rounding=ROUND_DOWN)
    if amount < ETORO_MIN_ORDER_USD:
        return Decimal("0"), (
            f"Sized ${amount} below minimum ${ETORO_MIN_ORDER_USD} "
            f"(target=${target}, sleeve_eq=${live_sleeve_equity}, sleeve_room=${sleeve_room}, credit=${free_credit})"
        )
    return amount, None


def _handle_open_trade(
    sb: Any,
    client: Any,
    *,
    trade: dict[str, Any],
    portfolio: dict[str, Any],
    free_credit: Decimal,
    managed_open_value_usd: Decimal = Decimal("0"),
) -> tuple[str, Decimal, Decimal]:
    mode = client.mode
    trade_id = str(trade["id"])
    owner_id = str(portfolio["owner_id"])
    source_ticker = str(trade["ticker"]).strip().upper()
    signal = str(trade["signal"]).strip().upper()

    if signal == "SHORT":
        if owner_id not in ETORO_SLEEVE_ALLOW_SHORTS:
            _record_skipped(
                sb,
                trade_id=trade_id,
                mode=mode,
                owner_id=owner_id,
                source_ticker=source_ticker,
                source_signal=signal,
                execution_ticker=source_ticker,
                execution_action="OPEN_LONG",
                reason=f"Shorting disabled for sleeve {owner_id}",
            )
            return "skipped", free_credit, managed_open_value_usd
        exec_ticker = ETORO_SHORT_PROXY_MAP.get(source_ticker)
        if not exec_ticker:
            _record_skipped(
                sb,
                trade_id=trade_id,
                mode=mode,
                owner_id=owner_id,
                source_ticker=source_ticker,
                source_signal=signal,
                execution_ticker=source_ticker,
                execution_action="OPEN_LONG",
                reason=f"No inverse-ETF proxy configured for short {source_ticker}",
            )
            return "skipped", free_credit, managed_open_value_usd
    else:
        exec_ticker = source_ticker

    instrument_id = client.resolve_instrument_id(exec_ticker)
    if instrument_id is None:
        _record_skipped(
            sb,
            trade_id=trade_id,
            mode=mode,
            owner_id=owner_id,
            source_ticker=source_ticker,
            source_signal=signal,
            execution_ticker=exec_ticker,
            execution_action="OPEN_LONG",
            reason=f"Instrument {exec_ticker} not tradable on eToro",
        )
        return "skipped", free_credit, managed_open_value_usd

    deployed = _sleeve_deployed_usd(sb, mode, owner_id)
    paper_notional = _dec(trade.get("quantity")) * _dec(trade.get("price"))
    paper_equity = _dec(portfolio.get("total_equity"))
    amount_usd, skip_reason = _compute_open_amount_usd(
        owner_id=owner_id,
        paper_notional=paper_notional,
        paper_equity=paper_equity,
        deployed_usd=deployed,
        free_credit=free_credit,
        managed_open_value_usd=managed_open_value_usd,
    )
    if skip_reason is not None:
        _record_skipped(
            sb,
            trade_id=trade_id,
            mode=mode,
            owner_id=owner_id,
            source_ticker=source_ticker,
            source_signal=signal,
            execution_ticker=exec_ticker,
            execution_action="OPEN_LONG",
            reason=skip_reason,
        )
        return "skipped", free_credit, managed_open_value_usd

    req_id = _deterministic_request_id(mode, trade_id)
    claimed = _claim_order_row(
        sb,
        {
            "trade_id": trade_id,
            "mode": mode,
            "owner_id": owner_id,
            "source_ticker": source_ticker,
            "source_signal": signal,
            "execution_ticker": exec_ticker,
            "execution_action": "OPEN_LONG",
            "instrument_id": instrument_id,
            "x_request_id": req_id,
            "amount_usd": float(amount_usd),
            "remaining_amount_usd": float(amount_usd),
            "status": EtoroOrderStatus.SUBMITTING.value,
        },
    )
    if claimed is None:
        return "duplicate", free_credit, managed_open_value_usd

    try:
        res = client.open_long_by_amount(instrument_id=instrument_id, amount_usd=amount_usd, request_id=req_id)
    except Exception as exc:
        logger.exception("[eToro:%s] Failed OPEN %s for trade %s", mode, exec_ticker, trade_id)
        _update_order_row(
            sb,
            str(claimed["id"]),
            {"status": EtoroOrderStatus.ERROR.value, "error_message": str(exc)[:240]},
        )
        return "error", free_credit, managed_open_value_usd

    try:
        _update_order_row(
            sb,
            str(claimed["id"]),
            {
                "etoro_order_id": res.order_id,
                "status": res.status.value,
            },
        )
    except Exception:
        logger.critical(
            "[eToro:%s] Venue accepted OPEN %s (order_id=%s, trade_id=%s) but DB update failed; leaving SUBMITTING",
            mode,
            exec_ticker,
            res.order_id,
            trade_id,
            exc_info=True,
        )
        raise

    logger.info(
        "[eToro:%s] Submitted OPEN %s (%s %s) $%s -> order_id=%s",
        mode,
        exec_ticker,
        owner_id,
        signal,
        amount_usd,
        res.order_id,
    )
    return "submitted", max(Decimal("0"), free_credit - amount_usd), managed_open_value_usd + amount_usd


def _paper_remaining_qty(sb: Any, portfolio_id: str, ticker: str) -> Decimal:
    resp = (
        sb.table("portfolio_positions")
        .select("quantity")
        .eq("portfolio_id", portfolio_id)
        .eq("ticker", ticker)
        .execute()
    )
    rows = getattr(resp, "data", None)
    if rows is None:
        raise RuntimeError(f"Failed to read portfolio_positions for {portfolio_id}/{ticker}")
    if not rows:
        return Decimal("0")
    return max(Decimal("0"), _dec(rows[0].get("quantity")))


def _handle_close_trade(
    sb: Any,
    client: Any,
    *,
    trade: dict[str, Any],
    portfolio: dict[str, Any],
    now: datetime,
    live_positions: dict[int, dict[str, Any]],
) -> str:
    mode = client.mode
    trade_id = str(trade["id"])
    owner_id = str(portfolio["owner_id"])
    portfolio_id = str(portfolio["id"])
    source_ticker = str(trade["ticker"]).strip().upper()
    signal = str(trade["signal"]).strip().upper()
    entry_signal = "SHORT" if signal == "COVER" else "BUY"
    exec_ticker = ETORO_SHORT_PROXY_MAP.get(source_ticker, source_ticker) if signal == "COVER" else source_ticker

    if _has_pending_open(
        sb,
        mode=mode,
        owner_id=owner_id,
        source_ticker=source_ticker,
        entry_signal=entry_signal,
    ):
        logger.info(
            "[eToro:%s] Deferring %s %s for %s while matching OPEN_LONG settles",
            mode,
            signal,
            source_ticker,
            owner_id,
        )
        return "deferred"

    db_open_rows = _load_open_managed_rows(
        sb,
        mode=mode,
        owner_id=owner_id,
        source_ticker=source_ticker,
        entry_signal=entry_signal,
    )
    # Cross-check live eToro positions: if a managed positionID is gone on eToro
    # (closed manually in app / stopped out), reconcile it closed locally instead of sending a close.
    open_rows: list[dict[str, Any]] = []
    for row in db_open_rows:
        pos_id = int(row["etoro_position_id"])
        if pos_id in live_positions:
            open_rows.append(row)
        else:
            logger.info(
                "[eToro:%s] Managed position %s (%s %s) missing on eToro; marking closed locally",
                mode,
                pos_id,
                owner_id,
                source_ticker,
            )
            _update_order_row(
                sb,
                str(row["id"]),
                {"closed_at": now.isoformat(), "remaining_units": 0.0, "remaining_amount_usd": 0.0},
            )
    if not open_rows:
        _record_skipped(
            sb,
            trade_id=trade_id,
            mode=mode,
            owner_id=owner_id,
            source_ticker=source_ticker,
            source_signal=signal,
            execution_ticker=exec_ticker,
            execution_action="CLOSE_POSITION",
            reason=f"No live managed open eToro position for {owner_id}/{source_ticker} ({entry_signal})",
        )
        return "skipped"

    sold_qty = max(Decimal("0"), _dec(trade.get("quantity")))
    rem_qty = Decimal("0") if signal == "COVER" else _paper_remaining_qty(sb, portfolio_id, source_ticker)
    is_full_close = rem_qty <= Decimal("0") or sold_qty <= Decimal("0")
    sell_fraction = Decimal("1") if is_full_close else min(Decimal("1"), sold_qty / (sold_qty + rem_qty))

    submitted_any = False
    had_error = False
    for idx, open_row in enumerate(open_rows):
        leg_trade_id = trade_id if idx == 0 else str(uuid5(_ETORO_NS, f"close-leg|{trade_id}|{open_row['id']}"))
        req_id = _deterministic_request_id(mode, leg_trade_id)
        pos_id = int(open_row["etoro_position_id"])
        inst_id = int(open_row["instrument_id"])
        raw_rem_units = open_row.get("remaining_units")
        open_units = _dec(raw_rem_units if raw_rem_units is not None else open_row.get("units"))
        raw_rem_amt = open_row.get("remaining_amount_usd")
        open_amt = _dec(raw_rem_amt if raw_rem_amt is not None else open_row.get("amount_usd"))

        units_to_deduct: Decimal | None = None
        will_fully_close = True
        close_amount_usd = open_amt.quantize(_CENT, rounding=ROUND_HALF_UP)
        new_units = Decimal("0")
        new_amt = Decimal("0")
        if not is_full_close and open_units > Decimal("0"):
            deduct = (open_units * sell_fraction).quantize(_UNIT_Q, rounding=ROUND_HALF_UP)
            left_amt = (open_amt * (Decimal("1") - sell_fraction)).quantize(_CENT, rounding=ROUND_DOWN)
            if deduct > Decimal("0") and deduct < open_units and left_amt >= ETORO_MIN_ORDER_USD:
                units_to_deduct = deduct
                will_fully_close = False
                new_units = max(Decimal("0"), open_units - deduct).quantize(_UNIT_Q)
                new_amt = max(Decimal("0"), left_amt).quantize(_CENT)
                close_amount_usd = max(Decimal("0"), open_amt - new_amt).quantize(_CENT)

        claimed = _claim_order_row(
            sb,
            {
                "trade_id": leg_trade_id,
                "mode": mode,
                "owner_id": owner_id,
                "source_ticker": source_ticker,
                "source_signal": signal,
                "execution_ticker": str(open_row["execution_ticker"]),
                "execution_action": "CLOSE_POSITION",
                "instrument_id": inst_id,
                "x_request_id": req_id,
                "amount_usd": float(close_amount_usd),
                "units": float(units_to_deduct) if units_to_deduct is not None else float(open_units),
                "etoro_position_id": pos_id,
                "parent_order_row_id": str(open_row["id"]),
                "status": EtoroOrderStatus.SUBMITTING.value,
            },
        )
        if claimed is None:
            continue

        try:
            res = client.close_position(
                position_id=pos_id,
                instrument_id=inst_id,
                request_id=req_id,
                units_to_deduct=units_to_deduct,
            )
        except Exception as exc:
            had_error = True
            logger.exception("[eToro:%s] Failed CLOSE pos=%s for trade %s", mode, pos_id, trade_id)
            _update_order_row(
                sb,
                str(claimed["id"]),
                {"status": EtoroOrderStatus.ERROR.value, "error_message": str(exc)[:240]},
            )
            continue

        try:
            _update_order_row(
                sb,
                str(claimed["id"]),
                {"etoro_order_id": res.order_id, "status": res.status.value},
            )
            if will_fully_close:
                _update_order_row(
                    sb,
                    str(open_row["id"]),
                    {"closed_at": now.isoformat(), "remaining_units": 0.0, "remaining_amount_usd": 0.0},
                )
            else:
                _update_order_row(
                    sb,
                    str(open_row["id"]),
                    {"remaining_units": float(new_units), "remaining_amount_usd": float(new_amt)},
                )
        except Exception:
            logger.critical(
                "[eToro:%s] Venue accepted CLOSE pos=%s (order_id=%s, trade_id=%s) but DB update failed",
                mode,
                pos_id,
                res.order_id,
                trade_id,
                exc_info=True,
            )
            raise

        submitted_any = True
        logger.info(
            "[eToro:%s] Submitted CLOSE pos=%s (%s %s) units=%s -> order_id=%s",
            mode,
            pos_id,
            owner_id,
            signal,
            units_to_deduct or "FULL",
            res.order_id,
        )

    if submitted_any:
        return "submitted"
    return "error" if had_error else "skipped"


def mirror_recent_trades(
    sb: Any,
    client: Any,
    *,
    now: datetime | None = None,
    start_at: str = ETORO_MIRROR_START_AT,
    freshness_minutes: int = ETORO_TRADE_FRESHNESS_MINUTES,
) -> dict[str, int]:
    """Mirror recent allowlisted Benchify trades into eToro (demo or real)."""
    now = now or datetime.now(UTC)
    portfolios = _load_allowlisted_portfolios(sb)
    if not portfolios:
        return {"submitted": 0, "skipped": 0, "errors": 0}

    fresh_cutoff = (now - timedelta(minutes=freshness_minutes)).isoformat()
    effective_cutoff = max(fresh_cutoff, start_at)

    resp = (
        sb.table("trades")
        .select("id,portfolio_id,ticker,signal,quantity,price,executed_at")
        .in_("portfolio_id", list(portfolios.keys()))
        .gte("executed_at", effective_cutoff)
        .order("executed_at", desc=False)
        .execute()
    )
    trades = getattr(resp, "data", None)
    if trades is None:
        raise RuntimeError("Failed to query recent trades for eToro mirror")
    if not trades:
        return {"submitted": 0, "skipped": 0, "errors": 0}

    existing = _existing_trade_ids(sb, client.mode, [str(t["id"]) for t in trades])
    pending_trades = [t for t in trades if str(t["id"]) not in existing]
    if not pending_trades:
        return {"submitted": 0, "skipped": 0, "errors": 0}

    snapshot = client.get_portfolio()
    free_credit = _dec(snapshot.get("credit"))
    live_positions = _live_position_map(snapshot)
    managed_open_value_usd = _managed_open_value_usd(sb, client.mode, live_positions)
    counts = {"submitted": 0, "skipped": 0, "errors": 0}

    for trade in pending_trades:
        portfolio = portfolios.get(str(trade.get("portfolio_id")))
        if not portfolio:
            continue
        signal = str(trade.get("signal") or "").strip().upper()
        if signal in ("BUY", "SHORT"):
            outcome, free_credit, managed_open_value_usd = _handle_open_trade(
                sb,
                client,
                trade=trade,
                portfolio=portfolio,
                free_credit=free_credit,
                managed_open_value_usd=managed_open_value_usd,
            )
        elif signal in ("SELL", "COVER"):
            outcome = _handle_close_trade(
                sb,
                client,
                trade=trade,
                portfolio=portfolio,
                now=now,
                live_positions=live_positions,
            )
        else:
            continue

        if outcome == "submitted":
            counts["submitted"] += 1
        elif outcome == "skipped":
            counts["skipped"] += 1
        elif outcome == "error":
            counts["errors"] += 1

    return counts


from execution.etoro_ops import (  # noqa: E402, F401
    reconcile_pending_orders,
    run_demo_smoke,
    sync_initial_holdings,
)
