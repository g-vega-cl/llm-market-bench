# Monid Free-Lane Triage

The Monid lane (`apps/engine/ingest/monid_news.py`) is a `$0`-only ingestion lane riding the 30-minute synthesis loop under health key `news_monid`. Lanes: `news` (9 tinyfish `/free/search` queries, then `/free/fetch` bodies), `reddit` (2 queries on sft `/free/reddit/search`), `papers` (1 tinyfish query, `domain_type=research_paper`, max once per UTC day after `PAPERS_AFTER_HOUR_UTC=12`). Every request is one of three literal pairs in `MONID_FREE_ENDPOINTS`.

## What escapes, what is swallowed

| Failure | Where it dies | Signal |
| --- | --- | --- |
| Endpoint outside the `$0` allowlist | `MonidEndpointNotAllowed` raised in `run_endpoint` | escapes the cycle; no spend |
| Non-zero declared price/billed amount | `MonidCostViolation` → writes `halted_at` + `halt_reason` to `monid_lane_state`, re-raises | escapes the cycle; lane returns `halted=1` until a human clears the row |
| Search error (404/429/5xx/timeout, non-JSON body) | per query in `_search_all` | `searches_failed++`, other queries still run; `provider_down=1` only when `searched==0 and searches_failed>0` |
| Fetch batch error (404/5xx/timeout) | per batch of ≤10 URLs in `_fetch_batches` | WARNING with full traceback; batch URLs marked `failed`; cycle completes; `provider_down` stays 0, health stays ok |

A 404 `Endpoint '<name>' not found for provider '<p>'` arrives from `_post` on `/v1/run` when the gateway answers `status>=400` with no `runId`. It is the provider's contract statement, not proof the endpoint was removed: check the catalog with `monid inspect -p <p> -e <path>` (read-only; shows price, tags, health, limits) and `monid discover -q '<topic>' --tags free --json`. Catalog entry still healthy at `$0` → transient gateway flake; entry gone → real API change (and then the allowlist/guard needs a deliberate edit, not a retry).

## Reading the cycle line

```
Monid lane: {'searched': 9, 'unseen': 58, 'reserved': 22, 'fetched': 0, 'skipped_budget': 0, 'moving': 0, 'dropped': 0, 'filtered_shape': 13, 'dropped_candidate': 8, 'searches_failed': 0, 'paused': 1, 'ran': 1, 'paused_lanes': ['reddit'], 'provider_down': 0, 'cycle_seconds': 64.7}
```

- `searched` queries answered; `unseen` candidate count handed to `reserve` (before ledger eligibility — not a dedupe figure); `reserved` URLs claimed this cycle; `fetched` bodies returned; `moving`/`dropped` the vetting split; `searches_failed` failed queries; `paused_lanes` lanes skipped by the zero-yield breaker.
- `reserved>0, fetched=0, searches_failed=0` = fetch-side outage: searches worked, bodies did not arrive.
- A paused lane (`paused_lanes` non-empty) is skipped silently by design; do not read its zero counters as a new fault.

## Ledger (`monid_fetch_ledger`, RPC `monid_reserve`)

- States: `reserved` → `spent` (body fetched) or `failed` (fetch error or a URL missing from the output). `reserved` older than 15 min is a lease and is DELETEd by the next reserve call, so it re-reserves immediately; `failed` is skipped until `last_seen < now() - 6h`, then eligible again if a later search still returns the URL.
- Quota: every row `reserved` since UTC midnight counts against the lane quota regardless of final state — failed fetches spend budget. `LANE_QUOTAS × 0.9` = news 675, reddit 45, papers 180 inside the workspace's 1,000 fetch URLs/day and the provider's per-minute limits.
- Clearing a halt is manual: update/clear `halted_at`/`halt_reason` on `monid_lane_state` for the lane; otherwise the lane short-circuits with `halted=1` every cycle.

## Evidence commands (MiniPC, LAN IP)

```sh
# traceback + full context (grep -n gives line numbers, then sed that range of the same log)
ssh cv-minipc@192.168.88.7 "docker logs -t market-bench-live-spy-trader 2>&1 | grep -n 'MonidLaneError'"
ssh cv-minipc@192.168.88.7 "docker logs -t market-bench-live-spy-trader 2>&1 | sed -n '9090,9160p'"
# per-cycle yield, to prove transience around the failing cycle
ssh cv-minipc@192.168.88.7 "docker logs -t market-bench-live-spy-trader 2>&1 | grep 'Monid lane:' | tail -20"
```

Container log stamps are UTC; the market-open alert is ET. `trade_watch.py` counts these tracebacks, deduped per `(second, class: message)` pair — verdict is `worker exceptions=N`.
