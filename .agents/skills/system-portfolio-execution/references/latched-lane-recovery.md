# Recovering a latched `sys-*` lane (a book that stopped trading weeks ago)

Use when a mechanical portfolio's marks are current but it has not traded for days: the
marks loop and the trade lane are different processes, so the card looks alive while the
entry has been refusing the book. Diagnose from the ledger, then repair in this order.

## 1. Prove the latch before proposing anything

- `trades` for the owner: last entry date, last exit date, and the open count per stamped
day. `realized_pnl IS NULL` on an *entry* is normal for any lane that stamps only the exit,
so pair by signal: `count(BUY)` vs `count(SELL)`, `count(SHORT)` vs `count(COVER)`.
- Signal freshness: `daily_stock_baskets` / `daily_predictions` rows exist for every session
  through today. Fresh signals + daily `portfolio_performance` rows + zero trades is the
  signature of a latched lane.
- Call the lane's own guard rather than re-deriving it (`_prior_open_dates`, the settlement
  scan) — a probe that returns `['<old date>']` names the leg that is blocking entry.
- Re-run the exit with `dry_run=True`: a lane whose exit reports `flat` for every owner
  while its entry refuses cannot heal itself, which is the defect to fix.

## 2. Classify the stranded session

- **Traded session** → settle it at the current session's print, through the lane's own exit
  code (never a re-derived price).
- **Session that never traded** (holiday, weekend, a fill from a build without the calendar
  gate) → it has no legitimate print. Closing it at the next session's quote books a
  fabricated round trip and destroys the repair's evidence. **Void** it instead: delete the
  entry rows, drop the long position rows, re-derive cash from what remains.

## 3. Repair shape that holds

- **Exit scope `<=` the session**, with `only_entry_ids` to narrow a settlement and an `at`
  stamp so a 09:30 settlement does not masquerade as the 16:00 close. A scope keyed on
  `startswith(session_date)` makes a missed window permanent.
- **Settle-then-enter**: before sizing, close any leg an earlier *trading* session left open,
  re-read cash, then size. A stranded long has already spent its cash, so sizing on top of it
  allocates zero shares; a stranded short silently doubles the book. Block **per owner** —
  an unpriced leg on one lane must not freeze the others — and let the settlement's own
  verdict outrank the ledger look, because an exit that wrote its close rows and then raised
  before the cash write leaves nothing open to see.
- **Phantom legs are void-only**: split them out of the settle set (`is_trading_day` on the
  stamp), block their owner, and route to the voider. Never let a `<=` sweep close them.
- **Pair orphans before selling**: a close that wrote its `SELL`/`COVER` row and died before
  stamping the entry leaves a leg that still reads open, and a `<=` scope would sell it a
  second time. Match entry→exit on `decision_id` when both carry it, otherwise ticker +
  quantity + **strictly later** stamp. Never `>=`: a settlement writes its close rows at the
  09:30 stamp the new session's entries carry, so an equal-stamp match pairs today's book
  with yesterday's exits — no sale, no proceeds, and the derived cash agrees with the wrong
  figure.
- **Derive the balance from the rows, don't increment it**: `initial + Σ SELL proceeds −
  Σ BUY cost + Σ COVER realized_pnl`, applied on the **flat** path too (a close that stamped
  every row and died before the balance write leaves nothing open, so `flat` is the only branch
  that can repair it). `realized_pnl` is stamped on **both** the entry and its exit row — sum only
  `SELL`/`COVER` when computing realized, or the book double-counts. **Page the read** in
  `executed_at` order (`range()` until a short page, hard ceiling above that): PostgREST caps a
  response at ~1,000 rows and reports nothing, and a picks book reaches that in ~83 sessions, so a
  single-page read silently retires the derivation and the void drift gate a few months in. Use the
  same paged, ordered read for the pairing scan.
- **Voiding needs a gate**: refuse a US trading day by default (settle it instead), require
  an explicit operator flag for the case the settler cannot take — a stranded leg on a real
  session whose ticker has no price (halted/delisted) — and gate the write on the derived
  balance matching the stored one plus the cost the void returns. A non-zero drift means a
  second cash mover exists; refuse and report.

## 4. Surface it where a human looks

The auditor is not the monitor: it runs only on a manual dispatch, is read-only, and its
findings reach nothing.

- Write the alert from the lane that refuses to trade, into a surface that is actually
  rendered: an `audit_type` outside the set the audits page filters on is a row no operator
  ever sees. `source_id` there is `UUID` — put the session key in `metadata`, not in that
  column (a text key is a `22P02` swallowed by the best-effort handler).
- Resolve the row on the first settlement that leaves every book flat — including the clean
  path, because healing via the voider leaves neither stranded nor phantom legs, and an early
  `return` there is how the documented repair leaves a permanent HIGH alert.
- Make the CLI exit non-zero when an owner is blocked; a lane frozen by a stranded leg must
  not report success to a scheduler or a manual run. Know the limit of that: the daemon hook
  calls the orchestrator and discards its dict, so the exit code covers manual and workflow runs
  only — for the scheduled path the row and the error log are the signal.
- Run the block detection **above** the day's own early returns (`if not price_map: return`,
  `if not baskets: return`): otherwise a blocked book on a day with nothing to trade never
  settles and never alerts, and the operator learns about it one morning later.
- A `--dry-run` entry writes neither the alert nor its resolution.

## 5. Verify the repair on the live system

- Per owner: open-leg count 0, `cash == derive_cash(trades) == realized`, position rows
  empty, `verify`-style post-condition clean. When the repair is scoped (one owner, one
  session), a leg the book holds on another session belongs in the notes, not the failure
  list — a non-zero exit for a scoped success teaches the operator to ignore the tool.
- Dry-run the next entry and confirm `settlement_blocked` is empty and the basket prices.
- Check the venue: long legs mirror best-effort, so confirm the paper book is flat (a mirror
  that failed records `ERROR` and no order id, and needs no cleanup).
- Historical `portfolio_performance` rows written while the book was stuck are audit data —
  leave them and state the caveat; the next marks run recomputes going forward.

## 6. A lane that holds a position and still never moves: the integer sizing latch

- Symptom: marks current, decisions landing, `trades` empty since the last entry. A fixed
  `position_pct` × equity ÷ price floors to the share count already held, so
  `int(target) - held == 0` logs "target already met" on every tick.
- Diagnose with the **live** numbers, never the fixture: 15% of $9,985 at $519 is 2.886 shares,
  floors to 2 = what is held, and the buy threshold is 3 × price ÷ equity = 15.59% — above the
  prompt's own 15% default, so no decision can break the tie.
- Fix both directions at once: round to the nearest whole share, clamp to the cap **after**
  rounding (rounding up breaches it — 5 shares = 26% at $519, 28% at $700), and sell
  `min(-gap, held)` when the model's target is below the carried exposure.
- Fix the action space too: offer the reachable rungs computed from live equity and price
  (0 / 5.2 / 10.4 / 15.6 / 20.8% on a $10k book) instead of a continuous 0–0.25, or the model
  asks for 3% and silently gets 5.2%. Pass the decision's `reasoning` into the trade row in the
  same change — the trim a `BUY_LONG` emits is the one leg an operator will want explained.
- The suite that missed all of this used a $500 stock with 20%/25% targets: 4.0 and 5.0 shares
  exactly, so floor and round agree and the tests certify a lane that has not traded in weeks.

### Prove the sizing fix on the live book, without writing a trade

A green fixture proves the formula; the book proves the threshold. Build the real portfolio and
stub only the write:

```python
portfolio = Portfolio(owner_id=PORTFOLIO_OWNER_ID)   # real cash / positions from the DB
await portfolio.initialize()
portfolio.execute_trade = AsyncMock(return_value=None)
for pct in (0.10, 0.15, 0.25):
    await execute_lin_trade_decision(portfolio, {"decision": "BUY_LONG", "target_position_pct": pct}, current_price=mark)
    print(pct, portfolio.execute_trade.await_args.kwargs)   # signal + quantity + price, nothing written
```

- Read it as "what the next tick will do", and quote it in the report: the 10% case showing
  `no trade`, 15% showing `BUY 1`, and 25% showing the capped count is the whole repair in three
  lines. It also proves the cap round-trips (`quantity × price ≤ 0.25 × equity`) on real numbers
  rather than on the fixture's round ones.
- Render the **prompt** too (`agent.build_prompt(state, LinAgentContext(equity=…, price=…))`) and
  read the rung list out loud: a prompt change is untested text until someone prints it, and the
  failure mode is a list that offers a weight the ledger cannot hold or omits the one it does.
- Run this probe in the **main checkout**, where `apps/engine/.env` lives — the worktree has no
  env file and the portfolio cannot initialise.
