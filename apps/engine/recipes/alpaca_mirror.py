"""Receipt book for live strategy-recipe fills.

`public.strategy_recipes` (paper_cash / paper_positions / paper_trades) stays the
source of truth for size and cash. The Alpaca paper account is an external receipt:
one 1-share market order per fill, tagged with a `client_order_id` that names the
recipe, the ticker, the action and the slot. It is never a position mirror, so a
recipe that trades 2,000 shares still sends one share to the venue.

One paper account is shared with every `sys-*` portfolio and the live SPY trader.
Because receipts are one share and direction-only, two lanes trading the same ticker
can no longer cap, cancel or short each other: each trade gets its own order, and the
account's net position is flattened inside the closing window.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from core.config import logger
from execution.alpaca_broker import AlpacaBroker
from execution.attestation import attest_trade


def _ticker_of(position: dict[str, Any]) -> str:
    return str(position.get("ticker", "")).upper().strip()


def _whole_shares(position: dict[str, Any]) -> int:
    try:
        return int(float(position.get("shares") or 0))
    except (TypeError, ValueError):
        return 0


def position_snapshot(state: Any) -> dict[str, int]:
    """Snapshot ticker -> whole share count before a portfolio step."""
    return {_ticker_of(p): _whole_shares(p) for p in state.positions if _ticker_of(p)}


def compute_fills(before: dict[str, int], state: Any) -> list[dict[str, Any]]:
    """Derive this turn's fills from a position snapshot diff (entries and full exits).

    ``shares`` is the ledger's real size and is kept for the trace only; the venue
    receipt is always one share.
    """
    after = position_snapshot(state)
    fills: list[dict[str, Any]] = []
    for ticker, shares in before.items():
        if ticker not in after and shares > 0:
            fills.append({"action": "SELL", "ticker": ticker, "shares": int(shares)})
    for ticker, shares in after.items():
        delta = shares - int(before.get(ticker, 0))
        if delta > 0 and shares > 0:
            fills.append({"action": "BUY", "ticker": ticker, "shares": delta})
    for ticker, shares in after.items():
        if ticker not in before and shares < 0:
            fills.append({"action": "SHORT", "ticker": ticker, "shares": abs(int(shares))})
    return sorted(fills, key=lambda f: (f["action"] != "SELL", f["ticker"]))


async def mirror_recipe_fills(
    *,
    recipe_id: str,
    slot_label: str,
    slot_key: str,
    before: dict[str, int],
    state: Any,
    broker: Any | None = None,
) -> list[dict[str, Any]]:
    """Send one 1-share receipt per fill.

    Returns one result dict per fill: ``{action, ticker, shares, status, order_id,
    client_order_id}``. Never raises: broker errors are logged and reported as
    ``status='ERROR'``, because the ledger is already committed.

    The account is chosen by the fill's side inside ``attest_trade``; this module never
    builds a client of its own, so a recipe receipt cannot land on the wrong account.
    """
    fills = compute_fills(before, state)
    if not fills:
        return []

    broker = broker if broker is not None else AlpacaBroker()
    if not getattr(broker, "clients", None):
        logger.debug("[Alpaca] Receipt book disabled; skipping %d fill(s)", len(fills))
        return []

    lane = f"recipe-{recipe_id[:8]}"
    results: list[dict[str, Any]] = []
    for fill in fills:
        result = await attest_trade(
            lane=lane,
            ticker=fill["ticker"],
            signal=fill["action"],
            suffix=slot_key,
            broker=broker,
        )
        logger.info(
            "[Alpaca] Recipe %s receipt %s %s (order %s, status %s)",
            lane,
            fill["action"],
            fill["ticker"],
            result.get("order_id"),
            result.get("status"),
        )
        results.append(
            {
                **fill,
                "qty": 1,
                "status": result.get("status"),
                "order_id": result.get("order_id"),
                "client_order_id": result.get("client_order_id"),
            }
        )
    return results


def record_mirror_status(state: Any, results: list[dict[str, Any]], *, slot_label: str) -> None:
    """Stamp broker metadata onto the open position (BUY/SHORT) or closed trade (SELL/COVER)."""
    if not results:
        return
    stamp = datetime.now(UTC).isoformat()
    openings = {r["ticker"]: r for r in results if r["action"] in ("BUY", "SHORT")}
    closings = {r["ticker"]: r for r in results if r["action"] in ("SELL", "COVER")}
    for position in state.positions:
        result = openings.get(_ticker_of(position))
        if result:
            position["alpaca_status"] = result["status"]
            position["alpaca_order_id"] = result["order_id"]
            position["alpaca_client_order_id"] = result.get("client_order_id")
            position["alpaca_submitted_at"] = stamp
    for trade in reversed(state.trades):
        if trade.get("exit_time") != slot_label:
            continue
        result = closings.get(str(trade.get("ticker", "")).upper().strip())
        if result:
            trade["alpaca_status"] = result["status"]
            trade["alpaca_order_id"] = result["order_id"]
            trade["alpaca_client_order_id"] = result.get("client_order_id")
            trade["alpaca_submitted_at"] = stamp
