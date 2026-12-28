"""Fee-aware fractional receipt sizing for 24/7 Alpaca spot crypto SELL orders."""

from __future__ import annotations

import asyncio
import logging
import math
from typing import Any

logger = logging.getLogger("engine")

# Fallback qty when no live reference_price is supplied (~$17 at $48.5k BTC; clears Alpaca's $10 min down to ~$28.6k).
DEFAULT_CRYPTO_ATTEST_QTY = 0.00035
# Target notional when reference_price is known (clears Alpaca's $10 min with fee headroom).
MIN_CRYPTO_ATTEST_NOTIONAL_USD = 12.0
_QTY_SCALE = 10**8


def compute_crypto_target_attest_qty(
    reference_price: float | None = None,
    fallback_qty: float = DEFAULT_CRYPTO_ATTEST_QTY,
    min_notional_usd: float = MIN_CRYPTO_ATTEST_NOTIONAL_USD,
) -> float:
    """Return an 8-decimal crypto receipt qty clearing ``min_notional_usd`` when price is known."""
    if (
        reference_price is not None
        and isinstance(reference_price, (int, float))
        and math.isfinite(float(reference_price))
        and float(reference_price) > 0
    ):
        qty = math.ceil((float(min_notional_usd) / float(reference_price)) * _QTY_SCALE) / _QTY_SCALE
        if qty > 0:
            return qty
    return fallback_qty


def resolve_crypto_sell_attest_qty(
    client: Any,
    ticker: str,
    cap: float = DEFAULT_CRYPTO_ATTEST_QTY,
) -> float:
    """Cap a crypto SELL receipt quantity to the venue's available base-asset balance.

    Alpaca deducts spot crypto fees from the bought base asset (e.g. a 0.0002 BTC BUY
    settles as ~0.0001995 BTC available), so requesting a fixed 0.0002 BTC on SELL
    fails with HTTP 403 ``insufficient balance``. Falls back to ``cap`` if the read
    fails or returns a non-numeric value (e.g. unconfigured test stub).
    """
    raw_sym = str(ticker).upper()
    compact = raw_sym.replace("/", "")
    # Alpaca's /v2/positions/{symbol} path is unencoded, so try compact 'BTCUSD' before 'BTC/USD'.
    candidates = [compact] if compact == raw_sym else [compact, raw_sym]

    for sym in candidates:
        try:
            pos = client.get_open_position(sym)
        except Exception as exc:
            text = str(exc).lower()
            if "position does not exist" in text or getattr(exc, "status_code", None) == 404:
                continue
            logger.warning("[Alpaca] Could not read crypto position %s for SELL receipt sizing: %s", sym, exc)
            return cap

        raw = getattr(pos, "qty_available", None)
        if raw is None:
            raw = getattr(pos, "qty", None)
        if not isinstance(raw, (int, float, str)):
            return cap
        try:
            available = float(raw)
        except (TypeError, ValueError):
            return cap
        if available > 0:
            floored = math.floor(min(cap, available) * _QTY_SCALE) / _QTY_SCALE
            return floored if floored > 0 else cap

    return cap


async def resolve_attest_qty(
    *,
    client: Any,
    ticker: str,
    is_crypto: bool,
    is_sell: bool,
    cap: float = DEFAULT_CRYPTO_ATTEST_QTY,
    reference_price: float | None = None,
) -> int | float:
    """Return 1 share for equities, min-notional crypto qty for BUY, or fee-adjusted balance for SELL."""
    if not is_crypto:
        return 1
    target_cap = compute_crypto_target_attest_qty(reference_price=reference_price, fallback_qty=cap)
    if not is_sell or client is None:
        return target_cap
    return await asyncio.to_thread(resolve_crypto_sell_attest_qty, client, ticker, target_cap)
