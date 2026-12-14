"""The picks lane's venue seam: one inline 1-share receipt per leg, long or short.

Long entries used to go through `AlpacaBroker.submit_limit_order` at the analysis
price, which left three GOOGL receipts unfilled all session (2026-12-14: limit 266.15,
last 267.03) while the exit still traded. Every leg now attests through `attest_trade`'s
market order so the evidence matches the rule the rest of the engine follows.
"""

from __future__ import annotations

from typing import Any

from core.config import logger


async def _attest_legs(legs: list[dict[str, Any]], owner_id: str, sides: set[str], sb: Any = None) -> None:
    """Send the receipt for the legs whose side is in ``sides``."""
    from execution.attestation import attest_trade

    for leg in legs:
        if leg.get("side") not in sides or not leg.get("trade_id"):
            continue
        try:
            await attest_trade(
                lane=owner_id,
                ticker=leg["ticker"],
                signal="BUY" if leg["side"] == "LONG" else leg["side"],
                trade_id=leg["trade_id"],
                sb=sb,
            )
        except Exception:
            logger.exception(f"[{owner_id}] Receipt failed for {leg['side']} {leg['ticker']}")


async def _mirror_long_legs_to_alpaca(legs: list[dict[str, Any]], owner_id: str) -> None:
    """Attest long legs like every other lane; failures never block DB truth."""
    await _attest_legs(legs, owner_id, {"LONG"})
