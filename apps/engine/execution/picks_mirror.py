"""The picks lane's two venue seams: the long limit order and the inline receipt."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from core.config import logger


async def _attest_legs(legs: list[dict[str, Any]], owner_id: str, sides: set[str], sb: Any = None) -> None:
    """Send the receipt for legs that do not mirror at insert (SHORT entries, every exit)."""
    from execution.attestation import attest_trade

    for leg in legs:
        if leg.get("side") not in sides or not leg.get("trade_id"):
            continue
        try:
            await attest_trade(
                lane=owner_id,
                ticker=leg["ticker"],
                signal=leg["side"],
                trade_id=leg["trade_id"],
                sb=sb,
            )
        except Exception:
            logger.exception(f"[{owner_id}] Receipt failed for {leg['side']} {leg['ticker']}")


async def _mirror_long_legs_to_alpaca(legs: list[dict[str, Any]], owner_id: str) -> None:
    """Mirror long legs to the Alpaca paper book; failures never block DB truth."""
    from core.config import ALPACA_API_KEY, ALPACA_SECRET_KEY

    if not (ALPACA_API_KEY and ALPACA_SECRET_KEY):
        return
    try:
        from execution.alpaca_broker import AlpacaBroker

        broker = AlpacaBroker()
        for leg in legs:
            if leg["side"] != "LONG" or not leg.get("trade_id"):
                continue
            await broker.submit_limit_order(
                trade_id=UUID(str(leg["trade_id"])),
                ticker=leg["ticker"],
                quantity=int(leg["quantity"]),
                signal="BUY",
                limit_price=round(float(leg["entry_price"]), 2),
                agent_id=owner_id,
            )
    except Exception:
        logger.exception(f"Alpaca mirror error during picks entry for {owner_id}")
