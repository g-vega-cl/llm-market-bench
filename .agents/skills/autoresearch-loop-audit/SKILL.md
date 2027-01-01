---
name: autoresearch-loop-audit
description: Diagnose stalled autoresearch loops, crashed tracks, or halted models. Invoke with /autoresearch-loop-audit.
disable-model-invocation: true
---

# Autoresearch Loop Audit

Read-only audit for the six prompt-autoresearch loops (portfolio, daily SPY, TLT bond, sector, stock picker, monthly meta). Propose fixes and required tests, then wait for explicit go-ahead before editing prompts, config, or code.

For mechanical `sys-*` portfolios use `system-portfolio-execution`. For single-trade alert anomalies use `trade-alert-forensics`.

## Core Rules

1. **Check three layers in order**: `decisions` -> `trades` -> marks. A flat book is usually answering `HOLD`. Query `decisions` by `(day, signal, status)` first. Empty `alpaca_order_id` on a `trades` row is a broker-mirror issue, not a prompt fault.
2. **Prove liveness first**: Count `llm_reasoning_logs` by `task_type`, then read `reasoning` and `metadata->'execution_trace'->'tools_called'`.
3. **`crashed` means dead agent, not flat week**: `apps/engine/autoresearch/runner.py` marks a variant crashed only when both fills (`SAFETY_MIN_TRADES`) and decisions (`SAFETY_MIN_DECISIONS`) fall below threshold. `metrics = {}` on crash rows means computed-and-discarded, not unscorable.
4. **Watch for self-reinforcing crash loops**: Signature is `0 saved`, many `crashed`, stale `metrics->>'evaluated_at'`, and consecutive `is_cold_start = true`.
5. **Check mutator model ownership**: `AUTORESEARCH_TRACK_MODELS` determines which model rewrites each track's prompt.
6. **Per-track `try/except` hides failures**: Exit 0 proves nothing. Reproduce one silent track with `dry_run=True` to reveal tracebacks.
7. **Check `close_client(client, provider)` arity**: Missing `provider` raises `TypeError` in `finally` before insert, discarding LLM work silently.
8. **Status vocabulary**: Readers load `active`; only fallback paths read `baseline`. Zero `active` rows means the loop is using a static hardcoded prompt.
9. **Audit coverage gaps per `(prompt_name, track_id)`**: Flag prompts with no track and `active` rows pointing at retired models.
10. **Leaderboard absence is four predicates**: `observations >= 5`, non-flat series, freshness (`last_date >= max(date) - 3`), and exclusion list in `packages/config/models.json`.
11. **Project jsonb columns**: Select extracted fields (`metrics->>'score'`, `left(..., 120)`), never raw multi-hundred-KB blobs.
12. **Prove prompt load, not just status flip**: Resolve `resolve_track_id(model)` -> `get_active_prompt(track_id=...)` in a fresh process (60s cache).
13. **Separate husks from zombies**:
    - **Husk**: owner missing from `packages/config/models.json`, 0 trades/positions/decisions post-reset, flat equity, fresh `last_updated_at` (because `apps/engine/scripts/update_prices.py` marks all non-archived rows). Archive exact IDs in `ARCHIVED_PORTFOLIO_OWNER_IDS`.
    - **Zombie**: owner missing from `models.json` with open `portfolio_positions > 0`. Never silently archive mid-position; get user decision on liquidation vs frozen mark.

## Procedure

1. Query wiki via `qmd-wiki`, then read `packages/config/models.json` (`*_MODEL`, `AUTORESEARCH_TRACKS`, `AUTORESEARCH_TRACK_MODELS`, `ARCHIVED_PORTFOLIO_OWNER_IDS`).
2. Run owner triage (`portfolios` -> `portfolio_performance` -> `trades` -> `decisions` -> `llm_reasoning_logs`) using `references/audit-queries.md`. Introspect `information_schema.columns` before SQL queries.
3. Group `prompt_experiments` by `(prompt_name, track_id)` with status counts, `max(week_start)`, `max(created_at)`, and `max((metrics->>'evaluated_at')::timestamptz)`.
4. Classify each loop (`healthy` / `uncovered` / `stalled` / `broken`) and name the mechanism.
5. Reproduce silent failures with a single-track `dry_run=True` probe (note: still calls the LLM).
6. Check workflow schedule health via `gh run list -w <workflow>.yml`.
7. Report root cause first, one evidence line per claim, then ranked fixes with tests. Stop for approval.

## References

- `references/audit-queries.md` — SQL triage set, experiment matrix, crash signature, dry-run probe.
- `references/repair-and-extend.md` — crash-loop repair, adding predictor tracks, loud per-track failures.
- `references/retiring-and-deleting-owners.md` — husk vs zombie classification and guarded deletion.
