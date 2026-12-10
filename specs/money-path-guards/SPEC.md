# SPEC — sector read completeness (money-path guards, remaining item)

Status: **v4**. The LIN half of the original cluster is **shipped** (`18ba3208`, see §Shipped). What
remains is the sector ledger reads. v1-v3 were each rejected by a four/three-lens panel; v4 answers
every blocking finding from the third pass. · 2026-12-09.

## Shipped (no longer in scope, kept as pins)

`18ba3208 fix(lin): give the agent its holding and drop the confidence field` closed two of the three
inbox lines: `analysis/lin_agent.py:64` (the prompt never stated the holding) and
`analysis/lin_agent.py:139` (`confidence` parsed, logged, never used). `LinAgentContext.held_qty`, a
`CURRENT POSITION` block with the over-cap sentence, a `_build_lin_context` helper that logs
`cash / held N shares = W% / M rungs`, and the removal of `confidence` from the prompt, parse,
fallback and log. The 7 tests added there stay as regression pins; this spec does not revisit them.

## Objective

Make the sector ledger reads complete-or-loud. Today three reads (`_open_entries`, `load_exit_plan`,
`sector_horizon_trading`) issue unbounded selects with no count, no paging and no truncation
detection, and the one place that *does* branch on size uses a hard-coded constant the repo itself
disproves. Ship a pager plus a per-owner containment policy, log-only for one cycle, then strict.

## Prior Art

- `wiki/entities/triage-inbox.md` — the source line.
- `wiki/concepts/system-portfolios.md` — sector lanes, Monday settlement, Friday exit, cash derivation.
- `apps/engine/execution/picks_ledger.py:47-74` — the pager this copies (`executed_at` + `id` ordering,
  `.range`, bound at `LEDGER_READ_CAP`; the tie rationale is an inline comment at :61-62).
- `apps/engine/execution/sector_settlement.py:142-144` — "Blocking is per owner — an unpriced leg on one
  lane is not a reason to freeze the other four."
- `apps/engine/execution/reg_t_validation.py:133` — the $1,000 sell floor this cluster leaves alone.

## Verified Facts

Measured 2026-12-09; probe `.scratch/repro_money_guards.py`; numbers marked **[queried]**/**[read]** were
measured separately.

### F1 — no cap exists, so the guard ships dormant

- `PGRST_DB_MAX_ROWS` and `db-max-rows` appear in **no** file under `docker/` (all compose and env
  files grepped); the image runs on defaults. A plain unbounded GET returned **1942 rows**
  (`content-range: 0-1941/*`) **[queried]** — so no cap is in force, not merely no count cap.
- Scale **[queried]**: 43 portfolios, 1942 trades, 381 open entries, largest book 122 rows; the seven
  `sys-sector-*` lanes hold 5 / 21 / 46 / 46 / 48 / 50 / 113 rows with 2-5 open legs each.
  `ledger_cash` equals stored `cash_balance` on all seven (max |diff| 2.6e-06) — the derive branch is
  **taken every cycle and never changes a stored value**.

### F2 — three reads, one shape

- `execution/sector_exit.py:79` `_open_entries`: 8 columns, `eq(portfolio_id)`, `order(executed_at
  desc)`, `execute()`. No `.limit(`, `.range(`, `count=`, length check (`inspect.getsource`).
  Consumers: `open_entries_for` (`:117` ← `execution/sector_settlement.py:58`) and
  `refusal_for_open_legs` (`:146` ← `execution/sector_trading.py:144`, `:228`), the latter deliberately
  including legs stamped *later* (`sector_exit.py:130-137`).
- `execution/sector_exit.py:279-285` `load_exit_plan`: its own unbounded select (10 columns), feeding
  `apply_cash` at four sites (`execution/sector_trading.py:292, :359, :419, :472`).
- `execution/sector_horizon_trading.py:56` and `:158`: two more unbounded `trades` reads (30d/90d
  lanes), contained by per-owner `except Exception` (`:133`, `:154`) — no money writes.
- `apply_cash` (`sector_exit.py:308`) decides with `len(rows) < LEDGER_ROW_CEILING`
  (`execution/sector_ledger.py:38`, `= 1000`); the caller then writes `cash_balance, total_equity,
  realized, buying_power, excess_liquidity` (`sector_trading.py:359-370`) and upserts
  `portfolio_performance` (`:372-383`) unconditionally on `not dry_run`.
- Truncation is silent and biased (synthetic 1866-row fixture, 1000-row cap, `desc` order): 866 rows
  lost, oldest surviving leg `2026-05-24 → 2026-08-18`. Ascending paging flips the bias (loses the
  newest legs instead), so neither direction is safe without a total.

### F3 — the settlement gate has no failure channel

- `execution/sector_settlement.py:50` `open_legs_by_owner` loops `WEEKLY_SECTOR_OWNERS` (`:53-61`) with
  **no try**, returning `dict[owner, legs]` — a shape with nowhere to report a failed read.
- `settle_before_new_cycle` (`:138`) has **no loop**: `stranded = open_legs_by_owner(...)` (`:146`),
  then `if not stranded: return set()` (`:147`); `blocked = settlement["failed"] | still_open` (`:157`).
- `settle_stranded_sector_cycles` (`:98-120`) *does* have a per-owner try; the read loop does not.
- The post-condition re-read (`:122`) runs **after** exits and cash are written, unguarded.
- The Friday exit loop (`execution/sector_trading.py:705`, `:712`) has no per-owner try.

## Decisions

1. **Reproduce first**; a claim that does not reproduce is deleted from the inbox as refuted.
2. **No trades before the market open**, no venue contact in reproduction or verification.
3. **Retired as intended behaviour**, removed from the inbox with the reasoning recorded:
   `pipeline/decision_processor.py:85` (the MiniMax path always waives the $1,000 *sell* floor — exits
   should not be floor-blocked) and `tools/portfolio.py:29` (the buy-quantity tool may over-promise;
   execution clamps, so it cannot overspend).
4. **One branch and one squashed commit** for this item: `fix/sector-read-completeness`.
5. **Order:** the LIN pair merged first (`18ba3208`); this branch follows, inside Decision 17's window.
6. **The pre-open receipt cluster stays logged, not fixed** (23 EXPIRED + 2 CANCELED, all 04:02 or
   09:24-09:57 ET, 2.8% of 888).
7. **One spec**, re-audited per revision.
8. **No calendar floor.** It would blind discovery, the post-condition re-read and the entry guard at once.
9. **The pager terminates on an empty page, not a short one.** A short page is indistinguishable from a
   server cap below the page size. Copy `picks_ledger.fetch_trades`' ordering (`executed_at`, then `id`;
   a cycle's legs share one stamp) but: stop only when a page is empty or `offset + len(rows) >= count`
   when a count exists, coerce the count with `isinstance(count, int)`, and set an explicit
   `INCOMPLETE(bound)` when `SECTOR_READ_CAP` is reached instead of silently returning the prefix.
   Name the constants `SECTOR_PAGE_SIZE = 1000`, `SECTOR_READ_CAP = 20000`.
10. **Completeness is a status, and an unverified read must not write cash.** `load_exit_plan` returns
    `(rows, plan, read_status)` with `read_status ∈ {COMPLETE, TRUNCATED, UNVERIFIED, BOUNDED}`.
    `apply_cash` derives **only** on `COMPLETE`; otherwise it keeps today's incremental fallback and
    logs the status. This preserves the one thing the old `len(rows) < 1000` branch did correctly (a
    prefix is never published as a balance) while removing the constant.
11. **`count is None` is a state, not an exception path.** It is the likely production trigger
    (self-hosted PostgREST behind nginx): log ERROR naming owner, collected and expected; mark the read
    `UNVERIFIED`; never raise; never derive cash from it.
12. **A truncated read is per-owner, never process-global.** `open_legs_by_owner` returns
    `(found, unreadable)` and `settle_before_new_cycle` unions `unreadable` into `blocked` **before**
    the `if not stranded: return set()` early return — otherwise an unreadable lane with flat
    neighbours enters on top of its stranded legs, the exact bug the module exists to prevent.
    `refusal_for_open_legs` returns a refusal for that owner; nothing raises through `run_sector_trade`.
13. **The post-condition re-read and the exit loop each get their own try.** The re-read reports
    `remaining_open: "unknown"` (never an int it did not measure) and adds the owner to `blocked`; the
    Friday exit wraps each owner (`sector_trading.py:705`, `:712`) so one unreadable lane cannot stop
    the other four from exiting before the weekend.
14. **An incomplete exit read aborts before any write, at the load.** The check lives in
    `load_exit_plan` **before** `if write:` — i.e. before `repair_closed_entries` and
    `clear_closed_positions` — so a truncated read cannot leave exit rows without a cash credit.
15. **Test doubles may be updated**: `execution/test_sector_settlement.py` (12),
    `tests/test_sector_cash_ledger.py` (8), `tests/test_sector_trading.py` (13),
    `tests/test_sector_horizon_trading.py` (2), `tests/test_sector_trading_benchify.py` (5) — 40 tests
    whose `_Query` has no `.range` and whose response has no `count` — plus two assertion rewrites
    (`test_a_capped_trade_read_does_not_overwrite_cash` pins the branch Decision 10 replaces; the LIN
    `confidence` assertion already moved in `18ba3208`).
16. **Staged rollout (settled).** Merge **after Friday's 15:30 ET exit** so the first exercise is
    Monday's settlement. `SECTOR_READ_STRICT` is read **at call time** with
    `{"1", "true", "yes"}` (`bool("0")` is `True`), passed to the workflow's own `env:` block from a
    repo variable (the CI checkout has no `.env`), and the run logs the effective mode plus
    `complete: N/N` per owner — that line is both the flip criterion and the only observable.
17. **`confidence` is gone** (`18ba3208`); no new threshold, no `confidence` column.

## Acceptance criteria

Node ids carry their files; the error is `SectorReadIncomplete` (in `execution/sector_exit.py`).

- **A1 — every row, ties included.** WHEN a book's legs share one `executed_at` stamp, THE SYSTEM SHALL
  collect every row across pages with a stable order.
  `tests/test_sector_read_completeness.py::test_paged_read_collects_every_row` — the fake must return
  rows in an *unstable* tie order per page (a slicing fake passes without the `id` tiebreak).
- **A2 — strict raises.** `::test_strict_mode_raises_sector_read_incomplete` (symbol + behaviour).
- **A2b — log-only returns.** `::test_log_only_mode_logs_and_returns` — asserts the returned rows, not
  just the log, and that strict mode is genuinely off in the same fixture.
- **A2c — missing count.** `::test_missing_count_marks_unverified` — asserts the `read_status` value AND
  that no cash write follows.
- **A2d — one owner, one block.** `::test_one_owner_unreadable_blocks_only_that_owner` — the other four
  flat, and `run_sector_trade` reports `partial` without invoking the consensus entry.
- **A2e — the guard refuses.** `::test_refusal_returns_rather_than_raises`.
- **A2f — the exit loop contains.** `::test_exit_loop_blocks_only_the_unreadable_owner`.
- **A3 — docstrings.** `::test_sector_docstrings_state_measured_scale` — the sector site cites its own
  largest lane (113 rows, ≤5 open legs), the ledger comment drops "16 rows a week means years of
  headroom"; matched on `re.sub(r"\s+", " ", inspect.getsource(...))` for both sites.
- **A4 — no write at all.** `tests/test_sector_cash_ledger.py::test_incomplete_read_writes_nothing` —
  fixture holds a landed exit plus a stale position row; asserts `writes == []` across `trades`,
  `portfolio_positions`, `portfolios` and `portfolio_performance`, on both exit paths.
- **A5 — the mode is observable.** `::test_run_logs_mode_and_completeness` — the run emits the effective
  strict mode and `complete: N/N`.

## Red Tests

| Test | Today |
| --- | --- |
| `test_paged_read_collects_every_row` | behavioural — one `execute()`, no paging (F2). |
| `test_strict_mode_raises_sector_read_incomplete` | symbol-red (`ImportError`) until the class exists; behaviour absent too. |
| `test_log_only_mode_logs_and_returns` | behavioural — no mode exists. |
| `test_missing_count_marks_unverified` | behavioural — `count` is never requested. |
| `test_one_owner_unreadable_blocks_only_that_owner` | behavioural — the loop has no try and no failure channel (F3). |
| `test_refusal_returns_rather_than_raises` | behavioural once a raise exists; pin. |
| `test_exit_loop_blocks_only_the_unreadable_owner` | behavioural — no try at `:705`/`:712`. |
| `test_sector_docstrings_state_measured_scale` | behavioural — stale text present. |
| `test_incomplete_read_writes_nothing` | behavioural — the caller writes unconditionally (`:359-383`). |
| `test_run_logs_mode_and_completeness` | behavioural — nothing logs it. |

## Non-Goals

- No calendar floor, no `--lookback` window.
- No order retry, no broker→ledger reconciliation, no in-repo alerting, no sector auditor dashboard
  (Open 1).
- No change to the $1,000 sell floor, the buy-quantity tool, or the shipped LIN behaviour.
- No change to `pipeline/decision_processor.py`, `recipes/receipt_flatten.py`,
  `execution/stock_picks_trading.py`, `execution/attestation.py`, or any migration.
- No venue interaction during implementation or verification.

## Permitted paths

- `apps/engine/execution/sector_exit.py`
- `apps/engine/execution/sector_settlement.py` (the read loop's failure channel, Decisions 12-13)
- `apps/engine/execution/sector_ledger.py` (comment block at 34-38 only)
- `apps/engine/execution/sector_trading.py` (four `apply_cash` sites, two `load_exit_plan` sites, the
  per-owner try in the exit loop)
- `apps/engine/execution/test_sector_settlement.py`
- `apps/engine/tests/test_sector_cash_ledger.py`, `test_sector_trading.py`,
  `test_sector_horizon_trading.py`, `test_sector_trading_benchify.py`
- `apps/engine/tests/test_sector_read_completeness.py` (new)
- `wiki/entities/triage-inbox.md`, `specs/money-path-guards/SPEC.md`

## Forbidden (red-line)

- `db/migrations/**`, `apps/web/**`
- `apps/engine/execution/attestation.py`, `recipes/receipt_flatten.py`,
  `execution/stock_picks_trading.py`, `pipeline/decision_processor.py`
- `apps/engine/audit/portfolio_auditor.py` (Open 1)

## Verification commands

```bash
cd apps/engine
./.venv/bin/python3 -m pytest tests/test_sector_read_completeness.py -q
./.venv/bin/python3 -m pytest execution/test_sector_settlement.py tests/test_sector_cash_ledger.py \
  tests/test_sector_trading.py tests/test_sector_horizon_trading.py tests/test_sector_trading_benchify.py -q
./.venv/bin/ruff check execution/ tests/ && ./.venv/bin/ruff format --check execution/ tests/
# rehearsal before the first strict run (writes nothing):
./.venv/bin/python3 main.py sector-trade --action entry --dry-run
```

Then `./.husky/pre-commit` (3366+ tests, wiki lint, migration grants).

## Rollback

One squashed commit; reverting restores the unbounded reads. If a Friday exit is missed, re-dispatch
manually (`main.py sector-trade --action exit`) and note Monday settlement prices the carry at Monday's
quote. State is not restored by a revert: a wrong cash write needs `reconcile_cash`; a dropped strand is
re-closed by the next Friday exit (`sector_exit.py:63-70`).

## Changelog (v3 → v4)

| Finding | v4 |
| --- | --- |
| **Facts 1** — F3's "held 2 shares = 10.4%" is false at the stated price (9.83%), and 9,985.31 matches no stored equity. | F3 removed with the LIN half; the shipped section cites only the commit and the tests. |
| **Facts 2 / Tests 1** — the per-owner catch must live in `execution/sector_settlement.py::open_legs_by_owner`, which v3's Permitted paths forbade; `settle_before_new_cycle` has no loop. | Decision 12 fixes the site and the `(found, unreadable)` return; the file is now Permitted. |
| **Design 1 / Tests 4** — a short page cannot mark the end (a cap below the page size looks like the last page); the bound returns the prefix silently. | Decision 9: terminate on an empty page or a satisfied count; explicit `INCOMPLETE(bound)`; `isinstance` coercion. A1's fake is unstable in tie order. |
| **Design 2 / Tests 2** — Decision 12 ("unverified behaves as today") and Decision 15 (delete the ceiling) together make an unverified read derive and write. | Decision 10: `read_status` from `load_exit_plan`; derive only on `COMPLETE`; A2c asserts no cash write follows an unverified read. |
| **Design 3** — a swallowed raise blocks nobody when the other lanes are flat (`stranded == {}` → early `return set()`). | Decision 12 unions `unreadable` into `blocked` before that return; A2d uses four flat lanes. |
| **Design 4 / Facts 3** — the post-condition re-read raises after money has moved. | Decision 13: own try, `remaining_open: "unknown"`, owner blocked. |
| **Design 5** — the Friday exit loop has no per-owner try. | Decision 13 + A2f. |
| **Design 6 / Tests 7** — A4 as worded permits the abort *after* exit rows land. | Decision 14 fixes the site (`load_exit_plan` before `if write:`); A4 asserts `writes == []` across four tables. |
| **Design 7** — the strict switch is unreachable in CI (no `env:` in the workflow, no `.env` in the checkout) and `bool("0")` is truthy. | Decision 16: call-time parse with a truthy set, the workflow passes the var from a repo variable, the run logs the effective mode. |
| **Tests 3** — 41 tests break, 7 of them in files v3 did not name; one is a semantic assertion, not a double. | Decision 15 names all five files and the two assertion rewrites. |
| **Tests 5 / 6** — A2 passes while log-only also raises; A2d passes while the caller ignores `blocked`. | A2b asserts the returned rows under a strict-off fixture; A2d asserts through `run_sector_trade`. |
| **Tests 10** — A7 was vacuous after removal. | Satisfied by `18ba3208`: the removal pin asserts `"confidence"` appears in neither prompt nor result. |
| **Facts 4-6** — `sector_settlement.py` path missing its `execution/` prefix; `fetch_trades`' rationale is an inline comment; two live constants to reconcile. | Prior Art and F2 corrected; Decision 9 names `SECTOR_PAGE_SIZE`/`SECTOR_READ_CAP` and Decision 10 retires the ceiling constant. |

## Open

1. **Sector health-check blind spot**: `_audit_weekly_sector_portfolios`
   (`audit/portfolio_auditor.py:220-277`) reads only `portfolio_positions`, so a dropped strand stays
   invisible and the week's equity stays wrong. Out of scope; stays an inbox item.
