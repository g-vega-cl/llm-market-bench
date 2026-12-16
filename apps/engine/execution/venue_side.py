"""Which account a receipt goes to — the one place that decides.

Alpaca refuses a second order for a symbol when an opposite-side order is still open
on the *same account* (40310000 "potential wash trade detected"), and paper market
orders stay live for a couple of seconds. Two ledger decisions for one symbol in the
same tick therefore collide unless the buys and the sells are physically separated.

So the side of the order picks the account:

* ``BUY`` / ``LONG`` / ``COVER`` → the **primary** paper account.
* ``SELL`` / ``SHORT`` / ``EXIT`` → the **secondary** paper account.

One exception: a long exit (``SELL`` / ``EXIT``) on an asset the venue will not short
(Alpaca ``42210000`` "asset X cannot be sold short") goes to the primary instead — the
only account holding the long that sale closes, since a sell on the secondary would be
an opening short. ``account_for(signal, can_short=False)``.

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
# Sells that close a long rather than open a short: a non-shortable asset can only be
# sold from the account holding the long.
_LONG_EXITS = frozenset({"SELL", "EXIT"})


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


def account_for(signal: str, *, can_short: bool = True) -> str:
    """The account label a receipt for ``signal`` must be sent to.

    A long exit on an asset the venue will not short cannot fill on the sell-side
    account — that account holds no long, so the sell is an opening short and Alpaca
    refuses it (42210000). Send it to the primary, the long book that holds the share
    the entry's BUY receipt bought.
    """
    if venue_side(signal) == "buy":
        return PRIMARY
    if not can_short and (signal or "").upper().strip() in _LONG_EXITS:
        return PRIMARY
    return SECONDARY


def account_for_side(side: str) -> str:
    """The account label for an already-resolved venue side (``buy``/``sell``)."""
    normalised = (side or "").lower().strip()
    if normalised not in ("buy", "sell"):
        raise ValueError(f"Unknown venue side {side!r}")
    return PRIMARY if normalised == "buy" else SECONDARY
