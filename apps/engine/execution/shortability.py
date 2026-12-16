"""Whether the venue will let an account sell a ticker it does not hold.

A one-share receipt is a market order in the trade's direction. A sell on an account
that has no long is an opening short, and Alpaca refuses a non-shortable asset with
``42210000`` ("asset X cannot be sold short"). Read the venue's own asset record once
per sell, before the receipt is routed or sent.
"""

from __future__ import annotations

from typing import Any

from core.config import logger


def not_shortable(client: Any, ticker: str) -> bool:
    """True only when the venue says the asset cannot be shorted right now.

    A read failure is not a verdict: fall through and let the venue answer (it will
    reject a non-shortable asset with 42210000, which is the record we want if the
    check is unavailable).
    """
    getter = getattr(client, "get_asset", None)
    if getter is None:
        return False
    try:
        asset = getter(ticker)
    except Exception:
        logger.warning("[Alpaca] Shortability preflight could not read %s; letting the venue decide", ticker)
        return False
    shortable = getattr(asset, "shortable", None)
    if shortable is None:
        return False
    return not bool(shortable)
