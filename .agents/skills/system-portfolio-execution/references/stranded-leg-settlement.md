# Settling a mechanical lane's stranded legs

Trigger: a `sys-*` book stopped trading, or an entry reports `unclosed prior legs (<date>)`
while its exit reports `flat`. The marks loop is a different process, so the card keeps
moving and looks healthy.

## Diagnose before touching anything

1. Per owner: open entry rows (`realized_pnl IS NULL`, signal in `BUY`/`SHORT`) and the
distinct sessions their `executed_at` carries. Two or more sessions open, or one session
older than today, is a stranded cycle.
2. Check the signal side: fresh baskets / predictions for every session means the lane is
**latched**, not starved. A lane with fresh signals, zero trades and current
`portfolio_performance` rows is the signature; do not go looking for a provider outage.
3. Compute the ledger cash: `INITIAL + Σ SELL total_cost − Σ BUY total_cost + Σ COVER
realized_pnl`. Equal to the stored balance means no lost credit, only a latch.

## Classify each stranded leg by its stamp

- Stamped on a **trading day** → settle: close it at the current session's print through the
  lane's own exit code, then re-read cash before sizing.
- Stamped on a **non-trading day** → void (see below). It has no legitimate print, and
  closing it fabricates a round trip that is permanent — nothing un-closes a leg.

## The exit's scope is the fix, not the entry's guard

- Close every leg stamped **on or before** the exit's own session (`<=`), not only the
  legs whose date equals it. A `startswith(session_date)` filter makes one missed window
  permanent: every later run reports `flat` while the entry refuses forever.
- Add `only_entry_ids` (narrow a recovery to the legs it identified) and an `at` time
  parameter (a settlement stamps its own print, not the 16:00 close).
- Derive the post-close balance from the rows instead of incrementing it, on **both** the
  close path and the flat path: a close that wrote and stamped every row then died before
  the balance write leaves nothing open, so the flat branch is the only place that can see
the hole.
- **Size off the portfolios row, never the object the getter handed back.** The settlement
  credited cash on the row, so a cached portfolio object carries pre-settlement cash and the
  book enters at a fraction of its intended notional (half, if the whole credit was lost).

## Pair, do not re-sell

A close that wrote its SELL/COVER row and died before stamping the entry leaves a leg that
still reads `realized_pnl IS NULL`. A widened `<=` scope then sells it a second time and
inflates cash. Before selecting entries for a close, stamp any entry that already owns an
exit row.

The pairing predicate is where the bugs live:

- **Strictly later**, not `>=`. A settlement stamped at the session open collides exactly
  with the new session's entry stamps; an equal-stamp match pairs today's entries with the
  previous session's exits, so the day's book is never sold and cash silently halves while
  the ledger stays self-consistent.
- **Side must match** (`BUY↔SELL`, `SHORT↔COVER`) and **`decision_id` must match when both
  rows carry one** — otherwise a phantom long pairs with a genuine short's cover on the same
  ticker and destroys the void's evidence.
- Require a **trading-day stamp** on the entry: a leg that never legally opened has no close
  to pair with.

## Voiding a phantom session

Dry-run first; the repair is a live write.

- Refuse a US trading day by default (a real session has a settleable print). One explicit
  operator override is legitimate: a leg on a trading session whose ticker cannot be priced
  (halted or delisted) can be neither settled nor voided, and would block the lane for good.
- Delete the entry rows; delete a long `portfolio_positions` row **only when no other open
  lot holds that ticker** (settle-then-re-enter produces exactly that overlap, and dropping
  the row takes a live position out of the marks).
- Write the balance from the rows, and gate the write on
  `derived − (stored + returned long cost) == 0`: the void returns the cash the long spent,
  so a non-zero residual means another cash mover exists and the write must refuse.
- Write `realized` from the exit rows (`Σ realized_pnl` over `SELL`/`COVER`), not from the
  cash balance — they coincide only for a fully closed book.

## Reads that must not lie

- Page every ledger read: order by `(executed_at, id)` and `.range()` until a short page. A
  single-page read hits the ~1,000-row response cap and silently retires the derivation
  (a pick book crosses that after ~83 sessions), and an unordered page can skip a row at a
  page boundary. Refuse to write a derived figure at an explicit hard ceiling.
- A fake that ignores `select(columns)` hides projection bugs: a verification query that
  omits `total_cost` reads every cost as zero and reports a correct repair as dirty. Record
  the projections in the fake and assert the ones a derivation depends on.

## Alerting a blocked lane

- `system_audits.source_id` is a **UUID** column: pass `NULL` and key the session in
  `metadata`. A string key is a `22P02` on insert, and a best-effort handler swallows it —
  the alert never exists.
- Use an `audit_type` the audits page actually renders. An invented type is a row no
  operator ever sees; check the rendering surface before choosing one.
- One row per lane, deduped by title while `OPEN`, refreshed in place. The page may render
  every row regardless of status, so a heal must also downgrade severity and prefix the
  description (`RESOLVED <ts> — …`), or the card keeps claiming the lane is refusing to trade.
- The CLI must exit non-zero when an owner is blocked; a scheduled daemon hook that calls
  the runner directly and ignores its result dict is covered only by the row and the log.
  Say which surface covers which caller.

## Verify against the DB, not the summary

- Zero open entry legs; entries == exits per (owner, session); cash == ledger; positions
  match open lots; no `OPEN` alert once the books are flat.
- A scoped or partial repair is still a success: report legs open on *other* sessions as a
  note, not as a failed post-condition, or the exit code teaches operators to ignore it.
- State the caveat when repairing history: the marks written while the lane was latched
  were computed from the phantom book and are left as-is; the curve steps on the repair day
  and is honest from the next session.
