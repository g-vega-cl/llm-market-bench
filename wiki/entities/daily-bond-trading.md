---
tags: [entity, engine, execution, bond, tlt, trading]
category: entity
---

# Daily Bond Trading (TLT)

The TLT daily lane is a **configuration of the shared session executor**, not a module of its own: `apps/engine/execution/daily_session_orders.py` holds `TLT_LANE` next to `SPY_LANE`, and the daemon's session loop runs both. It holds a duration position from 09:31 ET to 15:50 ET, priced off one live quote each way.

Until 2026-12-04 this was a standalone module (`execution/daily_bond_trading.py`) that priced entries off a pre-market quote and then had the whole day deleted and rebuilt from OHLC after the close. That is gone: `execute_daily_bond_moo_entries`, `execute_daily_bond_close_exits` and `execute_system_daily_bond_close_trade` no longer exist.

## Lane configuration

| field | value |
| :--- | :--- |
| ticker | `TLT` |
| owner prefix | `sys-daily-tlt-close-` |
| entry | `open + 1m` (09:31 ET), window `[09:31, 09:36)` |
| exit | `close − 10m` (15:50 ET), stamped with the instant it actually ran |
| pricing | `MarketDataManager.get_fresh_quote("TLT")` at the instant of the order |
| broker mirror | none at insert — every leg is stamped `NO_MIRROR`; the attestation drain still sends each one as a 1-share venue receipt, which is the house policy for every unmapped lane |
| model allowlist | none: every `daily_predictions` row for TLT is traded unless the direction is HOLD |

Sizing is 100% of portfolio cash: `shares = int(cash // price)`. `UP` buys a long and writes a `portfolio_positions` row; `DOWN` writes a virtual `SHORT` trade with no position row, the same convention the SPY lane uses for shorts.

## What the lane guarantees

- **The price is one we acted on.** No `get_daily_session_open_price` fallback, so a pre-market print cannot leak into the ledger — the defect that stamped `80.36` against a `79.75` open.
- **Cash moves at entry.** The old pre-market path moved no money and wrote no position, so a portfolio showed a position it never paid for.
- **The ledger is written once.** Deterministic leg ids (`leg_trade_id`) mean a second writer — a manual `daily-trade` dispatch racing the daemon — collides on the primary key instead of buying twice.
- **An interrupted close is recoverable, not guessed.** The exit row carries a `session-exit:credit-pending` marker until the cash lands, so the next tick can tell "sold and paid" from "sold, never credited" and only credits once.
- **A missed exit is recoverable.** The next 09:31 settles a stale leg before entering, writing the `SELL`/`COVER` row the missing close never produced.

## Portfolios & owner IDs

One portfolio per model under `SYS_DAILY_TLT_CLOSE_OWNER_PREFIX = "sys-daily-tlt-close-"` (defined in `apps/engine/core/config.py`), e.g. `sys-daily-tlt-close-deepseek-flash`, `sys-daily-tlt-close-~typesafe/jev-latest`.

## Scheduling

Predictions come from `daily-predictor --ticker TLT` in `.github/workflows/daily-predictor.yml`; **trading does not run there**. The daemon's daily session loop (`trading.runner`) checks every 30s and acts only inside the entry and exit windows. `main.py daily-trade --ticker TLT` dispatches the same lane manually, and refuses `--target-date` because a lane can only trade the current session.

`tasks/evaluate_daily_predictions.py` scores TLT predictions and deliberately writes **no** trades: the lane owns the ledger.

## Related

- [[entities/bond-predictor]] — the producer of TLT predictions
- [[concepts/system-portfolios]]
- [[concepts/daily-tlt-live-trading]]
- [[entities/portfolio-auditor]]
