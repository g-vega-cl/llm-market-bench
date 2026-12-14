---
tags: [verification, execution, model-config, decision-record, removed]
category: concept
---

# Verifier decommission (the second-step LLM verifier)

The skeptical second-step LLM verifier no longer exists. It was bypassed for every live
portfolio in November 2026 and the code was deleted in December 2026
(`specs/remove-verifier/SPEC.md`). This page is the decision record: what it did, why it
was removed, and what a future reader must not resurrect.

## What it was

A second LLM call after analysis that read a proposed trade plus portfolio context and
returned one of `APPROVED`, `REJECTED_VERIFICATION`, or `ADJUSTED_ALLOCATION`. It lived in
`core/llm/verification.py` (`verify_trading_decision`, since deleted), was modelled by
`VerificationResult` in `apps/engine/core/models.py`, and was gated by
`is_verifier_enabled_for_owner()` reading `VERIFIER_ENABLED_OWNER_IDS` /
`SKIP_VERIFIER_OWNER_IDS` from `packages/config/models.json`. Every symbol named in this
paragraph has been deleted; importing any of them fails on purpose.

## Why it was removed

An audit of 500 historical verification traces in `llm_reasoning_logs` found the stage was
actively counterproductive:

1. **Excessive rejection.** 59.0% of trades were rejected outright (`REJECTED_VERIFICATION`)
   and 22.4% resized (`ADJUSTED_ALLOCATION`), leaving 18.6% approved unmodified. For Claude
   Haiku the rejection rate exceeded 80%.
2. **Allocation floor trap.** A resize typically halved the position, pushing the order under
   the dynamic 10% equity floor ($1,000 minimum). `decision_processor.py` overwrote `qty`
   with `adjusted_quantity` *after* the floor clamp, so the trade then failed the minimum
   trade value guardrail, now recorded as `REJECTED_MIN_TICKET`; before the status split it
   was logged as `REJECTED_MARGIN`. That was a guaranteed rejection on valid ETF allocations (XLV, XLE, IEF).
3. **Data-quality sensitivity.** The verifier prompt depended on `audit_financial_valuation`
   DCF output; when FMP returned HTTP 402 tier limits, fallback calculations with mis-scaled
   share counts rejected valid mega-cap trades.
4. **Redundancy.** Portfolios already running with the stage bypassed produced zero 48-hour
   duplicate trades, because the deterministic guardrails below enforce idempotency, market
   hours, market-cap limits, price-drift limits, and cash capacity.

Re-enabling it reintroduces (2) immediately. A future second reasoning pass must be a new
design that cannot resize a trade below the floor after the clamp.

## What runs instead (and did all along)

1. **Pre-market validation** — quote validity, NYSE hours, $2.0B market-cap floor
   (`apps/engine/execution/validation.py`).
2. **Semantic overlap gate** — 24h cosine similarity rejects duplicate theses
   (`validate_semantic_overlap`).
3. **Stale-quote guard** — rejects when price drifts more than 2% between analysis and
   execution (`_refresh_quote_and_check_drift`).
4. **Position cap** — `MAX_POSITION_WEIGHT_PCT` (default 22%) of total equity in
   `_cap_buy_quantity`, with `REJECTED_POSITION_CAP` when the holding is already over it.
5. **Reg T cash capacity** plus the dynamic 10% / $1,000 minimum position floor
   (`apps/engine/execution/reg_t_validation.py`).

None of these is conditional on a model id, and the removal did not change any of them.

## What replaced the tooling

The two agent-facing tools that used to read verifier output were renamed and re-pointed at
the rejections that still occur:

- `get_trade_rejections` (was `get_verifier_rejections`) — recent `REJECTED_*` decisions with
  their recorded reasons, for any model.
- `inspect_trade_rejections` (was `inspect_verifier_rules_and_rejections`) — the guardrail
  list plus `REJECTED_*` rows for an autoresearch track, still offered only to `track_claude`
  inside `autoresearch/researcher.py`.

## Residual historical artefacts

- `decisions.status = 'REJECTED_VERIFICATION'` rows still exist for runs before the removal.
  They are historical data, not a live status; nothing writes it any more.
- `apps/engine/autoresearch/evaluator.py` still labels a report section "Trade Rejection &
  Verifier Analysis". It is a red-line file and was left untouched by the removal.

## Related

- [[concepts/execution]] — pre-market validation, cash-only capacity, trade settlement
- [[concepts/state-machines]] — the trade state machine without the verifier stage
- [[concepts/model-registry]] — owner-id lists that remain in `models.json`
- [[entities/autoresearch]] — multi-track prompt optimisation
- [[concepts/minimax-portfolio]] — simplified execution model for MiniMax-M3.1-Flash
- [[concepts/multi-track-autoresearch]] — isolated prompt lineage per track
