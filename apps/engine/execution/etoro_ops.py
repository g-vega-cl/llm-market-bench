"""eToro mirror operational helpers: pending-order reconciliation, initial sync, and Demo smoke test."""

from __future__ import annotations

import time
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import uuid5

from core.config import logger
from execution.etoro_client import EtoroOrderStatus


def _restore_parent_on_rejected_close(sb: Any, row: dict[str, Any]) -> None:
    """Restore parent OPEN_LONG row before marking CLOSE_POSITION REJECTED (fail-closed)."""
    from execution.etoro_mirror import _CENT, _UNIT_Q, _dec, _update_order_row

    parent_id = str(row["parent_order_row_id"])
    p_resp = sb.table("etoro_orders").select("*").eq("id", parent_id).execute()
    p_rows = getattr(p_resp, "data", None)
    if p_rows is None or not p_rows:
        raise RuntimeError(f"Failed to load parent etoro_orders row {parent_id} for rejected close")
    parent = p_rows[0]
    orig_units = _dec(parent.get("units"))
    cur_rem_units = _dec(parent.get("remaining_units"))
    close_units = _dec(row.get("units"))
    restored_units = min(orig_units, cur_rem_units + close_units) if orig_units > 0 else cur_rem_units + close_units
    orig_amt = _dec(parent.get("amount_usd"))
    cur_rem_amt = _dec(parent.get("remaining_amount_usd"))
    close_amt = _dec(row.get("amount_usd"))
    restored_amt = min(orig_amt, cur_rem_amt + close_amt) if orig_amt > 0 else cur_rem_amt + close_amt
    _update_order_row(
        sb,
        parent_id,
        {
            "closed_at": None,
            "remaining_units": float(restored_units.quantize(_UNIT_Q)),
            "remaining_amount_usd": float(restored_amt.quantize(_CENT)),
        },
    )


def reconcile_pending_orders(sb: Any, client: Any, *, now: datetime | None = None) -> dict[str, int]:
    """Poll eToro for SUBMITTED orders and advance them to FILLED or REJECTED."""
    from execution.etoro_mirror import _update_order_row

    _ = now
    resp = (
        sb.table("etoro_orders")
        .select("*")
        .eq("mode", client.mode)
        .eq("status", EtoroOrderStatus.SUBMITTED.value)
        .execute()
    )
    rows = getattr(resp, "data", None)
    if rows is None:
        raise RuntimeError("Failed to query pending etoro_orders")

    counts = {"filled": 0, "rejected": 0, "pending": 0, "errors": 0}
    for row in rows:
        oid = row.get("etoro_order_id")
        if oid is None:
            continue
        try:
            result = client.get_order(int(oid))
        except Exception:
            logger.exception("[eToro:%s] Order lookup failed for order_id=%s", client.mode, oid)
            counts["errors"] += 1
            continue

        if result.status == EtoroOrderStatus.FILLED:
            if row.get("execution_action") == "OPEN_LONG" and result.position_id is None:
                logger.error(
                    "[eToro:%s] OPEN_LONG order_id=%s reported FILLED without position_id; keeping SUBMITTED",
                    client.mode,
                    oid,
                )
                counts["errors"] += 1
                continue
            patch: dict[str, Any] = {"status": EtoroOrderStatus.FILLED.value}
            if result.position_id is not None:
                patch["etoro_position_id"] = result.position_id
            if result.fill_price is not None:
                patch["fill_price"] = float(result.fill_price)
            if result.units is not None:
                patch["units"] = float(result.units)
                if row.get("execution_action") == "OPEN_LONG":
                    patch["remaining_units"] = float(result.units)
            if result.amount_usd is not None and row.get("execution_action") == "OPEN_LONG":
                patch["amount_usd"] = float(result.amount_usd)
                patch["remaining_amount_usd"] = float(result.amount_usd)
            _update_order_row(sb, str(row["id"]), patch)
            counts["filled"] += 1
        elif result.status == EtoroOrderStatus.REJECTED:
            # Restore parent BEFORE marking the close row REJECTED so any DB failure
            # leaves the close row SUBMITTED for retry on the next tick.
            if row.get("execution_action") == "CLOSE_POSITION" and row.get("parent_order_row_id"):
                _restore_parent_on_rejected_close(sb, row)
            _update_order_row(
                sb,
                str(row["id"]),
                {
                    "status": EtoroOrderStatus.REJECTED.value,
                    "error_code": result.error_code,
                    "error_message": result.error_message,
                },
            )
            logger.error(
                "[eToro:%s] Order REJECTED order_id=%s code=%s msg=%s",
                client.mode,
                oid,
                result.error_code,
                result.error_message,
            )
            counts["rejected"] += 1
        else:
            counts["pending"] += 1
    return counts


def sync_initial_holdings(
    sb: Any,
    client: Any,
    *,
    owner_id: str,
    confirm: bool = False,
) -> dict[str, Any]:
    """Preview (or execute with confirm=True) a one-time sync of an existing long sleeve."""
    from execution.etoro_mirror import (
        _ETORO_NS,
        ETORO_SLEEVE_BUDGETS,
        _compute_open_amount_usd,
        _dec,
        _handle_open_trade,
        _live_position_map,
        _load_allowlisted_portfolios,
        _managed_open_value_usd,
        _sleeve_deployed_usd,
    )

    if owner_id not in ETORO_SLEEVE_BUDGETS:
        raise ValueError(f"Owner '{owner_id}' is not in ETORO_SLEEVE_BUDGETS")
    portfolios = _load_allowlisted_portfolios(sb)
    portfolio = next((p for p in portfolios.values() if p.get("owner_id") == owner_id), None)
    if not portfolio:
        raise ValueError(f"Portfolio row not found for owner '{owner_id}'")

    pos_resp = (
        sb.table("portfolio_positions")
        .select("ticker,quantity,average_cost_basis")
        .eq("portfolio_id", str(portfolio["id"]))
        .execute()
    )
    holdings = getattr(pos_resp, "data", None)
    if holdings is None:
        raise RuntimeError(f"Failed to load portfolio_positions for {owner_id}")
    paper_equity = _dec(portfolio.get("total_equity"))
    snapshot = client.get_portfolio()
    free_credit = _dec(snapshot.get("credit"))
    live_positions = _live_position_map(snapshot)
    managed_open_value_usd = _managed_open_value_usd(sb, client.mode, live_positions)
    deployed = _sleeve_deployed_usd(sb, client.mode, owner_id)

    planned: list[dict[str, Any]] = []
    submitted = 0
    skipped = 0
    for h in holdings:
        ticker = str(h["ticker"]).strip().upper()
        qty = _dec(h.get("quantity"))
        cost = _dec(h.get("average_cost_basis"))
        if qty <= Decimal("0") or cost <= Decimal("0"):
            continue
        paper_notional = qty * cost
        amount_usd, reason = _compute_open_amount_usd(
            owner_id=owner_id,
            paper_notional=paper_notional,
            paper_equity=paper_equity,
            deployed_usd=deployed,
            free_credit=free_credit,
            managed_open_value_usd=managed_open_value_usd,
        )
        sync_trade_id = str(uuid5(_ETORO_NS, f"initial-sync|{client.mode}|{owner_id}|{ticker}"))
        planned.append(
            {
                "ticker": ticker,
                "trade_id": sync_trade_id,
                "amount_usd": float(amount_usd),
                "skip_reason": reason,
            }
        )
        if not confirm:
            deployed += amount_usd
            free_credit = max(Decimal("0"), free_credit - amount_usd)
            managed_open_value_usd += amount_usd
            continue

        fake_trade = {
            "id": sync_trade_id,
            "portfolio_id": str(portfolio["id"]),
            "ticker": ticker,
            "signal": "BUY",
            "quantity": float(qty),
            "price": float(cost),
        }
        outcome, free_credit, managed_open_value_usd = _handle_open_trade(
            sb,
            client,
            trade=fake_trade,
            portfolio=portfolio,
            free_credit=free_credit,
            managed_open_value_usd=managed_open_value_usd,
        )
        if outcome == "submitted":
            submitted += 1
            deployed += amount_usd
        elif outcome == "skipped":
            skipped += 1

    return {
        "mode": client.mode,
        "owner_id": owner_id,
        "confirm": confirm,
        "planned": planned,
        "submitted": submitted,
        "skipped": skipped,
    }


def run_demo_smoke(client: Any, amount_usd: Decimal = Decimal("100.00")) -> dict[str, Any]:
    """Run a live open/fill/close smoke test strictly against eToro Demo."""
    from execution.etoro_mirror import _ETORO_NS

    if getattr(client, "mode", None) != "demo":
        raise ValueError("Refusing to run smoke test outside 'demo' mode")

    results: list[dict[str, Any]] = []
    for label, symbol in (("AAPL_LONG", "AAPL"), ("SPY_SHORT_PROXY_SH", "SH")):
        iid = client.resolve_instrument_id(symbol)
        if iid is None:
            raise RuntimeError(f"Could not resolve instrument_id for {symbol}")
        open_res = client.open_long_by_amount(
            instrument_id=iid,
            amount_usd=amount_usd,
            request_id=str(uuid5(_ETORO_NS, f"smoke-open|{label}|{time.time_ns()}")),
        )
        final_res = open_res
        if open_res.order_id is not None:
            for _ in range(8):
                time.sleep(1.5)
                final_res = client.get_order(open_res.order_id)
                if final_res.status in (EtoroOrderStatus.FILLED, EtoroOrderStatus.REJECTED):
                    break
        close_oid = None
        if final_res.status == EtoroOrderStatus.FILLED and final_res.position_id is not None:
            close_res = client.close_position(
                position_id=final_res.position_id,
                instrument_id=iid,
                request_id=str(uuid5(_ETORO_NS, f"smoke-close|{label}|{final_res.position_id}")),
            )
            close_oid = close_res.order_id
        results.append(
            {
                "label": label,
                "symbol": symbol,
                "instrument_id": iid,
                "open_order_id": open_res.order_id,
                "status": final_res.status.value,
                "position_id": final_res.position_id,
                "fill_price": float(final_res.fill_price) if final_res.fill_price is not None else None,
                "units": float(final_res.units) if final_res.units is not None else None,
                "close_order_id": close_oid,
                "error_code": final_res.error_code,
                "error_message": final_res.error_message,
            }
        )
    return {"mode": "demo", "legs": results}
