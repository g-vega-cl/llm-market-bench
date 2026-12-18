# Close flatten: hold a ticker until the picks exit legs are written

## Objective

The 2026-12-17 close flatten sold the primary's KRE share at 15:57:44 ET, eight seconds
before `sys-picks-*` wrote its exit legs (15:57:52), so the routed KRE SELL receipt hit
a flat account and Alpaca refused it `42210000 "asset KRE cannot be sold short"`.

## Simplest Acceptable Version

After the 15:57 ET picks exit hour, the flatten treats a ticker with an open
`sys-picks-*` entry leg (`BUY`/`SHORT`, `realized_pnl IS NULL`, stamped on a trading
session on or before today — the same set `execute_picks_exits` closes) as unsettled
and skips it on both accounts, the same way it already skips a leg whose receipt is not
written yet.

## Non-goals

- No flatten window change, no picks exit-hour change, no change to the side split.
- No change to `execute_picks_exits` (it still exits an entry whose receipt was REJECTED).
- No backfill or retry of a venue-REJECTED receipt.

## Acceptance Criteria

- WHEN the flatten runs at or after 15:57 ET and the ledger has an open `sys-picks-*` entry (`BUY`/`SHORT`, `realized_pnl IS NULL`) stamped on a trading session on or before today for a ticker, THE SYSTEM SHALL skip that ticker on both accounts.
- WHEN the open entry is stamped on a non-trading session (a phantom leg), THE SYSTEM SHALL NOT skip it — `execute_picks_exits` never closes that leg.
- WHEN the close has been written (entry `realized_pnl` set; exit leg present), THE SYSTEM SHALL fall back to the existing unsettled-leg rule and flatten once the exit receipt has a non-null status.
- WHEN the clock is before 15:57 ET (a half day), THE SYSTEM SHALL not treat open picks entries as a skip reason.
- WHEN the picks portfolio or open-leg read fails, THE SYSTEM SHALL skip the flatten pass (fail closed).

## Permitted Paths

- `apps/engine/execution/flatten.py`
- `apps/engine/tests/test_flatten_picks_race.py`
- `apps/engine/tests/test_receipt_routing.py` (fake support only)
- `apps/engine/tests/test_nonshortable_sell_routing.py` (fixture stamp only)

## Forbidden Red-Line Paths

- `db/migrations/*`, `.github/workflows/*`

## Verification Commands

- `cd apps/engine && ./.venv/bin/python3 -m pytest tests/test_flatten_picks_race.py tests/test_receipt_routing.py tests/test_nonshortable_sell_routing.py -q`
- `cd apps/engine && ./.venv/bin/python3 -m pytest -n 4 -q`
- `cd apps/engine && ./.venv/bin/python3 -m ruff check .`
- `cd apps/engine && ./.venv/bin/python3 wiki_lint.py`
