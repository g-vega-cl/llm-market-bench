# Picks entry resume and PEAD exit context

Contracts for the `sys-picks-*` entry path and the `sys-pead-drift` exit path, as repaired after an opening audit found partial picks books and PEAD holdings held past the 30-session horizon. Read this before editing either lane or auditing one of its books.

## `sys-picks-*` entry (`execution/picks_entry.py`, `execution/picks_legs.py`)

- **Plan first, then diff.** A run computes the full planned leg set — 3 BUY + 3 SHORT per book, 50% long / 50% short budget, ~16.67% notional per leg, sized from pre-entry equity — before writing anything. It then compares the planned `(ticker, signal)` set with the session's existing `BUY`/`SHORT` rows for that portfolio (`executed_at::date == session_date`) and writes only the missing legs. A rerun on a partially written session fills the gaps instead of skipping the owner.
- **Sizing basis.** Pre-entry equity uses `ledger_cash` plus the cost of BUY rows already written for the session, not a live `portfolios.equity` that the session's own legs have already moved.
- **Position heal.** A long leg that has a `trades` row but no `portfolio_positions` row is healed (upsert) on the next run. `portfolio_positions` stays long-only; shorts live only in `trades`.
- **Stamps.** `entry_stamp_time` mirrors `exit_stamp_time`: a live run stamps the actual run instant (ET clock on the session date) so `enqueue_trade_broadcasts()`'s `executed_at > now() - 2 minutes` gate does not silence the broadcast; a backdated run keeps 09:30:00 ET and is expected to produce no broadcast. Never rewrite a late-looking `executed_at` back to the open — that is what silenced broadcasts.
- **Invariant after the entry window (09:31–10:00 ET):** each picks book holds 3 long legs and 3 short legs (6 rows per session), all attested. A book short of a leg after the window is a defect.

## `sys-pead-drift` exits (`execution/pead_drift.py`, `tasks/pead_drift_task.py`)

- `trading_days_between(opened, today)` counts US sessions via `is_us_trading_day`: entry day = 0, `today` included; weekends and exchange holidays do not consume the 30-session horizon.
- `_load_pead_holding_context(db, portfolio, open_shorts, today=None)` returns a per-ticker `{holding_days, peak_price, trough_price}` dict:
  - `_long_entry_dates` replays the portfolio's `trades` ordered by `executed_at` for currently held tickers; a BUY from flat opens the date, a SELL back to zero clears it (a holding that went flat and re-opened is dated from the re-open).
  - `_price_extremes` reads `price_history` (`ticker, high, low, fetched_at`) for bars whose `fetched_at` date is strictly after the open date; peak = max high, trough = min low, both initialised with the entry price (`average_cost_basis` for a long, `entry_price` for a short).
  - Shorts get the same age and extremes from `OpenShort.executed_at`.
- `_evaluate_pead_holdings(..., holding_context=...)` passes `holding_days`, `peak_price` and `trough_price` into `evaluate_holding_exit`. With no context it falls back to `holding_days=1` and no extremes (old unit tests); a live run must pass the context or the 30-session horizon and the peak-based 5% trailing stop cannot fire.
- Still unimplemented in the candidate fetch: the revenue/Sloan/run-up screens and the "exit before the next earnings print" rule.

## LLM extraction contract (MiniMax)

- `core/models.py::_coerce_percent_int` is a Pydantic `mode="before"` validator on the percentage int fields: numeric floats round half-up (22.2 → 22), non-numeric still fails. Do not widen the field to float — downstream code expects an int.
- `extract_with_minimax_openai` passes `reasoning_effort="low"`; MiniMax's default `max` spends thousands of thinking tokens before any JSON.
