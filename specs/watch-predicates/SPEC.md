# Watch predicates: make the open/close health checks report the stack, not its history

## Objective

The 2026-12-10 09:40 ET market-open check reported three failures against a healthy stack: a
`TypeError` counted from a caught startup seeding call plus an egress DNS blip, a count of
`NO_MIRROR` legs bounded only at the sweep's ship date (33 rows, three earlier closes) presented as
"after the sweep shipped", and an all-time count of `NULL` broker statuses (190 rows, back to
August) presented as "after 10m". The trades, receipts and feed were clean at the moment of the
report. This change bounds both status counts to the current trading day with an age floor, teaches
the exception classifier that DNS/timeout failures are weather rather than faults, widens the
receipt sweep to claim `NULL`-status legs it structurally could not see without eating the close
window it exists to protect, fixes the postgrest 1.x call that silently disables starter-recipe
seeding, and moves the three cron scripts from `~/.hermes/scripts` into the repo with tests for the
predicates that misfired.

## Prior Art

- `wiki/entities/triage-inbox.md:43` — the `[UNVERIFIED]` entry for the seeding `TypeError`,
  reproduced here in the worker log at `2026-12-10T02:53:57Z`.
- `ROADMAP.md:13` — the starter-recipe seeding item, closed by decision 5.
- `~/.hermes/skills/strategy-recipe-execution/SKILL.md` rules 5 ("the mirror is evidence… must
  report what happened") and 17 ("the shipped receipt book… the sweep is session-gated") — the
  sweep's contract. The skill is installed under `~/.hermes/skills`, not in the repo.
- `specs/attestation-shorts/` — the one-share receipt model and the session bound.

## Verified Facts

Measured 2026-12-10 against the live archive DB (`market-bench-archive-db`), the miniPC worker log,
and both cron outputs.

1. **Today's ledger is clean.** `trades` for `2026-12-10`: 23 `FILLED` + 11 `SUBMITTED`, zero
   `NO_MIRROR`, zero `NULL`. `order_attestations` for today: 23 `FILLED` + 11 `SUBMITTED`.
2. **The open check's own state file** (`~/.hermes/cache/scratch/trade_watch_state.json`) written at
   `14:40:56Z` records `trades=34 verified=32 not_sent=0 unattested=2`; the same 34 rows read
   `0 unattested` minutes later. The gate tripped on legs that were mid-stamp.
3. **The 33 `NO_MIRROR` rows** the alert names are all daily-picks close legs
   (`SELL`/`COVER`, stamped `20:57`–`21:00Z` = 15:57–16:00 ET), zero receipts: Dec 2 ×2, Dec 3 ×7,
   Dec 9 ×24. Every one predates `addcff57` (`fix(execution): close the daily picks before the bell`,
   committed `2026-12-09 19:08 ET`, after that day's 16:00 close).
4. **The 190 `NULL`-status rows** span `2026-08-17` … `2026-12-04`; 189 predate the sweep
   (`SWEEP_LIVE_SINCE = 2026-12-02T16:23Z`) and one is post-sweep: `SPY BUY`, qty 14,
   `2026-12-04T20:02:48Z`, portfolio `d282af37` (`sys-max-pain`).
5. **The sweep cannot see that row.** (Line numbers are at HEAD, before this change.)
   `execution/attestation.py:716` session-gates the sweep, `:724` filters
   `.eq("alpaca_status", NO_VENUE_EVIDENCE)`, `:725` bounds it to `trading_day_start_utc_iso`
   (= midnight ET, `:525`), `:726` to `now`, `:727` `limit=25`. A `NULL`-status insert matches none
   of that, so it stays `NULL` for the life of the row.
6. **The four "exceptions"** in the worker log since the previous check are:
   `2026-12-10T02:53:57Z` `TypeError: BaseSelectRequestBuilder.order() got an unexpected keyword
   argument 'ascending'` (caught at `recipes/runner.py:761`, "continuing loop"), and three root
   lines at `2026-12-10T06:32:04Z` (`NameResolutionError`, `MaxRetryError`,
   `requests.exceptions.ConnectionError`) from one `paper-api.alpaca.markets` DNS failure. The
   classifier (`~/.hermes/scripts/trade_watch.py:109-114`) waives only `Timeout`/`SSLError` and
   counts each line of a chained traceback separately.
7. **The seeding call is one line and it is live.** `recipes/starter_templates.py:39`
   `.order("name", ascending=True)` — the only `ascending=` in engine source. Installed client:
   `postgrest 2.27.3`, whose signature is `order(column, *, desc=False, nullsfirst=None,
   foreign_table=None)`. So seeding raises on every worker start and never completes.
8. **Seven tests pass against that bug** (`recipes/test_starter_templates.py:30,47,66,85,103`) because
   the fake is a `MagicMock` chain and `MagicMock.order` accepts any kwarg — a fake that cannot see
   the signature it is meant to exercise. Five of the seven call `seed_starter_recipes`; the other
   two only load the catalogue and could never see it.
9. **The picks mirror never calls the seeding code.** `grep -rn "ascending" apps/engine --include=*.py`
   returns `starter_templates.py:39` and comment/lib matches only, and `stock_picks_trading.py` does
   not import it. The close check's `Next:` line at `2026-12-09 19:29 ET` ("the picks close mirror
   path needs the `order()` fix reviewed") is therefore wrong; the 24 exits are the post-bell write
   `addcff57` addresses, first exercised today at 15:57 ET.
10. **Both cron jobs read the unversioned copies.** `market_open_check.py:66` shells out to
    `python3 /home/cv/.hermes/scripts/trade_watch.py`, and the close-check job prompt calls the same
    path; `picks_close_check.py` is called by path. None of the three is covered by the repo's tests
    or lint, and none is in git.

## Decisions

1. **`NO_MIRROR` alert is bounded to the trading day with a 10-minute age floor.** Count only rows
   with `executed_at >= midnight ET today` and `<= now − 10m`. The 33 historical rows stay in the
   coverage line, out of `ALERTS`. Ten minutes covers the reconciler's ~6 min stamp pass (so a leg
   mid-propagation is never reported) and still lets the 09:40 job see a 09:30 entry — fifteen
   silenced the open check on the open's own legs.
2. **`NULL`-status alert uses the same window and floor.** The 189 pre-sweep rows and the Dec 4 row
   stop alerting.
3. **No backfill.** Neither the 189 historical rows nor the Dec 4 `SPY BUY` are attested
   retroactively: a fresh receipt against a six-day-old print is a fabricated witness, and the row
   is history, not a live gap.
4. **The sweep claims `NULL`-status legs past a 60-second grace.** `drain_unattested_trades` selects
   `NO_MIRROR` and `NULL` in two passes, each bounded by `midnight ET ≤ executed_at ≤ now − 60s` and
   each given the full `limit` (a 25-leg `NO_MIRROR` day must not starve the `NULL` class). The
   upper bound is the double-order guard (measured insert → submit: 1.2 s typical, 10 s worst), and
   it must stay far below the distance from the last exit to the bell: the session gate closes at
   16:00, so every second of grace is a second of the 15:50/15:57 close band the sweep can never
   claim. 600 s made that band permanently unattestable; 60 s leaves two 30 s drain ticks.
5. **The seeding call moves to the installed signature** — `.order("name", desc=False)` — with a
   strict fake whose `order()` carries the real signature, so the test fails on `ascending=` today
   and passes after the fix.
6. **Exception counting splits weather from faults.** Weather: timeouts, `NameResolution`,
   `gaierror`-carrying messages, `MaxRetryError`, `ProtocolError` — and any root line sharing a
   timestamp-second with a weather line, because a wrapper's message often omits its cause.
   `NewConnectionError` ("connection refused") and cert failures are faults; `requests.
   ConnectionError` counts only when its own message carries a DNS cause. More than three distinct
   weather seconds is promoted to an alert, so a sustained outage is not waved through as a note.
7. **The three scripts move into `apps/engine/scripts/`** (`trade_watch.py`,
   `market_open_check.py`, `picks_close_check.py`) and are run from `apps/engine` with the engine
   venv. The scheduler accepts only a bare filename under `~/.hermes/scripts/` and rejects symlinks
   that resolve outside it (verified in `cron/scheduler_script.py::_resolve_script_path`), so that
   directory keeps one 5-line launcher for the `no_agent` open-check job that `execv`s the venv on
   the repo file. The implementation exists once.
8. **The close-check prompt may name a cause only when the output prints it**, else "cause not
   established" — the sentence that produced the wrong picks-mirror diagnosis.

## Acceptance Criteria

- WHEN `trade_watch` runs at any time of day THE SYSTEM SHALL count `NO_MIRROR` and `NULL` legs only
  with `executed_at` between midnight ET today and `now − 10m`, and SHALL NOT alert on a
  `NO_MIRROR` row stamped 16:00 ET on a previous day.
- WHEN `trade_watch` runs at 09:40 ET THE SYSTEM SHALL be able to see a 09:30 entry, i.e. the alert
  window's upper bound SHALL fall at or after 09:30 ET at that moment.
- WHEN the worker log contains one DNS failure printed as a three-line chain under one timestamp THE
  SYSTEM SHALL report `exceptions=0` and one weather note; WHEN more than three independent weather
  seconds appear it SHALL alert instead.
- WHEN the worker log contains the caught seeding `TypeError` THE SYSTEM SHALL report `exceptions=1`
  and name that line.
- WHEN `drain_unattested_trades` runs at 15:59 ET THE SYSTEM SHALL claim a leg stamped 15:57 ET
  (the close band must be attestable before the 16:00 session gate), and SHALL NOT claim a leg
  stamped 30 seconds ago.
- WHEN the receipt read for a trade raises THE SYSTEM SHALL NOT submit an order for that trade.
- WHEN `seed_starter_recipes` runs against a client whose `order()` carries the postgrest 2.x
  signature THE SYSTEM SHALL insert the missing templates instead of raising `TypeError`.
- WHEN the change lands THE SYSTEM SHALL run all three health scripts from `apps/engine/scripts`
  with the engine venv, and `~/.hermes/scripts` SHALL hold exactly one launcher for the `no_agent`
  open check (`market_open_check.py`), which resolves to the repo copy.

## Red Tests

- `apps/engine/scripts/test_trade_watch_predicates.py` (new):
  `test_the_status_window_is_today_and_past_the_sweeps_grace`,
  `test_the_window_still_reaches_the_opens_own_legs`,
  `test_a_status_gap_query_is_bounded_on_both_ends`, `test_one_dns_chain_is_one_weather_note`,
  `test_a_refused_connection_is_a_fault_not_weather`, `test_a_sustained_egress_failure_is_an_alert`.
- `apps/engine/recipes/test_starter_templates.py::test_the_seeder_uses_the_installed_postgrest_order_signature`
  (new; fails today with the live `TypeError`).
- `apps/engine/tests/test_receipt_truth.py::test_a_null_status_leg_outside_the_grace_is_claimed`,
  `::test_a_null_status_leg_inside_the_grace_is_not_claimed` (the double-order guard),
  `::test_a_close_band_leg_is_claimable_before_the_bell`,
  `::test_an_unreadable_receipt_book_blocks_a_second_order`.

## Non-Goals

- No backfill or retro-attestation of the 190 historical `NULL` rows or the 33 `NO_MIRROR` rows.
- No per-lane allowlist of "structurally non-attestable" writers.
- No retry, alert-paging or reconciliation for transient DNS weather.
- No change to `attestation_coverage_daily`'s status classification (`SKIPPED_NO_POSITION`,
  `ERROR`, `BACKFILLED` still read as `unattested`) — that is a view migration plus an edge replica
  reload, and it does not affect the alerts after this change.
- No change to the alert windows, thresholds or cadence of the picks-close, sector-exit or
  SPY-session checks.

## Permitted Paths

- `apps/engine/scripts/trade_watch.py` (new), `market_open_check.py` (new), `picks_close_check.py` (new)
- `apps/engine/scripts/test_trade_watch_predicates.py` (new)
- `apps/engine/recipes/starter_templates.py`
- `apps/engine/recipes/test_starter_templates.py`
- `apps/engine/execution/attestation.py`
- `apps/engine/tests/test_receipt_truth.py`
- `specs/watch-predicates/SPEC.md`
- `wiki/entities/triage-inbox.md`, `ROADMAP.md` (close the two recorded items)
- `~/.hermes/cron/jobs.json` prompts for the open-check and close-check jobs (operational, not committed)

## Forbidden Red-Line Paths

- `apps/engine/execution/alpaca_broker.py`, `execution/venue_side.py`, `execution/picks_settlement.py`,
  `execution/stock_picks_trading.py`, `execution/sector_trading.py` — the sweep's *selector* changes;
  side→account routing and the picks-close timing are not in scope.
- `apps/engine/trading/market_calendar.py` — the day-start bound comes from the existing helper.
- Any migration or view definition.
- Any write to `trades` or `order_attestations` outside the sweep's normal path.

## Verification Commands

```
cd apps/engine && ./.venv/bin/python3 -m pytest -n 4 -q scripts/test_trade_watch_predicates.py \
  tests/test_receipt_truth.py recipes/test_starter_templates.py
cd apps/engine && ./.venv/bin/python3 -m pytest -n 4 -q            # full suite (~2.7k)
ruff check apps/engine/
cd apps/engine && ./.venv/bin/python3 scripts/trade_watch.py        # live, must print ALERTS: none
cd apps/engine && ./.venv/bin/python3 scripts/market_open_check.py --verbose
cd apps/engine && ./.venv/bin/python3 scripts/picks_close_check.py  # SKIP before 15:57 ET
```

Deploy note: the sweep change reaches production only when the miniPC `recipe-worker` is rebuilt.
The alert change is live as soon as the two cron prompts point at the repo copies.

## Rollback

Revert the commit; re-point the cron prompts at `~/.hermes/scripts` after restoring those files from
the same commit's parents (they are copied, not modified in place). No schema, no data.

## Changelog

**v1 → implemented (2026-12-10).** Decisions 1–8 are as written above; four things changed or were
settled during implementation:

1. `market_open_check.py` derives `REPO` from `__file__` (`parents[3]`) instead of the hardcoded
   `/home/cv/Documents/Code/llm-market-bench`. A hardcoded root made the pair under test the main
   checkout's copy, not the worktree's, so the script could not be verified before landing.
2. The venue probe names its own failure. A 401 body is a dict, so `len(positions)` read as one
   position beside `status=None`; it now prints `AUTH_FAILED` with the venue's message. Both branches
   were exercised: `6 ACTIVE 82965.4` from the main checkout, `AUTH_FAILED` from a worktree with no
   `.env`.
3. The sweep selects in two passes (`NO_MIRROR`, then `NULL`) rather than one `or_()`: the test fake
   narrows on `eq`/`is_`/`gte`/`lte` only, so an `or_()` selector would have been unprovable. The
   fake's `is_` was upgraded from a no-op for the same reason.
4. `C901`/`S602` carry inline `noqa` with their reason on the three report mains and the
   docker/ssh `subprocess` call: the complexity is a linear sequence of independent checks, and the
   shell command is the point. `ruff check apps/engine/` is clean.
5. The open-check job is `no_agent` and its `script` field accepts only a bare filename under
   `~/.hermes/scripts/`, so that path becomes a **symlink** to the repo file (one copy, no fork) and
   `market_open_check.py` re-execs itself under `apps/engine/.venv` when the scheduler's interpreter
   starts it — otherwise `trade_watch` would import `execution.attestation` with no engine
   dependencies. Proved by launching it with `/usr/bin/python3`: the report runs to the `ALERTS:` line.

Measured after implementation: `count()` with the bounded filter returns 0 for both statuses where
the unbounded filter returns 904 and 190, so the window is applied and not silently erroring to
zero. `pytest -n 4 -q` from `apps/engine`: 3391 passed.

**Audit v1 → v2 (two cold reviewers, 2026-12-10).** Four blocking findings, all fixed:

1. **The 600 s grace crossed the 16:00 session gate** and made legs stamped 15:50–16:00 permanently
   unclaimable — exactly the picks/intraday close band `addcff57` moved before the bell. Re-derived
   from the measured insert→submit lag (1.2 s typical, 10 s worst) to **60 s**, which is claimable at
   15:58 with two 30 s drain ticks left; pinned by `test_a_close_band_leg_is_claimable_before_the_bell`.
2. **The 15 m alert floor silenced the 09:40 job on the open's own legs.** Dropped to **10 m**, which
   still clears the reconciler's ~6 min stamp pass; pinned by
   `test_the_window_still_reaches_the_opens_own_legs`.
3. **`count()` failed open** — an HTTP error read as zero bad rows. An unreadable count now alerts.
4. **Cron cannot run the repo scripts as originally specified.** The scheduler rejects any `script`
   that resolves outside `~/.hermes/scripts` (symlinks included) and runs it on its own interpreter:
   `trade_watch.py` imports `execution.attestation` → `ModuleNotFoundError: supabase`. Decision 7
   becomes one 5-line launcher in that directory; the implementation stays single-copy.

Also corrected: `existing_receipt` now fails closed (`RECEIPT_UNKNOWN` → no submit), the weather set
drops `NewConnectionError`/cert failures and folds same-second chained lines into one weather event,
each sweep pass gets the full `limit`, and the fact/red-test names above were re-checked against the
tree.

Deployment fact that changes the ship step: `market-bench-recipe-worker` is **image-built**
(`archive-recipe-worker`, created `2026-12-10T02:53:42Z`, only a data-volume mount), not a repo
mount. The sweep and seeding changes are inert until that image is rebuilt, and landing without a
rebuild leaves the *old* sweep attesting the 15:57 legs — so the rebuild belongs in the same ship.

## Open

- `attestation_coverage_daily` misclassifies `SKIPPED_NO_POSITION` (99 rows), `ERROR` (107) and
  `BACKFILLED` (84) as `unattested`; the report line stays misleading until the view is corrected.
  Deferred to a separate item after the 15:57 picks close proves the attestation side.
- The Dec 4 `SPY BUY` stays `NULL` by decision; if a lane is later found writing `NULL` at insert
  time, the fix is at the writer (stamp `NO_MIRROR`), not in the sweep.
