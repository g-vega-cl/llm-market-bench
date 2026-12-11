# close-check-honesty

## Objective

Make the two close-check FAILs of 2026-12-11 stop being silent: a receipt must exist before
its order is sent (no second order for one trade), the flatten must say why it declined, and
the domain watch must not report a bootstrap outage as a dead domain.

## Simplest Acceptable Version

Claim the `order_attestations` row before submitting (`SUBMITTING`), refuse when the claim is
lost, attest under the lane's own `owner_id` so both callers build one `client_order_id`, log
the flatten's decline reasons, and fall back to the registry RDAP endpoint.

## Non-goals

- No DB migration, no new RPC, no red-line file (`db/migrations/*`), no schema change.
- No retry/requeue of a failed order (standing non-goal).
- No order is placed, cancelled or resized by this change; no historical row is rewritten.
- The fill for a duplicate already sent stays as it is: the receipt book records it, nothing repairs it.

## Acceptance Criteria

- WHEN two callers attest one trade, THE SYSTEM SHALL submit at most one venue order and the
  loser SHALL return `skipped="already_claimed"` without calling the venue.
- WHEN `attest_trade` submits an order, THE SYSTEM SHALL have written the receipt row first,
  and SHALL resolve the shared archive client when a caller passes none (a lane must not send
  an order it cannot record).
- WHEN two callers both read an `ERROR` receipt and retry it, THE SYSTEM SHALL let exactly one
  claim it (conditional update on `status='ERROR'`), because `ERROR` can hide a venue timeout.
- WHEN the unattested sweep attests a lane leg, THE SYSTEM SHALL build the same
  `client_order_id` the lane builds (portfolio `owner_id`), and SHALL skip the leg when the
  owner cannot be resolved rather than attest under the portfolio uuid.
- WHEN the maintenance loop ticks past the close with no flatten receipt for the day,
  THE SYSTEM SHALL log one warning naming the window it missed; a restart cannot produce that
  warning for a day whose flatten rows exist.
- WHEN the close check finds no flatten rows, THE SYSTEM SHALL print how many venue positions
  (the primary's count when no secondary is configured) are still open, SHALL report an
  unreadable count on either side as unreadable, SHALL pass only when the book is flat, and
  SHALL alert on today's trade receipts claimed but never submitted after 10 minutes.
- WHEN the RDAP bootstrap has no expiration date, THE SYSTEM SHALL ask the registry directly
  and SHALL print `UNKNOWN` (not `FAILED`) only when both are unreachable.
- WHEN this branch is on `main`, the daily 09:00 Hermes job SHALL execute the repo copy of the
  domain watch (the launcher prefers it and falls back to its inline body until then).

## Permitted Paths

- `apps/engine/execution/receipt_book.py`, `apps/engine/execution/attestation.py`
- `apps/engine/execution/test_receipt_book.py`, `apps/engine/tests/test_attestation.py`
- `apps/engine/tests/test_receipt_routing.py`, `apps/engine/tests/test_receipt_truth.py`
- `apps/engine/recipes/receipt_flatten.py`, `apps/engine/recipes/test_receipt_flatten_logging.py`
- `apps/engine/recipes/conftest.py`
- `apps/engine/scripts/trade_watch.py`, `apps/engine/scripts/test_trade_watch_predicates.py`
- `apps/engine/scripts/domain_expiry.py`, `apps/engine/scripts/domain_expiry.sh`,
  `apps/engine/scripts/test_domain_expiry.py`
- `specs/close-check-honesty/SPEC.md`
- `wiki/concepts/external-order-attestation.md`, `wiki/concepts/state-machines.md`,
  `wiki/entities/triage-inbox.md`

## Forbidden Red-Line Paths

- `db/migrations/*`, `.github/workflows/*`, `apps/engine/gate_policies.py`,
  `apps/engine/autoresearch/*`

## Verification Commands

- `cd apps/engine && ./.venv/bin/python3 -m pytest -n 4 -q`
- `cd apps/engine && ./.venv/bin/python3 -m ruff check .`
- `cd apps/engine && ./.venv/bin/python3 -m ruff format --check .`
- `./apps/engine/.venv/bin/python3 apps/engine/wiki_lint.py`
