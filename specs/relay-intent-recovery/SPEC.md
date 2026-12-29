# Relay send-intent recovery on mark timeout

## Objective
Recover a trade broadcast when `mark_trade_broadcast_sending` commits server-side but the client sees an HTTP timeout, instead of letting the row expire as `delivery unknown: not re-sent`.

## Metric
`cd apps/engine && ./.venv/bin/python3 -m pytest notifications/test_relay.py -q` passes, including tests that a marked row is sent after `mark_sending` raises, and that an unconfirmed or re-claimed row is never sent.

## Invariants
- At-most-once per (economic event, channel): send only when every row is `sending` with `send_started_at` set and still carries this claim's `claimed_at`.
- Read-back failure falls back to the existing `error` path (loss, never duplicate).
- No SQL, migration, transport, or sweep change.

## Simplest Acceptable Version
On `mark_sending` `httpx.HTTPError`, poll the row state over the read path a few times; if all rows are marked by this claim, treat the intent as recorded and continue to send; otherwise keep the current `error` return.

## Non-goals
- Changing the sweep, the SQL RPCs, or the live-window policy.
- Re-sending rows already marked `failed`.

## Acceptance Criteria
- WHEN `mark_sending` raises and the read-back shows every row marked with our `claimed_at`, THE SYSTEM SHALL send once and mark it sent.
- WHEN `mark_sending` raises and the read-back shows an unmarked row, raises, or shows a different `claimed_at`, THE SYSTEM SHALL not call `transport.send` and SHALL return `error`.

## Permitted Paths
- `apps/engine/notifications/relay.py`
- `apps/engine/notifications/test_relay.py`
- `wiki/concepts/trade-broadcast-feed.md`
- `specs/relay-intent-recovery/SPEC.md`

## Forbidden Red-Line Paths
- `db/migrations/*`, `.github/workflows/*`

## Verification Commands
- `cd apps/engine && ./.venv/bin/python3 -m pytest notifications/test_relay.py -q`
- `./.agents/skills/verify/scripts/verify.sh --engine`
