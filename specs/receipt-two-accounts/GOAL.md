# GOAL — the end state after receipt routing

**Draft, pending the five audits.** Once they report, corrections land here before any code.

## The core problem, stated plainly

Two independent decisions about one symbol — one long, one short — become two real orders on one
shared resource. The account is that resource, and the venue refuses it:

> `40310000 potential wash trade detected` — an order arrived while the opposite side of the same
> symbol was working on the same account.

It is not a trading bug. The ledger is right, the PnL is right, the decision was right. What fails
is the *shadow*: the venue cannot hold both sides of a symbol, so one of them is thrown away and the
evidence layer records a rejection instead of a fill.

## One sentence

**The venue is a faithful, refusal-free shadow of the ledger — every decision produces exactly one
order, on the account reserved for its side, and the fill comes back to prove it.**

## What "perfect" looks like, as seven checkable properties

**P1 — No self-inflicted refusal.**
Zero `40310000` receipts after the deploy, and no `REJECTED` row whose reason we caused.
*Check:* `select count(*) from order_attestations where status='REJECTED' and raw->>'note' like '%40310000%' and submitted_at > :deploy_date` → 0.

**P2 — One side per account per symbol at any instant.** Structural, not statistical: a symbol's
buy receipts and sell receipts are physically incapable of meeting, because the side picks the
account. Stated precisely, because the flatten must submit the opposite side to close a position: no
two *live* orders of opposite side exist on one account for one symbol — the flatten runs only after
the exits, cancelling what it finds first.
*Check:* no `(day, symbol, venue_account)` with more than one distinct side among **trade** receipts
(flattens excluded — their side is opposite by design):

```sql
select submitted_at::date, symbol, venue_account, count(distinct side)
from order_attestations
where kind = 'trade'
group by 1,2,3 having count(distinct side) > 1;   -- 0 rows
```

**P3 — Every trade proves itself, once.** One receipt per trade, linked, on a named account — the
account is its number (`PA3MSJD9LU7W`, `PA3ZNNWUG`), resolved from the venue at startup. A receipt
without a subject exists only for flattens.
*Check:* `attestations where trade_id is null and kind<>'flatten'` → 0, and no trade with two receipts.

**P4 — Direction stops deciding when.** UP and DOWN both submit at the open; the only `NO_MIRROR`
rows belong to instruments that have no venue counterpart (TLT's virtual lane).
*Check:* a DOWN entry on a live lane reaches `SUBMITTED`, not `NO_MIRROR`, before 09:35.

**P5 — The venue never holds a position we cannot explain.** Both accounts flat after the close;
in-session drift is bounded and attributed.
*Check:* `GET /v2/positions` on both accounts, post-close → empty; anything else pages a human.
**Fails today:** the primary holds `SPY −2` with zero open orders, while the ledger reads flat
(verified 2026-12-04 21:5x ET). The mirror is already out of step, before any of this lands.

**P6 — Routing is invisible to economics.** One account and two accounts produce identical ledger
numbers; only `alpaca_status`, `alpaca_note` and `venue_account` differ.
*Check:* the ledger-equality test, plus the day's PnL reproducing from the dataset.

**P7 — Degradation is explicit.** A missing, revoked or restricted second account collapses to
today's single-account behaviour with one WARNING and a visible health flag. Never a half-route, and
never a quiet difference between CI and production.
*Check:* unset the keys in a staging env → one WARNING, all receipts on the primary, no exception.

## The state a reviewer should see

Pick any trade from today. Follow it: decision → ledger row → receipt (`client_order_id`,
`venue_account`, status) → venue fill (price, time) → account statement. Every arrow resolves, by
hand, without asking anyone. That is the standard the receipt book exists to meet, and the standard
this feature is judged by — not "the 403s stopped".

## What this is not

- Not perfect position replication at the venue. Paper accounts are a mirror with drift: longs pile
  on one account and shorts on the other, both flattened by the close. The ledger stays the truth.
- Not load balancing, not one account per lane, not per-account budgets.
- Not a retry mechanism. A refusal stays refused and visible.
- Not a fix for the receipt book's existing gaps (`specs/receipt-truth-gaps/RESEARCH.md`). Those are
  measured, recorded and separate — but P3 cannot be claimed while 443 linkless receipts remain, and
  that tension is deliberate: this document states where we are going, the research doc tracks what
  is still untrue.

## The tension, and how it is resolved

Rule A routes by the *order's* side, so the flatten — which must submit the opposite side to close a
position — necessarily lands on the same account as the lane exits it is unwinding. That was the
first draft's fatal gap: it deferred the flatten and thereby deferred the one interaction most likely
to fail on day one. The resolution is sequencing, not scope: the flatten runs only after the last
exit family (`[close−2 min, close)`), cancels that account's open orders for the symbol and confirms
they are gone before submitting, and carries the account in its id so two accounts cannot overwrite
each other's evidence. P2 therefore holds where it matters — no two live opposite-side orders on one
account — and the flatten is no longer a routine source of the condition it is meant to clean up.
