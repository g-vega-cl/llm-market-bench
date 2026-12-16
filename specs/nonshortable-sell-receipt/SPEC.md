# Non-shortable long exits: route the receipt to the long book

## Objective

A one-share `SELL` receipt for a non-shortable asset must fill — the 2026-12-16 close
sent four KRE exits to the sell-side account (no long there), and Alpaca refused each
with `42210000 asset "KRE" cannot be sold short`; the primary held the shares.

## Simplest Acceptable Version

Preflight `shortable` for a sell and send a non-shortable `SELL` to the primary account
(where the entry's `BUY` receipt bought the share). Make the flatten stop closing a
ticker while today's ledger still has a leg for it with no receipt, so the long is not
consumed before the exit receipts arrive.

## Non-goals

- No change to the side split for shortable assets: `BUY`/`COVER` primary, `SELL`/`SHORT` secondary.
- No shortability preflight added to the `drain_pending_receipts` SHORT path (existing triage item).
- No flatten window change, no retry of a venue-REJECTED receipt, no backfill.

## Acceptance Criteria

- WHEN a `SELL` receipt's asset is `shortable=false`, THE SYSTEM SHALL submit it on the primary client and stamp `venue_account` with the primary number.
- WHEN a `SELL` receipt's asset is shortable, THE SYSTEM SHALL keep the secondary account.
- WHEN a `SHORT` receipt's asset is not shortable, THE SYSTEM SHALL still record REJECTED with the preflight note and send no order.
- WHEN the flatten runs and today's ledger has a leg for a ticker with no receipt yet, THE SYSTEM SHALL skip that ticker on both accounts.
- The rule applies at all three choosers: `attest_trade`, `drain_pending_receipts`, `AlpacaBroker._submit_order`.

## Permitted Paths

- `apps/engine/execution/{venue_side,shortability,attestation,alpaca_broker,flatten}.py`
- `apps/engine/tests/test_nonshortable_sell_routing.py`
- `apps/engine/tests/test_receipt_routing.py`

## Forbidden Red-Line Paths

- `db/migrations/*`, `.github/workflows/*`

## Verification Commands

- `cd apps/engine && ./.venv/bin/python3 -m pytest tests/test_nonshortable_sell_routing.py tests/test_receipt_routing.py tests/test_attestation.py -q`
- `cd apps/engine && ./.venv/bin/python3 -m pytest -n 4 -q`
- `cd apps/engine && ./.venv/bin/python3 -m ruff check .`
- `cd apps/engine && ./.venv/bin/python3 scripts/wiki_lint.py`
