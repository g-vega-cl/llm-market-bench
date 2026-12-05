"""Which account a receipt goes to — the one place that decides.

Alpaca refuses a second order for a symbol when an opposite-side order is still open
on the *same account* (40310000 "potential wash trade detected"), and paper market
orders stay live for a couple of seconds. Two ledger decisions for one symbol in the
same tick therefore collide unless the buys and the sells are physically separated.

So the side of the order picks the account:

* ``BUY`` / ``LONG`` / ``COVER`` → the **primary** paper account.
* ``SELL`` / ``SHORT`` / ``EXIT`` → the **secondary** paper account.

This module exists on its own because ``execution.attestation`` already imports
``execution.alpaca_broker``; putting the mapper in either one and importing it from
the other would be an import cycle. Both import from here instead, so the account
choice and the venue side can never disagree.
"""

from __future__ import annotations

PRIMARY = "primary"
SECONDARY = "secondary"

_BUY_SIGNALS = frozenset({"BUY", "COVER", "LONG"})
_SELL_SIGNALS = frozenset({"SELL", "SHORT", "EXIT"})


def venue_side(signal: str) -> str:
    """Map a ledger signal onto the venue's ``buy``/``sell`` vocabulary.

    Total over the signals the engine emits and deliberately partial elsewhere: an
    unknown signal raises rather than guessing a side, because a guess would place an
    order nobody planned.
    """
    sig = (signal or "").upper().strip()
    if sig in _BUY_SIGNALS:
        return "buy"
    if sig in _SELL_SIGNALS:
        return "sell"
    raise ValueError(f"Unknown ledger signal {signal!r}: no venue side to attest")


def account_for(signal: str) -> str:
    """The account label a receipt for ``signal`` must be sent to."""
    return PRIMARY if venue_side(signal) == "buy" else SECONDARY


def account_for_side(side: str) -> str:
    """The account label for an already-resolved venue side (``buy``/``sell``)."""
    normalised = (side or "").lower().strip()
    if normalised not in ("buy", "sell"):
        raise ValueError(f"Unknown venue side {side!r}")
    return PRIMARY if normalised == "buy" else SECONDARY
