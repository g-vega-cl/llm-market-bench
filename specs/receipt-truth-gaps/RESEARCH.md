# RESEARCH — two attestation truth gaps

**Found:** 2026-12-04, while verifying the two-account receipt routing
(`specs/receipt-two-accounts/SPEC.md`).
**Source:** a manual `sync-alpaca` dispatch (GitHub run `47448094805`, all steps green).
**Status:** researched, not scheduled. Nothing here blocks the routing work.

Two statements in that run's log are wrong in a way that matters for the receipt book:

```
Attestation refresh: 500 venue record(s), 500 row(s) written
167 receipt(s) written without a trade link (ledger row is gone)
```

## Finding 1 — the venue fetch silently truncates

`audit/attestation_reconciler.py:215`

```python
def fetch_venue_records(client, *, days: int = 30, limit: int = 500):
    orders = client.get_orders(GetOrdersRequest(status=ALL, after=after, limit=limit)) or []
    ...
    requests.get("/v2/account/activities",
                 params={"activity_types": "FILL", "after": after.date(), "page_size": 100})
```

- **500 orders, no pagination.** The log printed exactly `500`, which is the cap, not the count.
  Anything older than the newest 500 orders inside the 30-day window is invisible to the refresh.
- **100 activities, no `page_token` loop.** Fill prices and fill times only reach
  `order_attestations` for the first page of fills.

**Why it matters.** The receipt book is the evidence layer: `trades.alpaca_status` is a copy of it,
and the public `/attestation_feed` and `/attestation_coverage_daily` views are built from it. A
truncated fetch means receipts exist at the venue that the book never saw — quietly, because nothing
errors when a list comes back short.

- `attestation_coverage_daily` is built from `trades`, not from receipts, and counts `SUBMITTED` as
  `verified` — so the public coverage number **over**-claims: a receipt that never reconciled still
  reads as covered. The correct statement is not "the views understate" but "the views cannot see the
  gap": `attestation_feed` misses rows, and `attestation_coverage_daily` certifies rows it has not
  checked. Neither view exposes `venue_account`, so neither can show which account attested what.

**Scale to check.** ~40 lanes/day at one receipt per leg plus flattens puts the account well past
500 orders in 30 days, so the window is already saturated. Two accounts give 500 per account, which
delays the problem rather than fixing it.

**Open questions.**
1. What is the actual order rate per day, and when did the 30-day window stop fitting in 500?
2. Does Alpaca's `/v2/orders` paginate reliably with `after`/`until` cursors, and what is the
   maximum page size per call?
3. For activities, is `page_token` the right cursor, and how many fills come back per day?
4. How much history does the receipt book claim to cover — the wiki says 30 days; is that a
   product promise or an implementation detail?

**Proposed shape of the fix.** Page to exhaustion with a stored high-water mark per account
(`max(submitted_at)` already in `order_attestations`), rather than a fixed `days=30`+`limit=500`.
Record how many pages were read so a short read is visible instead of silent.

## Finding 2 — receipts with no ledger row

The reconciler counts a receipt as an orphan when the insert fails with `23503` (foreign key): the
`trade_id` it names does not exist. It then re-upserts the row without `trade_id` so the FK is not
retried every pass (`attestation_reconciler.py:140-152,193-202`). The code comment records the same
symptom on 2026-12-02: *"430 of 560 receipts name a ledger row that no longer exists."*

Current state of the live book (2026-12-04):

| measure | count |
| --- | --- |
| `order_attestations` rows | 717 |
| rows with `trade_id IS NULL` | 524 |
| — of which `kind='flatten'` (expected: flattens have no trade) | 81 |
| — of which `kind='trade'` (a receipt with no subject) | 443 |
| rows naming a non-existent trade (dangling FK) | 0 |
| `trades` rows | 1830 |

**Why it matters.** A receipt proves an order was sent *for a specific trade*. Without the link it
proves only that some order happened, and it cannot corroborate price, side or time against a
ledger row. 443 unlinked trade receipts is a third of the book.

**Open questions.**
1. Which trades disappeared, and by what path? The 2026-12-02/03 repairs rewrote and replaced rows;
   a deleted-and-reinserted trade gets a new id, so its old receipt can never link again.
2. Is there any deletion path on `trades` outside the repairs — retention, cleanup jobs, manual SQL?
3. Can the `client_order_id` parse yield a valid-but-wrong UUID? The code already documents two
   spellings for the same portfolio (`existing_receipt`), so a lane-name mismatch is plausible.
4. Are the 443 concentrated on specific lanes or days, or evenly spread?

**Proposed shape of the fix.** Decide the policy first: either trades are immutable (then find and
close the deleter), or deletion is legitimate (then receipts need a tombstone — a `deleted_trades`
row holding id, ticker and day — so evidence keeps a subject). Then add a daily count of
`kind='trade' AND trade_id IS NULL` to the audit, alarmed above zero.

## Method used here

```sql
-- linkless receipts, split by kind
select kind, status, count(*) from order_attestations where trade_id is null group by 1,2 order by 3 desc;
-- dangling links (should mirror the count above if the fallback were ever removed)
select count(*) from order_attestations oa
where oa.trade_id is not null and not exists (select 1 from trades t where t.id = oa.trade_id);
-- per-day drift
select submitted_at::date as day, count(*) from order_attestations where trade_id is null group by 1 order by 1 desc;
```

Manual refresh: `gh workflow run sync-alpaca.yml --ref main`, then
`gh run view <id> --log | grep -E "Attestation refresh|without a trade link"`.

## Definition of done (when this becomes a spec)

- [ ] The venue refresh pages to exhaustion and records a watermark; a short read is visible.
- [ ] Activities are paged, so every fill's price and time reach the book.
- [ ] Every receipt either links to a trade or is explicitly `kind='flatten'`.
- [ ] A daily linkless-receipt count exists and alarms above zero.
- [ ] The coverage views' numbers can be defended as complete for the window they claim.

## Related

- `specs/receipt-two-accounts/SPEC.md` — the routing change this was found under. Its `venue_account`
  column is what will let these queries split by account.
- `wiki/concepts/external-order-attestation.md` — the receipt book's design contract.
- `wiki/concepts/alpaca-order-sync.md` — the 15-minute status reconciler.
