# Close, flatten and receipt hardening (2026-12-14 session audit)

## Objective

Close the four evidence gaps the 2026-12-14 audit found in the one-share receipt book:
the flatten crossed the bell, picks long entries used a limit order, the close alert
re-sent, and non-shortable SHORTs went to the venue first.

## Simplest Acceptable Version

Time-box each flatten pass and run both accounts in parallel; attest picks longs through
`attest_trade`; skip a symbol with a receipt from the last 60 s; dedupe mirror alerts by
their leg set; preflight `shortable` for SHORT; batch reconciler upserts and raise the
sync timeout.

## Non-goals

- Full-notional mirroring, per-lane accounts, retrying a venue-REJECTED receipt.
- Backfilling any historical row.

## Acceptance Criteria

- WHEN the flatten clock reaches `close - 2s`, THE SYSTEM SHALL submit no further order.
- WHEN an account has a trade receipt for a symbol from the last 60 s, THE SYSTEM SHALL NOT flatten that symbol.
- WHEN picks open a LONG leg, THE SYSTEM SHALL send the 1-share market receipt with `signal=BUY`.
- WHEN a mirror alert was sent naming the same trade ids, THE SYSTEM SHALL NOT enqueue another row.
- WHEN the venue says a SHORT's asset is not shortable, THE SYSTEM SHALL record REJECTED without an order call.
- WHEN the reconciler writes attestations, THE SYSTEM SHALL send at most 200 rows per request.

## Permitted Paths

- `apps/engine/execution/{flatten,receipt_loop,mirror_alerts,picks_mirror,attestation}.py`
- `apps/engine/audit/attestation_reconciler.py`
- `scripts/install-sync-alpaca-units.sh`
- `apps/web/src/features/portfolios/components/TradesTable.{tsx,test.tsx}`
- Colocated `test_*.py`

## Verification Commands

- `cd apps/engine && ./.venv/bin/python3 -m pytest -n 4 -q`
- `cd apps/engine && ./.venv/bin/python3 -m ruff check . && ./.venv/bin/python3 -m ruff format --check .`
- `pnpm biome check --write . && pnpm run typecheck`
- `cd apps/web && pnpm vitest run src/features/portfolios/components/TradesTable.test.tsx`
- `cd apps/engine && ./.venv/bin/python3 scripts/wiki_lint.py`
