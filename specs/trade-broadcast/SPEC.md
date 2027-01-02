# Live Trade Broadcast to Telegram & Discord

## Goal

Publish every executed paper trade in the owner's portfolios to a public Telegram
channel and a Discord channel while it is still actionable, without a single
trading code path knowing the feed exists — and without ever posting the same trade
twice.

"Still actionable" is two minutes: the audience is meant to mirror these trades at
roughly the price we got, so a trade announced later than that is not a late post,
it is a wrong one. A gap is honest; a stale price is not.

## Ideal end state

1. **One choke point.** A trigger on `public.trades` queues the event inside the
   trade's own transaction, so a writer added next year is covered for free and no
   call site can forget to notify.
2. **The feed can never break trading.** Any failure in the enqueue path is a
   `WARNING` in a log, never a rolled-back trade, never a failed order.
3. **Delivery state is durable and per channel.** "Telegram delivered, Discord
   failed" is representable; a restart resumes; a 429 from one channel cannot stall
   the other.
4. **At most one post per economic event, per channel.** A rebuilt trade is silent;
   a crash produces a visible `delivery unknown`, never a second post.
5. **Nothing stale is ever published.** A trade older than two minutes at send time
   fails as `stale` instead of appearing in a live feed; an outage drops its window
   rather than dumping it late.
6. **Rate limits are respected by construction** — pacing is per message, shared by
   every sender, and no burst can exceed Telegram's ~20/min or Discord's ~30/min.
7. **The message is honest.** It carries the trade's own session stamp, never the
   send time; it publishes ledger rows without claiming a venue fill; it quotes the
   product's own disclaimer.
8. **It is provable.** A dead feed fails a probe rather than looking like a quiet
   market, and the invariants are asserted by tests that run without network.

**Status: v7 — implemented and verified (2026-12-05). Migrations `…120000`,
`…130000`, `…140000`, `…150000` are applied to the primary. The relay is not yet deployed.
Changelog and the full implementation report are at the bottom.**

## Prior Art (QMD)
- `[[entities/live-agent-trader]]` — ledger-then-attest flow the feed narrates.
- `[[entities/database]]` — idempotent migrations, `NOTIFY pgrst` on the replica.
- `[[entities/secondary-minipc-edge]]` — MiniPC services, rsync deploy, write routing.
- `[[concepts/env-based-secrets]]`, `[[concepts/supabase-grant-convention]]`,
  `[[concepts/test-latency-guards]]`, `[[concepts/hybrid-database-archival]]`.

## Verified Facts (measured 2026-12-05 against the primary)
- `public.trades` is the only ledger for every in-scope lane. Writers: `execute_portfolio_trade`
  RPC, direct inserts (`execution/sector_trading.py`, `stock_picks_trading.py`, `daily_trading.py`),
  SQL leg functions (`open/close_daily_session_leg`, `execute_sector_rebalance`), repair scripts.
  One `AFTER INSERT` trigger covers all of them.
- Exits are insert-complete: 454/454 `SELL` and 402/402 `COVER` rows carry `realized_pnl` at insert,
  none zero. Entries are the opposite: 402/418 `SHORT` rows and 188 `BUY` rows carry a projected PnL,
  and the rebalance RPC writes `0` on entries. **The signal test is the only correct exit gate.**
- `trades.reasoning` is NULL on 94% of rows; 86 real prose rows exist (`live-spy-trader`,
  `sys-sentiment-fader`, `sys-future-forces`) with no `decision_id`, plus internal ops markers
  (`session-exit:credited`, `settled by repair: …`, `Automatic dust position cleanup`).
  Rationale sources: `decisions.reasoning` (150/150 joins, p50 576 chars, numbered scaffolding),
  `daily_stock_picks.reasoning` (264/264, unique on (basket_id,ticker), avg 219 chars).
- `trades.executed_at` is a **scheduled session stamp, not a write clock**: daily lanes insert
  63 min to 37 h later, sector live inserts 27-96 min later (hardcoded `13:30Z`/`20:00Z`, no DST),
  and the atomic rebalance writes a full week including Friday-stamped exits inside the Monday
  transaction. There is no `created_at` column.
- Volume: 45 six-leg baskets per session day, all inside one 10 s tick (270 legs); 14 portfolios
  in a single second; 1,830 trades total, 1,210 in scope. Collisions on
  `(portfolio_id,ticker,signal,executed_at)` exist and are **two-lot exits**, not duplicates
  (XLV SELL 13@184.997455 pnl 76.15 vs 4.88).
- Pinned `postgrest==2.27.3` has no `select()` on an update builder and cannot increment a column.
  `hashtext(uuid)` does not exist on PG 15.4. `ALTER TABLE IF EXISTS … ENABLE ROW LEVEL SECURITY`
  fails `tests/test_migration_grants.py` (regex-anchored). New tables are born with full CRUD for
  `anon`/`authenticated` via `pg_default_acl`.

## Decisions
1. **Identity:** `TELEGRAM_TRADE_BOT_TOKEN`, `TELEGRAM_TRADE_CHAT_ID`,
   `DISCORD_TRADE_WEBHOOK_URL`. Namespaced on purpose — the repo has no such keys and Hermes
   already owns unsuffixed `TELEGRAM_BOT_TOKEN` on this host.
2. **At-most-once per (economic event, channel), except in the crash window.** A delete-then-reinsert
   lane re-inserts the same economic event under a new trade id; the content key plus cancel-on-delete
   makes that silent. A duplicate post is worse than a suppressed rebuild. Neither provider takes an
   idempotency key, so a kill between a 200 and the status UPDATE can still re-post after the lease
   expires; that window is bounded to one message, not one batch, by the single-message claim.
3. **Daily lanes stay in scope**, labelled with their session stamp. They are live 30 s session
   lanes ([[concepts/daily-spy-live-trading]]), not post-hoc evaluators — but a row can still be
   written late by the legacy backfill or a CI retry, so every leg renders its **ET session stamp**
   and never the send time. Without that stamp a 37-hour-late post would read as live.
4. **No venue gating.** `alpaca_status` (190 NULL / 119 ERROR / 60 EXPIRED) describes the one-share
   attestation, not the paper ledger. The ledger row is the trade.
5. **Out of scope:** recipe/user bots (`strategy_recipes.paper_trades` / `paper_positions` JSONB, never
   `public.trades`), `test_model`, the 8 archived owners.

## Acceptance Criteria
- WHEN `supabase/migrations/20261205120000_create_trade_broadcast_outbox.sql` runs, THE SYSTEM SHALL
  create `public.trade_broadcasts` with: `id`, `trade_id UUID` (**no FK**), `channel TEXT NOT NULL
  CHECK (channel IN ('telegram','discord'))`, `portfolio_id UUID NOT NULL`, `owner_id TEXT NOT NULL`,
  `ticker`, `signal`, `quantity`, `price`, `realized_pnl NUMERIC NULL`, `reason TEXT NULL`,
  `executed_at TIMESTAMPTZ NOT NULL`, `status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN
  ('pending','sending','sent','failed','canceled'))`, `claim_count INT NOT NULL DEFAULT 0`,
  `send_attempts INT NOT NULL DEFAULT 0`, `claimed_at`, `next_attempt_at`, `sent_at`,
  `provider_message_id TEXT NULL`, `error TEXT NULL`, `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`;
  `UNIQUE (trade_id, channel)`; `UNIQUE NULLS NOT DISTINCT (portfolio_id, ticker, signal, executed_at,
  quantity, price, realized_pnl, channel)`; index on `(channel, status, next_attempt_at, created_at)`;
  `deliver_by TIMESTAMPTZ NOT NULL` — always `executed_at + interval '2 minutes'`, set by the
  trigger; the column default (`now() + 2 minutes`) is only a fallback for a manual insert.
- WHEN the same migration runs a second time, THE SYSTEM SHALL succeed: `CREATE TABLE IF NOT EXISTS`,
  `CREATE OR REPLACE FUNCTION`, `DROP TRIGGER IF EXISTS`, `DROP POLICY IF EXISTS` before every
  `CREATE POLICY`, and the literal statement `ALTER TABLE public.trade_broadcasts ENABLE ROW LEVEL
  SECURITY` (no `IF EXISTS` — the gate regexes it), one policy whose name and `ON` clause sit on the
  same line, `REVOKE ALL … FROM anon, authenticated`, `GRANT SELECT, INSERT, UPDATE, DELETE … TO
  service_role`, and a final `NOTIFY pgrst, 'reload schema'`.
- WHEN the migration creates `public.trade_broadcast_pacer`, THE SYSTEM SHALL give it the same RLS,
  policy, revoke and grant treatment (one row, `id INT PRIMARY KEY CHECK (id = 1)`,
  `telegram_next_at TIMESTAMPTZ`, `discord_next_at TIMESTAMPTZ`, seeded with `ON CONFLICT DO NOTHING`).
- WHEN a row is inserted into `public.trades`, THE SYSTEM SHALL enqueue inside an **exception-guarded
  subtransaction** (`BEGIN … EXCEPTION WHEN OTHERS THEN RAISE WARNING`) so no enqueue failure can ever
  roll back a trade, and SHALL queue two rows (one per channel) only when: the owner resolves from
  `portfolios`, the owner is not `test_model` and not in the inlined archived list, and
  `executed_at BETWEEN now() - interval '2 minutes' AND now() + interval '1 hour'` — the live
  window. A trade older than two minutes is not actionable at our price, so it is never announced;
  this is also what makes backfills and nightly repair silent.
  `realized_pnl` SHALL be copied only for `SELL`/`COVER`; `reason` SHALL be resolved by strict joins —
  `decisions` on `decision_id`, then `daily_stock_picks` on `(basket_id, ticker)` for `sys-picks-%`
  ordered by `created_at DESC LIMIT 1` — and SHALL fall back to `trades.reasoning` unless it matches
  an ops marker (`^session-`, `^settled by repair`, `^Automatic dust`, `^Sector rebalance`).
  Inserts SHALL use `ON CONFLICT DO NOTHING`.
- WHEN a `trades` row is deleted, THE SYSTEM SHALL flip its unsent outbox rows to `canceled` in an
  exception-guarded `AFTER DELETE` trigger — including rows already `sending` (a claimed row whose
  lease expired would otherwise still post for a trade that no longer exists). The content key keeps
  that event suppressed thereafter.
- WHEN `public.claim_trade_broadcasts(p_channel TEXT, p_limit INT DEFAULT 1,
  p_stale_seconds INT DEFAULT 90)` is called, THE SYSTEM SHALL: scan candidate portfolios
  `GROUP BY portfolio_id ORDER BY min(created_at)` **without a LIMIT**, take
  `pg_try_advisory_xact_lock(hashtextextended(portfolio_id::text, 0))` per portfolio, `CONTINUE`
  past a portfolio it cannot lock (so a locked head cannot starve the queue) and `EXIT` once
  `p_limit` portfolios are claimed; claim **all** eligible rows of each claimed portfolio in one
  `SELECT … FOR UPDATE SKIP LOCKED` + `UPDATE … RETURNING`, predicate `channel = p_channel AND
  (status='pending' OR (status='sending' AND claimed_at < now() - make_interval(secs=>p_stale_seconds)))
  AND (next_attempt_at IS NULL OR next_attempt_at <= now()) AND send_attempts < 5 AND deliver_by > now()`;
  set `status='sending'`, `claim_count = claim_count + 1`, `claimed_at = now()`; return the claimed
  rows **globally** ordered by `(created_at, id)`. `p_limit` defaults to 1 because a claim must not
  own more paced work than its lease covers. It SHALL be `SECURITY DEFINER SET search_path = public`,
  `REVOKE`d from `public, anon, authenticated`, `GRANT EXECUTE … TO service_role`.
  The claim holds no pacer state; pacing is a separate per-message reservation.
- WHEN `python3 -m notifications.relay --loop|--drain` runs, THE SYSTEM SHALL:
  (a) call `expire_trade_broadcasts()` once at start;
  (b) for each channel, call `reserve_trade_broadcast_slot(channel, 3000|2000)` **before every
  message** and sleep until the returned instant — pacing is per message, because one claim returns a
  whole portfolio and Telegram's limit (~20 msg/min) is per message;
  (c) send with `httpx` (`Timeout(connect=5, read=10)`) and an explicit `User-Agent` (Cloudflare
  answers 403 `error code: 1010` to default library UAs on `discord.com`);
  (d) on `429`: set the rows back to `status='pending'`, `claimed_at=NULL`,
  `next_attempt_at = now() + retry_after`, set the channel pacer column to `now() + retry_after`, and
  do **not** charge `send_attempts`;
  (e) on `5xx` or `Timeout`/`ConnectError`: increment `send_attempts` once, set `next_attempt_at` with
  exponential backoff; a timeout is terminal for that attempt (the provider may have accepted it — the
  message is not resent blind);
  (f) mark a whole rendered message `sent` in ONE statement (`WHERE trade_id = ANY(...) AND channel=...`)
  with that message's `provider_message_id`, so a crash cannot leave half a message marked;
  (g) never log a request URL.
  `--loop` ticks every 2 s. `--drain` runs until empty or a 300 s deadline, exits 0 only when the
  outbox is empty, and exits non-zero when rows remain (so CI cannot report success on a feed that
  delivered nothing).
- WHEN a message renders, THE SYSTEM SHALL use two renderers: Telegram = `parse_mode=HTML` +
  `html.escape` + `link_preview_options.is_disabled`; Discord = markdown with `*_~|\`` escaped,
  `<@`/`<@&`/`@everyone`/`@here` neutralised, `allowed_mentions={"parse": []}`, `flags: 4`, and
  `?wait=true`. Both SHALL include side/qty/ticker/price/notional, signed realized PnL only on
  `SELL`/`COVER`, the owner id verbatim, the trade's **ET session stamp** per leg (`Dec 5 15:00 ET`),
  `https://benchify.dev/portfolios/<portfolio_id>`, a sanitized reason (strip URLs, mentions, bidi
  controls; strip leading `N. ` numbering; cap 140 chars; markers drop the line), and the footer
  `Paper trading only. Not financial advice. No returns guaranteed.`
  Messages SHALL be split on a **rendered-length budget** (accumulate legs until the next leg would
  exceed the cap, then flush), measured in UTF-16 units: ≤3900 Telegram, ≤1900 Discord. Overflow
  SHALL truncate and log, never raise.
- WHEN `--dry-run` runs, THE SYSTEM SHALL render from a plain `SELECT … WHERE status='pending'` and
  make **no** claim UPDATE and no HTTP call.
- WHEN a trade workflow finishes, THE SYSTEM SHALL run `--drain` with `always() &&` prefixed to the
  gate, in `sector-trade.yml` (`steps.determine_action.outputs.skip != 'true'`), `daily-predictor.yml`
  (`steps.cmd.outputs.command == 'picks-trade'`), and `frontier-tech.yml` / `future-forces.yml` /
  `smid-compounder.yml` (`inputs.dry_run != true`, boolean, unquoted), each in its own step `env:`
  block with `SUPABASE_PROJECT_URL`, `SUPABASE_SERVICE_ROLE_KEY` and the three channel keys, and
  `continue-on-error: true`. `sector-trade.yml` and `future-forces.yml` already set job-level
  `defaults.run.working-directory: apps/engine` → `PYTHONPATH=. ./venv/bin/python3 -m
  notifications.relay --drain`; the other three `cd apps/engine` inside the run block. Never in
  `ci.yml`, `sync-alpaca.yml`, `update-barometer.yml`.
- WHEN `docker/archive/deploy_secondary.sh cv-minipc@minipc` runs, THE SYSTEM SHALL start
  `trade-broadcast` (`python3 -m notifications.relay --loop`, `restart: unless-stopped`,
  `container_name: market-bench-trade-broadcast`, `env_file ../../apps/engine/.env`,
  `environment: SUPABASE_PROJECT_URL: http://archive-proxy:80` to avoid a Cloudflare hairpin,
  memory 256M, healthcheck = `/proc/1/cmdline` contains `notifications.relay`, `start_period: 20s`)
  and SHALL poll `healthy` + `State.Status == running` **after** the chained `restart archive-postgrest`
  (`RestartCount` is cumulative for the container's lifetime — every host reboot would fail the gate),
  then run `exec -T trade-broadcast python3 -m notifications.relay --dry-run` as the functional probe.

## Red Tests (must fail before code)
Hermetic, engine-side (no database, no sockets):
- `notifications/test_relay.py::test_discord_failure_does_not_resend_telegram`
- `notifications/test_relay.py::test_429_sets_backoff_and_charges_no_attempt`
- `notifications/test_relay.py::test_ambiguous_timeout_is_failed_not_retried`
- `notifications/test_relay.py::test_permanent_failure_is_terminal_and_not_retried`
- `notifications/test_relay.py::test_pacing_is_reserved_once_per_message_not_per_claim`
- `notifications/test_relay.py::test_intent_is_marked_after_the_slot_and_before_the_send`
- `notifications/test_relay.py::test_a_short_mark_aborts_the_send`
- `notifications/test_relay.py::test_release_is_used_instead_of_mark_attempt_for_unattempted_messages`
- `notifications/test_relay.py::test_no_credentials_exits_nonzero_so_restart_cannot_spin_silently`
- `notifications/test_relay.py::test_dry_run_fails_when_trades_arrive_but_the_outbox_is_empty`
- `notifications/test_message.py::test_reason_is_escaped_on_telegram_and_capped`
- `notifications/test_message.py::test_discord_payload_has_no_html_entities`
- `notifications/test_message.py::test_length_is_measured_in_utf16_units`
- `notifications/test_transport.py` (timeout vs connect classification, retry_after, no URL in errors)
- `tests/test_trade_broadcast_scope.py::test_inlined_archive_list_matches_config`
- `tests/test_trade_broadcast_scope.py::test_outbox_has_no_foreign_key_to_trades`
- `tests/test_migration_grants.py` passes for both migrations (grants + RLS + policy, both tables).

Database behaviour (throwaway Postgres, `bash scripts/test_trade_broadcast.sh`):
`supabase/tests/trade_broadcast_test.sql` asserts two rows per in-scope trade, NULL PnL on entries,
scope exclusions, two-lot exits vs a rebuild, claim-once, cancel-on-delete, a 429 not charging an
attempt, and the `deliver_by` / attempt-cap terminal states.

**Ordering contract:** per channel, FIFO by `created_at`; the channels are independent, and a channel
is drained by a round-robin pass: one message per channel per round, because the two
pacing budgets are independent and draining Telegram to empty would put the last
Discord post at ~70 s on a 14-portfolio burst. There is no cross-channel ordering
guarantee — a Discord post may precede the Telegram post for the same trade.

## Non-Goals
- No backfill of history; nothing stamped older than 48 h is queued.
- No web/UI change, no per-user or recipe-bot feed, no inbound commands, no webhook signing.
- No `alpaca_status` gating, no `reasoning_trace` fallback (raw chain-of-thought must never ship).
- No reconciler that deletes duplicate posts: at-most-once is enforced at enqueue.

## Permitted Paths
- `specs/trade-broadcast/SPEC.md`
- `supabase/migrations/20261205120000_create_trade_broadcast_outbox.sql`
- `supabase/migrations/20261205130000_trade_broadcast_delivery_fixes.sql`
- `supabase/migrations/20261205140000_trade_broadcast_send_intent.sql`
- `supabase/migrations/20261205150000_trade_broadcast_live_window.sql` (enqueue guard later updated in `db/migrations/20261209190000_archive_three_superseded_agent_books.sql`, `20261219140000_trade_reasoning_snapshot.sql`, and `20261227120000_auto_go_research_swarm.sql`)
- `apps/engine/notifications/{__init__,relay,message,transport}.py` + colocated `test_*.py`
- `apps/engine/tests/test_trade_broadcast_scope.py`
- `apps/engine/.env.example`, `apps/engine/scripts/check_trade_channels.py`,
  `apps/engine/secret_scanner.py` + `apps/engine/tests/test_secret_scanner.py`
- `apps/engine/ruff.toml` (add `notifications` to `known-first-party`, or `ruff check` fails I001)
- `supabase/tests/trade_broadcast_test.sql` + `scripts/test_trade_broadcast.sh` (DB-behaviour tests:
  CI has no Postgres, so trigger/claim behaviour is proven by the throwaway-container script, while
  `apps/engine/tests/test_trade_broadcast_scope.py` asserts SQL text + config parity only)
- `scripts/set_trade_broadcast_secrets.sh`
- `.github/workflows/{sector-trade,daily-predictor,frontier-tech,future-forces,smid-compounder}.yml`
- `docker/archive/docker-compose.secondary.yml`, `docker/archive/deploy_secondary.sh`, `docker/archive/README.md`
- `wiki/entities/secondary-minipc-edge.md`, `wiki/entities/database.md`

## Forbidden Red-Line Paths
- `apps/engine/execution/portfolio.py`, `apps/engine/execution/{sector_trading,stock_picks_trading,daily_trading,daily_session_ledger}.py`
- `apps/engine/trading/*`, `apps/engine/pipeline/decision_processor.py`, `apps/engine/recipes/*`
- `packages/config/*`, `apps/engine/core/models.py`, `apps/engine/core/prompt_safety.py`
- `apps/engine/requirements.txt` / `.lock` (no new dependencies; `httpx` and `pytest-asyncio` exist)
- Any migration that alters `trades`, `portfolios`, or `execute_portfolio_trade`

## Verification Commands
- `cd apps/engine && ./.venv/bin/python3 -m pytest notifications/ tests/test_trade_broadcast_scope.py tests/test_migration_grants.py tests/test_architecture_fitness.py -q`
- `cd apps/engine && ./.venv/bin/python3 -m pytest -n auto --cov=. --cov-fail-under=70 -q` (CI parity;
  `notifications/` is not omitted from coverage)
- `./apps/engine/.venv/bin/ruff check apps/engine/ && ./apps/engine/.venv/bin/ruff format --check apps/engine/`
- `ALLOW_REDLINE_EDIT=1 ./.agents/skills/verify/scripts/verify.sh --engine` (the new migration, the
  five workflows and `secret_scanner.py` all trip `gate_policies.py`'s red-line regexes; CI needs the
  `allow-redline-edit` label on the PR)
- `python3 apps/engine/wiki_lint.py` (both wiki pages are edited)
- `bash scripts/test_trade_broadcast.sh` (throwaway Postgres 15: apply twice, trigger behaviour,
  concurrent claim, grants)
- Apply the migration on the **primary** with a rolled-back `psql -1` dry run first, confirm the standby
  replayed it, then `NOTIFY pgrst` / restart as usual.
- `python3 apps/engine/scripts/check_trade_channels.py` (both channels, one test card each).
- On `/ship`: `git -C <main checkout> pull --ff-only origin main` → `./docker/archive/deploy_secondary.sh cv-minipc@minipc`
  → md5 of `notifications/relay.py` matches locally, on the MiniPC checkout and inside the container
  → poll health `healthy` / `RestartCount 0` → `exec … --dry-run` exits 0 → one live trade posts both channels.

## Changelog (v1 → v2, every item verified against the live DB or PG 15.4)
1. Content key now includes `channel` (v1 dropped the Discord row of **every** trade) and
   `realized_pnl` with `NULLS NOT DISTINCT` (v1 dropped the two-lot exits).
2. Enqueue wrapped in an exception-guarded subtransaction; v1 could roll back a trade on any error.
3. Recency window replaced: v1's 15-minute `executed_at` guard dropped 67% of the ledger (daily
   63 min-37 h late, sector 27-96 min late) and had no upper bound (v1 would post a week's exits
   four days early).
4. `hashtext(uuid)` → `hashtextextended(portfolio_id::text, 0)`; `hashtext(NULL)` evaluates to NULL
   and silently skipped the lock.
5. Claim: `p_channel`, defaults, `GRANT EXECUTE` to `service_role` (v1 revoked and never re-granted →
   401), `next_attempt_at` filter, `send_attempts` split from `claim_count`, pacer split per channel.
6. `CREATE POLICY` + `DROP POLICY IF EXISTS` added, pacer table given the same gate treatment,
   `ENABLE ROW LEVEL SECURITY` without `IF EXISTS` (all three required by `test_migration_grants.py`).
7. Rendering: two renderers (v1 applied `html.escape` to Discord), length-budget splitting and UTF-16
   measurement (an 8-leg count rule overflowed at 60-char reasons and mis-measured emoji).
8. Deploy: healthcheck is a process check (the relay has no HTTP port), the probe polls after the
   postgrest restart, `SUPABASE_PROJECT_URL` pinned to the local proxy, migration applies before deploy.
9. Workflow gates get `always() &&`, and `inputs.dry_run != true` unquoted (v1's string compare
   fails open on a dry run).
10. Explicit `User-Agent` on every send: verified live during preflight, `python-urllib` gets 403
    `error code: 1010` from Cloudflare on `discord.com` before Discord ever sees the request.

## v2 → v3 (after executable simulation + a real Postgres run)
11. **Pacing moved from per claim to per message.** 1000 ms per claim call let one claim emit 21
    messages at once: measured 45 attempts in the first 60 s (2.25x Telegram), 30 x 429. New
    `reserve_trade_broadcast_slot(channel, 3000|2000)` is called before every send; the claim no
    longer touches the pacer.
12. **Claim bounded to one portfolio (p_limit=1) and returns globally ordered rows.** 20 portfolios
    per claim owned 60 s of paced queue against a 90 s lease; with two senders that produced 18
    duplicate posts at *correct* pacing. `RETURN QUERY` per portfolio also broke the stated ordering.
13. **429 releases the row**: `status='pending'`, `next_attempt_at = now()+retry_after`, pacer column
    pushed out. Measured before the fix: `retry_after=30` was delivered at 92.85 s because the lease,
    not the provider, decided.
14. **`deliver_by` terminal state + `expire_trade_broadcasts()`.** A permanent 429 never charges
    `send_attempts`, so the 5-cap could never fire (measured: claim_count 14, send_attempts 0 after
    1200 s, still retrying).
15. **Cancel now includes `sending`** — a claimed row whose lease expired could otherwise post for a
    deleted trade.
16. **Content key adds `quantity` and `price`** — two same-stamp entries of one ticker collapsed.
17. **Lock-skip no longer consumes the limit**: the candidate query has no LIMIT and the loop keeps
    scanning, so 20 locked portfolios at the head cannot starve the remaining 25 (measured: 0 of 540
    rows sent in 300 s before the fix).
18. **`--drain` exits non-zero when rows remain** and gets a 300 s deadline (45 messages x 3 s is
    already 135 s; the old 120 s deadline could never clear one burst).
19. **Workflow working directories and the red-line gate** (`ALLOW_REDLINE_EDIT=1`, PR label) are
    named, and `ruff.toml` is a permitted path — `notifications` is not in `known-first-party`, so
    `ruff check` fails I001 on the first import.
20. **DB-behaviour tests move to `supabase/tests/*.sql` + `scripts/test_trade_broadcast.sh`**; CI has
    no Postgres and `conftest.py` blocks sockets, so the engine-side test asserts SQL text and config
    parity only.
21. **Verified, not assumed:** the migration applies twice; `UNIQUE NULLS NOT DISTINCT` splits the
    XLV/XLK two-lot pair and collapses a rebuild; the exception guard keeps the trade insert alive
    under 42501 and under a deliberate `RAISE`; delete+reinsert queues 0 rows; 10 concurrent claim
    sessions over 200 rows produced 200 claims, 0 duplicates.

## v3 → v4 (post-deploy verification, after the migration went live)
22. **Delivery fixes shipped as a second migration** (`20261205130000_...`): `mark_*` no longer
    resurrects a `canceled` row (a deleted trade could still be posted), retries get a 1 ms floor
    (a 0 ms retry was immediately re-claimable and stranded sibling rows), and
    `mark_trade_broadcast_failed` gives a permanent 4xx and an ambiguous timeout a terminal state.
23. **An ambiguous timeout is not retried.** A read timeout may have been accepted by the provider;
    the row fails as `uncertain` instead of duplicating. Only connect errors retry.
24. **The drain is guarded.** A PostgREST 5xx used to kill PID 1, and the deploy's `RestartCount != 0`
    gate then failed a healthy deploy; the probe now checks `State.Status` and the loop logs and
    continues.
25. **The session stamp is rendered.** Decision 3 promised it and the renderer dropped it, so a
    late daily row read as live. Each leg now carries `Dec 5 15:00 ET`.
26. **`--dry-run` fails on a dead feed**: non-zero when a requested channel has no credentials, or
    when trades exist in the last 48h with an empty outbox (a broken trigger looks exactly like a
    quiet market). No credentials exits 2, so `restart: unless-stopped` cannot spin a silent
    zero-exit loop.
27. **Wiki reconciled** with the code: `trades` is a ledger row not a fill record, `NO_MIRROR` is a
    real live status, the virtual-SHORT question now matches the daily lane's secondary-account
    receipt, the grant convention documents that new tables inherit `pg_default_acl` grants (hence
    the mandatory `REVOKE`), the edge inventory is ten services, and
    `concepts/trade-broadcast-feed.md` records the design.
28. **Behaviour tests exist**: `scripts/test_trade_broadcast.sh` boots a throwaway Postgres 15,
    applies both migrations and runs `supabase/tests/trade_broadcast_test.sql`, which asserts the
    enqueue, dedupe, cancel, claim, 429 and terminal-state invariants.

## Open (deliberately deferred, not blocking)
- `secret_scanner.py` has no Telegram-token or Discord-webhook pattern, so either can be committed
  clean today. Add both patterns with tests in the same change.
- `daily_stock_picks` uniqueness on `(basket_id, ticker)` is transitive (`uq_daily_stock_basket` +
  `uq_stock_picks_ticker`), not a direct index; the join stays `ORDER BY created_at DESC` anyway.
- The enqueue exception guard makes a body bug silent (verified: a wrong column name queues 0 rows and
  only logs a WARNING). Mitigation is the verification step that asserts rows appear after a real
  insert, plus `--dry-run` failing loudly on an empty outbox while trades exist.
- A 429 on Telegram is chat-scoped: the pacer column absorbs it, but a single bad payload still
  costs one `send_attempt`. Acceptable at 5.

## Rollback
Four ordered steps, cheapest first — none of them alters a `trades` column:

1. `DROP TRIGGER trg_enqueue_trade_broadcasts ON public.trades;` and
   `DROP TRIGGER trg_cancel_trade_broadcasts ON public.trades;` in a new migration. From that point
   the feed stops at the source and no trade behaviour changes.
2. Revert the five workflow `--drain` steps (a backlog is advisory, a database error fails the step).
3. Remove the `trade-broadcast` compose service and redeploy the secondary.
4. `DROP FUNCTION public.claim_trade_broadcasts(text, integer, integer)`,
   `reserve_trade_broadcast_slot(text, integer)`, `expire_trade_broadcasts()`,
   `enqueue_trade_broadcasts()`, `cancel_trade_broadcasts()`;
   `DROP TABLE public.trade_broadcasts, public.trade_broadcast_pacer`; `NOTIFY pgrst, 'reload schema';`
   and restart `archive-postgrest` on the edge.

Step 1 is the whole user-visible switch. Steps 2–4 cost a deploy each and can wait.


---

# Implementation Report (2026-12-05)

## v5 → v6: send-intent marker

The duplicate window that no provider key can close. Verified facts behind it: Discord's Execute
Webhook accepts only `wait` / `thread_id` / `with_components` (no `nonce`), and Telegram's
`sendMessage` has no idempotency field, so the guarantee has to live on our side of the wire.

29. **`send_started_at TIMESTAMPTZ NULL`** on `trade_broadcasts`, written in one statement
    immediately before the HTTP call. Claim excludes marked rows; `expire_trade_broadcasts()` fails a
    marked row whose lease expired as `delivery unknown: not re-sent`, at the same 90 s lease the
    claimer uses and **not** gated on `deliver_by`.
30. **`mark_trade_broadcast_sending(p_ids, p_channel)` is all-or-nothing**: a partial mark raises
    inside a subtransaction and returns 0, so the relay aborts instead of posting a message whose
    legs another sender may also post.
31. **`release_trade_broadcasts(p_ids, p_channel)`** replaces `mark_attempt` on the "rest of this
    claim" path. It only touches unmarked rows, so a losing sender can never steal the winner's
    in-flight message — the defect the review caught.
32. **Retry and terminal writes clear the marker.** Without this a 429 returned the row to `pending`
    still marked, `mark_sending` then returned 0 forever, and the row could never send again.
33. **`delivery_key` was dropped from the plan.** Its input set was exactly the existing content
    key, and `UNIQUE (trade_id, channel)` is already the broadcast's identity; it would have been a
    second index over a bijection with no provider able to use it.
34. **`mark_sent` retries three times with a 200 already in hand** before declaring unknown — that
    closes the common cause (a one-off PostgREST blip) with no schema cost.

## v6 → v7: the live window (owner decisions, 2026-12-05)

35. **Two minutes, anchored to `executed_at`, not to the write clock.** `deliver_by =
    executed_at + interval '2 minutes'`, and the enqueue guard skips anything older than two
    minutes. The audience mirrors these trades; a price more than two minutes old cannot be
    mirrored, so publishing it is worse than dropping it. This replaces the 48 h heuristic, and it
    is what makes every backfill and repair silent without a second rule.
36. **The sweep will not kill a message mid-flight.** The deadline arm requires
    `send_started_at IS NULL`; a marked row is resolved by the `delivery unknown` arm after its
    lease. Otherwise a send that straddled the two-minute boundary would be posted and then
    recorded as stale, which is the one way to both post and lose.
37. **Latency budget, stated as arithmetic rather than a hope.** Telegram's cap is ~20 messages/min,
    so 3 s per message is the floor. Worst observed burst is 14 portfolios in one second = 42 s.
    The 60 s ceiling binds at 20 messages; beyond that the choice is exceed 60 s or coalesce, and
    coalescing is a content decision we have not taken. Logged, not silently absorbed.
38. **Channels are drained round-robin, not one after the other.** Sequential delivery cost Telegram's
    full 42 s before Discord's first slot; a 14-portfolio burst therefore put the last Discord post at
    ~70 s, past the 60 s budget the owner set. The two pacer columns are independent, so a round-robin
    pass spends them in parallel: worst case is now `max(42 s, 28 s) = 42 s` for both channels. The loop
    also stops idling after real work (it slept 2 s even when it had just sent), which removed up to
    `interval` seconds of added lag per message.
39. **Failure visibility is a daily digest to the owner's Telegram DM** (existing Hermes bot, 17:00
    ET): per-channel counts of `failed`, `stale`, `delivery unknown`, plus the first three error
    strings. Zero if clean. A channel that dies for a day is otherwise invisible.

Crash-point accounting, stated honestly:

| crash point | before | now |
|---|---|---|
| before claim | clean | clean |
| after claim, before pacing | clean retry | clean retry (unmarked) |
| after the marker, before connect | clean retry | **loss** (sub-100 ms window) |
| mid-HTTP | duplicate or success | loss or success |
| after provider 200, before `mark_sent` | duplicate | **closed** → `delivery unknown` |
| after `mark_sent` | clean | clean |
| losing sender re-claims a live message | duplicate (measured: 18) | **closed** (mark returns 0) |

The choice is deliberate: a duplicate is unrecoverable and contradicts the ledger in public; a loss
is a visible gap a human can repost. `--dry-run` fails when any row is in `delivery unknown`, so the
gap is not silent.

## What exists

| path | role |
|---|---|
| `supabase/migrations/20261205120000_create_trade_broadcast_outbox.sql` | outbox, pacer, enqueue + cancel triggers, claim, slot reservation, expiry |
| `supabase/migrations/20261205130000_trade_broadcast_delivery_fixes.sql` | cancel-safe marks, 1 ms retry floor, terminal `failed` |
| `supabase/migrations/20261205140000_trade_broadcast_send_intent.sql` | intent marker, all-or-nothing mark, release, marker-aware claim and sweep |
| `supabase/migrations/20261205150000_trade_broadcast_live_window.sql` | two-minute live window anchored to `executed_at`; in-flight-safe deadline arm |
| `apps/engine/notifications/{relay,message,transport}.py` | drain, two renderers, two transports |
| `apps/engine/scripts/check_trade_channels.py` | preflight both endpoints, prints no credential |
| `scripts/set_trade_broadcast_secrets.sh` | `.env` → `gh secret set`, no argv/history exposure |
| `scripts/test_trade_broadcast.sh` + `supabase/tests/trade_broadcast_test.sql` | behaviour suite on a throwaway Postgres 15 |
| `docker/archive/docker-compose.secondary.yml` | `trade-broadcast` service: 256M, proxy routing, PID-1 healthcheck |
| `docker/archive/deploy_secondary.sh` | post-restart probe: healthy + running + functional `--dry-run` |
| `.github/workflows/{sector-trade,daily-predictor,frontier-tech,future-forces,smid-compounder}.yml` | gated `--drain` step |
| `wiki/concepts/trade-broadcast-feed.md` + 8 edited pages | design record |

## Verification actually run

- **Engine tests**: `notifications/` + scope + migration-grants + architecture-fitness +
  secret-scanner — all pass; `ruff check` and `ruff format --check` clean across 708 files.
- **Wiki**: `wiki_lint.py` clean, 319 pages.
- **Behaviour suite** (`scripts/test_trade_broadcast.sh`): boots Postgres 15, applies all three
  migrations, asserts two rows per in-scope trade, NULL PnL on entries, scope exclusions, two-lot
  exits vs a rebuild, claim-once, cancel-on-delete, a 429 not charging an attempt, the attempt cap,
  and the marker (no re-claim, `delivery unknown`, retry clearing it, release not stealing).
- **Live database** (primary, PG 15.4): three migrations applied, each after a rolled-back dry run.
  Probes, inside rolled-back transactions: an in-scope `SELL` queues exactly two rows with PnL and
  `deliver_by - executed_at = 00:02:00`; a five-minute-old `SELL` queues nothing; an
  entry carrying a projected PnL stores NULL; archived / `test_model` queue nothing; a
  forced `23514` inside the trigger still commits the trade; deleting a trade cancels `pending` and
  `sending`; `claimed=1 marked=1 reclaim=0 status=failed error='delivery unknown: not re-sent'`.
  `service_role` is the only grantee on both tables; `anon` gets 401/42501.
- **HTTP contract**: all RPCs return 200 as `service_role`, anon rejected, the MiniPC proxy POSTs to
  the primary and GETs from the replica.
- **End-to-end**: two seeded rows drained to both channels with real provider ids (Telegram 7,
  Discord 1578861394189885490), then removed.

## Residual risks, accepted

1. **Marker → connect loss window (sub-100 ms).** Deliberate; see the table above.
2. **After a 200 with three failed `mark_sent` calls**, the row stays `sending` and becomes
   `delivery unknown` on the next sweep. The post exists; the record does not. Visible, not silent.
3. **A single portfolio needing more than ~30 messages in one claim** would outlive the 90 s lease.
   Largest observed is 40 rows per portfolio (≈1 message), so unreachable today; the cap would be a
   `LIMIT` in the claim's `picked` CTE if it ever becomes reachable.
4. **Ordering is per channel, not global.** Passes are round-robin (one message per channel per round), so
   a Discord post can precede the Telegram post for the same trade. That is the price of keeping both
   channels inside the 60 s budget; per-channel order is preserved because claims are ordered by
   `created_at`.
5. **A burst wider than 20 messages cannot stay inside 60 s** without coalescing, because the
   channel cap is the binding constraint. Observed maximum is 14 (42 s on both channels, since the
   drain is round-robin). If it is ever exceeded the feed will be slow, not wrong; the pacer never
   drops a message to hit the deadline.
6. **The relay is not deployed.** The trigger is live, so rows queue and are failed after six hours
   until `deploy_secondary.sh` runs the service. Ship order: commit → push → PR (`allow-redline-edit`)
   → ff main → apply migrations → deploy → md5 + health + `--dry-run` probe.
7. **No alerting on `failed` / `delivery unknown`** beyond the probe and the daily digest. A channel that silently dies
   for a day is visible only by reading the table.
