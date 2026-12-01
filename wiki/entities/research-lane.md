---
tags: [engine, news, research, last30days, prompts, operations]
category: entity
---

# Research Lane (last30days)

A separate intake from the wire: four times per session day the `last30days` skill researches retail and community opinion, and the result lands in the same news corpus the trader already reads. The wire answers *what happened*; this lane answers *what the crowd believes*, which is the only signal the wire never carries.

Built 2026-12-01 in five commits (`773dba59` feature, `3c77f7f8` hardening, `972b917e` slot distribution, `b49ec1ab` receipts, `f16df26c` numeric dedupe and logging), then audited by three independent agents. This page is the record of why it looks the way it does, so a future session does not have to rediscover it.

## Design decisions and why

- **One corpus, not a second table.** Research rows live in `public.intraday_market_news` under two new `jev_choice` values (`RESEARCH_BRIEF`, `RESEARCH_CLAIM`), because every reader already points at that table and a parallel table would force each reader to union two sources — and make a silent starvation harder to see. `jev_choice` is free text with no CHECK, so no migration was needed for the discriminator.
- **Claims, not just a brief.** A full run ends in prose, which is fine for the 30-minute synthesis and useless in a 5-row prompt window. A cheap extraction pass distils 3-6 standalone claims; the brief row keeps the narrative for humans.
- **Receipts are first class.** `public.intraday_news_raw` stores one row per cited item with its full body, unique on `(source_id_hash, content_hash)`, so an edited thread appends a version instead of overwriting the text a claim rested on. This is the product promise: every claim is checkable.
- **Raw is a separate table because readers use `select("*")`.** A long text column on the hot table would ride every PostgREST response and tool call. Size was never the argument — 4 runs/day of 6 KB briefs is ~9 MB/year.
- **The trader sees opinion, labelled.** Three claims render under `### COMMUNITY SIGNAL (unverified retail opinion, not fact — never a catalyst)`, cached 5 minutes, omitted entirely when empty. Wire headlines keep their five slots untouched.
- **Cadence is about novelty, not cost.** A run re-reads a 30-day corpus, so back-to-back runs share ~95% of their evidence. Four anchored slots (08:00, 11:00, 14:00, 16:30 ET) plus one Saturday capture the deltas; more often just re-writes the same opinions.

## Data model

| Object | Key | Notes |
|---|---|---|
| `intraday_market_news` (`RESEARCH_BRIEF`) | `source_id_hash = sha256("brief:"+run_id)` | Full prose in `summary`, `metadata.claim_count` |
| `intraday_market_news` (`RESEARCH_CLAIM`) | `sha256("claim:"+normalised text)` | `jev_confidence` = relevance 0-100, `metadata.support_urls` + `support_hashes` |
| `intraday_news_raw` | `(source_id_hash, content_hash)` | Identity includes the source, so two outlets sharing a URL keep separate attributions |
| `research_runs` | `run_id` | Slot, topic, engine plan, per-lane `source_status`, counts, `status` = ok / empty / partial / failed |

`intraday_market_news.metadata` was added by `supabase/migrations/20261130200000_research_ingest.sql`, which also creates the two tables with RLS (service-role only) and a `NOTIFY pgrst, 'reload schema'`.

## Code map

- `apps/engine/analysis/research_ingest.py` — normalisation, dedupe, caps, writes. Entry point `ingest_research_payload(payload, sb_client=None)`.
- `apps/engine/scripts/ingest_research.py` — CLI (`--payload path.json`, `--dry-run`); exits non-zero on `partial`/`failed`.
- `apps/engine/trading/community_signal.py` — claim cache (300 s), prompt rendering, `COMMUNITY_CLAIM_LIMIT = 3`.
- `apps/engine/analysis/intraday_news.py::get_recent_community_claims` — round-robin across runs, at most two claims per run.
- `apps/engine/core/prompt_safety.py` — `sanitize_prompt_field` / `sanitize_prompt_source`.
- `apps/engine/trading/runner.py::synthesize_recent_news` — reads claims alongside wire rows, labelled unverified.

## Redundancy rules (three of them, all needed)

1. **Claim text hash** — exact repeats, case/whitespace-insensitive.
2. **7-day Jaccard at 0.6** on normalised headlines.
3. **URL set check** — an equal support-URL set, or a strict subset with at least two cited sources, means the same evidence reworded. A single shared URL is *not* enough: that is new analysis of shared evidence.
4. **Shared numeric facts** — two or more shared numeric tokens plus ≥0.30 wording similarity. Added after the first live day: the 11:00 claim "December 9 FOMC priced for a 25bp hike, 95% Polymarket / 97% Kalshi" restated the 08:00 claim at only 0.40 similarity, so the threshold alone was blind to it. Market claims are numeric; the numbers are the identity.

## Untrusted input

Every field is scraped text. Storage keeps it faithfully (receipts must match the source); rendering sanitises it:

- one line, control/zero-width characters removed, `#` and backticks stripped anywhere;
- source labels truncated at the first character outside `[A-Za-z0-9_./@ -]`;
- fields capped at 200 characters.

Without this, a claim containing a newline plus `### BREAKING HEADLINES:` forged a prompt section next to the trade instruction. The same sanitiser runs on wire headlines and on the 30-minute synthesis prompt, because its output is stored and re-injected.

## Volume guards

25 claims and 200 receipts per run, 64 KB per body, 2 MB per payload, upserts chunked (100 rows, 25 for receipts). A failed batch marks the run `partial` and exits non-zero; before this, a 5 MB batch was rejected with every receipt silently lost while the run still read `ok`.

## Operations

| What | Where |
|---|---|
| Slot procedure | `~/.hermes/prompts/research_slot.md` |
| Slot cron jobs | `86d4e5a47545` (08/11/14 weekdays), `e0310f6d9403` (16:30), `daf7d304bea5` (Sat 10:00) — all `skills: [last30days]`, terminal only |
| Slot watchdog | `c125e1c95e86`, `*/30 7-17 * * 1-6`, script `~/.hermes/scripts/research_slot_audit.py` |
| Daily line | `3b8e23d72409`, `5 17 * * 1-5`, script `~/.hermes/scripts/research_daily_line.py` |
| Alert policy | Silent on the lane's first day; alerts after two consecutive missed slots; monitors the Reddit lane only |

The watchdog reads the production PostgREST endpoint (`SUPABASE_PROJECT_URL` in `apps/engine/.env`); `RESEARCH_AUDIT_BASE_URL` overrides it for local probing.

## Source policy (2026-12-01)

- **X: disabled.** The account was banned; the cookie session closed-gate mid-run (18 posts kept from the first pass, then refused). `AUTH_TOKEN`/`CT0` are commented out in `~/.config/last30days/.env` (backup `.env.bak-20261201`), and both the slot procedure and the watchdog treat the lane as absent. X was carrying most of the yield (12 of 22 receipts, 5 of 6 claims in the 08:00 run), so expect 1-3 claims per run until it returns.
- **ScrapeCreators: exhausted (HTTP 402).** It meters TikTok, Instagram, YouTube and the optional Reddit/YouTube backfill; those lanes contributed zero claims. Do not buy credits for them.
- **Working lanes:** Reddit (`r/wallstreetbets`, `r/options`, `r/Daytrading`, `r/stocks` via the browser session), Polymarket, Kalshi, Hacker News, Digg, Brave web search.

### Re-enabling X later

1. Warm up a new account by hand (a fresh cookie read mid-session is what closed the gate).
2. Put `AUTH_TOKEN` and `CT0` back in `~/.config/last30days/.env`.
3. Edit `~/.hermes/prompts/research_slot.md`: remove the "skip X" paragraph.
4. Fire one slot manually (`cronjob_manage run` on `86d4e5a47545`), confirm `source_status.x == "ok"` in `research_runs`.
5. Only then add `x` back to `_lane_problems` in `research_slot_audit.py`.

The paid alternative is the X API at $0.005 per post read (~$5-8/month at our volume, 24 h dedupe); a bearer-token lane is not implemented.

## Failure modes seen live

- Dead URL-subset rule: candidates carried `support_urls` under `metadata` while the comparison read the top level — the rule never fired.
- Prompt injection through claim text and source labels.
- A rejected oversized batch lost every receipt while the run reported `ok`.
- Re-ingesting a `run_id` deduped against its own rows and reported `claim_count: 0`.
- One flood run filled all three prompt slots; now two per run, round-robin.
- Cross-run numeric repeats below the wording threshold (see rule 4 above).
- Slot labels drifted (`"11:00 ET"`, `"08:00"`); now canonical `HH:MM`.

## Verifying a run

```
docker exec market-bench-archive-db psql -U postgres -d market_bench_archive -c \
  "select run_id, slot, status, claim_count, duplicate_suppressed, raw_count from research_runs order by started_at desc limit 3;"
```

Healthy looks like: `status = ok`, `claim_count 1-6`, `raw_count` 15-30, `duplicate_suppressed` occasionally non-zero (a run that always suppresses zero is a dedupe smell), and the trader log line `Community signal: N research claim(s) in prompt` every turn.

## Related

- [[entities/intraday-news]]
- [[entities/live-agent-trader]]
- [[entities/database]]
- [[entities/last30days-research-skill]]
