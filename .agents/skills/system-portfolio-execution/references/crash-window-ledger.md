# Closing a ledger leg across several writes

A close is four writes that cannot be made one: the exit row, the cash balance, the entry
row's PnL, and the position delete. PostgREST offers no transaction, so every state between
them is reachable by the next 30s tick. The design goal is not "never crash" — it is **every
intermediate state must be decidable from the rows** without guessing.

## Markers carry the arithmetic, not a status name

    session-exit:pending:<cash_after>:<proceeds>     on SELL / COVER
    session-exit:credited                            written last
    session-entry:cash:<cash_after_the_debit>        on BUY

A bare `pending` flag cannot answer the only question the recovery asks (did the money move?)
because a crash before the cash write and after it leave the same flag. With both figures on
the row, the next tick compares the portfolio's balance and lands on one of three answers:

| balance | meaning | action |
| :--- | :--- | :--- |
| `≈ cash_after` | credit landed | mark credited, clear the position, stamp the entry |
| `≈ cash_after - proceeds` | credit did not land | set the balance, then the two above |
| neither | something else moved the balance | log at error, count unresolved, **do not touch** |

Rules that are easy to get backwards:

- **Two equality tests, never `>=`.** A losing cover credits a negative amount, so the
  pre-credit balance sits *above* the post-credit one and `cash >= after` reads it as paid —
  the loss is then never posted.
- **A row with no marker is `done`, not `pending`.** Rows written before the protocol credited
  before recording; reading them as unpaid re-pays every historical exit the first time one is
  inspected. If a single-number marker exists from an intermediate version, parse it and derive
the proceeds from `quantity × price`.
- **`credited` is written last**, so its absence means nothing on its own.

## Write order

| leg | order | why |
| :--- | :--- | :--- |
| long exit | SELL (marker) → cash → entry PnL → position delete | a crash after cash leaves a sale booked and paid; a crash after the delete would lose the proceeds |
| short cover | COVER (marker) → cash → **stamp the SHORT** | `open_short` selects `realized_pnl IS NULL`; stamping first hides a leg that has not been paid, and the next tick covers it again |
| orphan BUY | SELL (marker) → stamp the BUY → cash | the marker is what the recovery reads, and the entry stamp is what stops it being re-sold |
| entry | BUY (marker) → cash → position upsert | the recoverable failure is a paid-for leg with no position; the reverse is a position nobody paid for, which the exit then credits full proceeds onto |

## One sweep, not a branch per shape

Every per-shape recovery fails the same way: it hides the leg from the query the *next*
branch needs. A cover that stamps its short removes it from `open_short`; an orphan that
writes a SELL makes `orphan_buy` refuse the BUY. Both are invisible to the leg queries and
both left the same evidence — their own row.

So recovery is one function: list the portfolio's exit rows whose marker is still pending,
reconcile each against the live balance, then **close the ledger side too** (stamp the short
a COVER closed, stamp the BUY a SELL closed, for that row's own session date). Run it at the
top of every close and every entry sweep, before any leg logic.

- If it cannot reconcile a row, **raise**: the caller must not clear a position on the
  strength of a row the sweep refused to decide — that drops the proceeds and still reports
  success.
- Count what it could not reconcile into the tick's failure count, or a stuck leg reports as a
  healthy loop.

## Compare-and-set the cash write

Every money write here is read-modify-write on an absolute balance, so no equality test is
sound while another writer can touch the row between the read and the write. PostgREST gives
a compare-and-set without a migration: filter the UPDATE on the balance you just read.

    client.table("portfolios").update(payload).eq("id", pid).eq("cash_balance", expected).execute()

Take the outcome from the PATCH response, not a follow-up SELECT. The client already sends
`Prefer: return=representation`, so a filtered update that matched nothing returns `[]` and a
landed one returns the row. A read-back reports a landed write as failed whenever a third
writer moves the balance in between — which wedges the portfolio on the next tick, worse than
the race it was trying to detect.

- A lost CAS leaves the marker pending and returns "not closed"; the next tick re-reads. Never
  proceed to stamp, credit or delete on a write that did not land.
- **A deferred close is not an exit.** Thread the boolean out of the close, skip the broker
  receipt, and count it as a failed close. Reporting a `pnl` for a sale whose cash never moved
  is the exact failure the whole protocol exists to prevent.
- **The retry that finishes a deferred close must still send the venue leg.** The next tick
  reconciles the cash and clears the position from the ledger, and that path has no reason to
  submit anything — so a mirrored lane ends with the paper account long and the engine having
  booked the sale. In the recovery branch, submit the exit when the row's `alpaca_status` is
  still empty. Ledger-only recovery is correct for a virtual instrument and wrong for every
  mirrored one, and the asymmetry is easy to miss because both branches look identical.
- **A refusal needs an exception, not a `False`.** A boolean returned by a settlement helper is
  dropped by callers that only care that it did not raise: the tick reports success, and the
  entry sizes a fresh position on top of the leg the helper just declined to touch. Raise a
  named exception (`DeferredLeg`) from the refusal, count it as a failure, and stop that
  portfolio's entry — siblings with no such leg still trade.
- **Do not clamp cash at zero.** A loss larger than the residual cash is normal — the entry
  invests `cash // price` — and a clamp stores a balance the row's own marker can never match,
  turning a recoverable row into a permanent `unknown`.
- The marker must **name the leg** (`…:<entry_id or short_id>`). Without it the sweep stamps
  "the oldest open one of the right kind": with two open shorts it marks the wrong trade and
  leaves the real one visible to a second close. Stamp **by that id, filtered by `portfolio_id`
  and `realized_pnl IS NULL`** — an id-only update writes another portfolio's trade if the
  marker is wrong, and overwrites a leg that is already stamped.
- When the balance matches **neither** figure, refuse — do not fall through to the cheaper
  branch. Defaulting to "unpaid" drops a paid leg's notional; defaulting to "paid" invents one.

## Entry completion and orphans

- A BUY whose debit never ran is identified by one exact figure: `cash ≈ marker + notional`.
  Any other surplus is somebody else's money (including a credit the same tick's sweep just
  made) and re-debiting it takes cash the portfolio still owns.
- An orphaned BUY (no position, no exit) is classified the same way: at or below
  `marker + notional` the cost was paid and the settlement returns the proceeds; above it the
  debit never ran and only the PnL is real. Crediting proceeds on an unpaid leg invents the
  cost basis; crediting only the PnL on a paid one loses it.

## Tests that pin each state

One test per crash point, each seeding the *record* state and asserting cash, position and the
entry stamp — not the function's return value alone:

1. SELL written, cash landed, position present → no second credit, position cleared, entry stamped.
2. SELL written, cash never landed → credited exactly once.
3. COVER written, cash landed, short still `NULL` → stamped, never covered twice.
4. Losing cover (negative proceeds) never paid → the loss is posted.
5. Orphan BUY, paid vs unpaid → proceeds vs PnL.
6. Position whose delete failed on an earlier day → cleared, not re-sold.
7. Interrupted entry (BUY, no debit, no position) → completed; and a healthy entry with an
   unrelated credit on top → left alone.
8. Entry leaves `total_equity` carrying the position; only a flat exit sets equity = cash.
9. The cash write refuses when the balance moved (call the helper with a stale `expected`).
10. Two open shorts + a marker naming one: that leg is stamped, the other keeps its own PnL.
11. A losing cover larger than residual cash books a negative balance rather than clamping.
12. A deferred close: first tick reports error, submits nothing, keeps the position; the retry
    lands the cash **and submits the venue leg exactly once**.
13. A refused orphan: the tick fails and opens no new position for that portfolio, while a
    sibling family without the orphan still enters.

**Count coverage, not tests.** A round that claims to add the reviewer's tests can add tests
that never enter the new branches — the deferred returns and the refusal stayed at 0% while the
suite grew by three cases and the message said otherwise. Run `pytest --cov` over the touched
modules and check the new lines (`return {…"deferred": True}`, the raise, the CAS-false return)
show as executed before calling the claim true.

**Fixture arithmetic has to match the marker.** A test that seeds cash 10,000 beside a marker
saying 9,100 and a 1,300 notional describes no reachable state, so a correct refusal reads as
a bug and you "fix" the check instead of the fixture. Before asserting, write down which state
the seed represents: `cash ≈ after` (paid), `cash ≈ after - proceeds` (unpaid) or
`after + notional` (debit never ran).

Three fake-fidelity rules make those tests worth anything: the in-memory client must honour
`order()` / `limit()`, ordering tests must seed the competing rows newest-first (otherwise
deleting the `ORDER BY` still passes), and `select()` must be recorded — a projection the caller
never asked for, or a column it forgot, is invisible otherwise. That third one is not academic: a
verifier whose `select` omitted `total_cost` read every cost as zero, compared the book against
the initial balance and reported a correct repair as dirty on every portfolio, while the suite
stayed green because nothing asserted the projection. Record each `(table, columns)` on the fake
and pin the columns the derivation depends on.

## Derive the balance after the rows land

Incrementing `cash + proceeds` is only correct if the pre-credit balance was itself correct. Any
earlier close that wrote its rows and died before the credit leaves it short by exactly those
proceeds, and every later run inherits the hole — the lane then sizes real trades off money it does
not have. So on the close path, once the exit rows are written, set the balance from the ledger
(`initial + Σ SELL − Σ BUY + Σ COVER`); keep the additive figure for `dry_run`, where nothing was
written, and log both numbers when they disagree. Same guard as everywhere else: never write a
derived figure from a possibly capped read.

## When to stop patching

If a review round keeps finding the same class of defect, the remaining window is not a code
shape you have not thought of yet — it is the absence of a transaction. Propose the Postgres
function that stamps and credits in one call (taking the session timestamp as a parameter) and
stop. Say plainly that it is a migration and needs a decision; do not ship a fifth recovery
branch into the close window.
