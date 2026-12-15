# Continuous Version-Free Model Portfolios + Version Stamps

## Objective
Make each model family one continuous portfolio: `portfolios.owner_id` drops the version
(`claude-haiku`, `gpt-luna`, `gemini-flash-lite`, `deepseek-flash`, `minimax-flash`, and the
`sys-*` books built on them), a model-version bump keeps the same portfolio row/UUID/equity and
only changes which version trades it, and every trade / interval records the model version that
produced it (`trades.model_version` + `portfolio_model_epochs`). Lands after Spec 1
(`archived-hidden-from-live-surfaces`).

## Prior Art (QMD)
- `wiki/concepts/model-registry.md` — model slots, legacy labels, "a renamed slot starts a fresh
  $10k portfolio unless owner ids are migrated".
- `wiki/entities/leaderboard.md`, `wiki/concepts/system-portfolios.md`,
  `wiki/entities/strategy-trust.md`, `wiki/entities/database.md`,
  `wiki/concepts/supabase-grant-convention.md`.

## Verified Facts (measured 2026-12-14, live DB + repo)
- Model ids double as portfolio owner ids today: `models.json:1-8` (`OPENAI_MODEL=gpt-6-luna`,
  `ANTHROPIC_MODEL=claude-haiku-5-5`, `GEMINI_MODEL=gemini-3.5-flash-lite`,
  `DEEPSEEK_MODEL=DEEPSEEK_FLASH_MODEL=deepseek-flash`, `MINIMAX_MODEL=MiniMax-M3.1-Flash`).
- Where a model id becomes an owner id: `core/config.py:310-319` `resolve_daily_spy_owners`
  (`sys-daily-spy-{model}`), `:285-297` `is_allowed_daily_spy_owner`; `analysis/analyze.py:18-24`
  → `Portfolio(owner_id=model)` at `:158`; `pipeline/stages.py:84-86`;
  `pipeline/decision_processor.py:551` (`owner_id=d.model_name`);
  `execution/daily_trading.py:180` (`owner_id = f"{owner_prefix}{model_name}"`);
  `execution/picks_legs.py:30-32` `picks_owner_id`; `execution/daily_session_orders.py:95-100`
  `Lane.owners` default `f"{prefix}{model_name}"`.
- 43 portfolios; 9 active owner ids carry a version token and were renamed:
  `claude-haiku-5-5`, `gpt-6-luna`, `gemini-3.5-flash-lite`, `MiniMax-M3.1-Flash`,
  `sys-daily-spy-MiniMax-M3.1-Flash`, `sys-daily-spy-close-MiniMax-M3.1-Flash`,
  `sys-picks-MiniMax-M3.1-Flash`, `sys-picks-gpt-6-luna`, `sys-daily-tlt-close-gpt-6-luna`.
  (`deepseek-flash` and its four `sys-*-deepseek-flash` books are already version-free; Jev books
  use `~typesafe/jev-latest`.)
- SQL: latest `get_llm_leaderboard_metrics` is `db/migrations/20261211224500_...sql:58-141`; its
  single `active_llm_owners` CTE is used both for portfolio owners (`p.owner_id`, `:92`) and for
  model names (`d.model_name` `:110`, `dp.model_name` `:138`), and `portfolio_metrics` joins
  `mdec.m_name = ap.owner_id` (`:306-307`). `get_leaderboard_page` (latest
  `20261212003000_leaderboard_sort_trust.sql`) wraps it and has no model-id comparisons.
  `is_anchored_benchmark_owner` (`20261214000000_onchain_ledger_anchors.sql:230-271`) lists the 5
  model ids as `p_owner`; its parity test `anchoring/test_canonical.py:24-32` reads that exact
  file's `anchor_archived_owner_ids_begin/end`.
- `trades` has no model column: 2,203 rows, 1,590 have no `decision_id` (all `sys-daily-spy-*`
  books: 0 decisions on 122 trades each); `decisions.model_name` holds the model id for all 1,365
  decisions (the 5 live ids + three old ids + one `sys-frontier-tech`).
- Trade writes: 9 direct `.table("trades").insert` sites (`sector_ledger.py:242`,
  `daily_trading.py:309,325`, `system_shorts.py:259,319`, `picks_legs.py:127,179,242`,
  `sector_execution.py:241`) plus the `execute_portfolio_trade` RPC
  (`20261126150000_execute_portfolio_trade_reasoning_trace.sql:174-205`) called by
  `execution/portfolio.py:364-425`.
- Web: `modelDisplayConfig` is keyed by the 5 versioned `MODELS` values
  (`apps/web/src/features/leaderboard/lib/model-helper.ts:15-46`); `getActiveOwnerIds`
  (`apps/web/src/features/portfolios/lib/config.ts:22-38`) collects every string value in
  `models.json`; `tests/test_model_registry_currency.py:123-138` pins the `models.ts` mirror.
- The Nov 17 rename (`e140f26a`) is why the old version books exist: fresh $10k books were created
  and the old ones frozen; S1 hides those archived books from live surfaces and keeps their rows.

## Decisions (grill-me 2026-12-14)
1. **Family-slug ids** for every model portfolio and its `sys-*` books:
   `claude-haiku`, `gpt-luna`, `gemini-flash-lite`, `deepseek-flash`, `minimax-flash`;
   `sys-daily-spy-minimax-flash`, `sys-daily-spy-close-minimax-flash`, `sys-picks-minimax-flash`,
   `sys-picks-gpt-luna`, `sys-daily-tlt-close-gpt-luna` (renamed in place; same portfolio UUID,
   positions, equity, trades, performance, audits). Model ids stay versioned for LLM calls,
   `decisions.model_name`, `daily_predictions.model_name` and prompt-experiment keys
   (`AUTORESEARCH_*` unchanged).
2. **Single mapping** `PORTFOLIO_MODELS` in `packages/config/models.json`
   (`{"claude-haiku": "claude-haiku-5-5", "gpt-luna": "gpt-6-luna",
   "gemini-flash-lite": "gemini-3.5-flash-lite", "deepseek-flash": "deepseek-flash",
   "minimax-flash": "MiniMax-M3.1-Flash"}`); engine helpers `portfolio_owner_for_model(model)`
   and `model_for_portfolio(owner)` (identity fallback for Jev), mirrored in
   `apps/web/src/config/models.ts` and pinned by the currency guard; SQL migrations inline the
   same 5 pairs as `portfolio_models(slot, model_id)`.
3. **A bump is config + epoch only**: edit `*_MODEL` / `PORTFOLIO_MODELS` in `models.json`, run a
   small idempotent epoch command
   (`cd apps/engine && ./.venv/bin/python3 main.py model-epoch --slot <slot>`) that closes the
   open epoch and opens a new one for each portfolio of that slot, add the retired model id to
   `model-aliases.ts`. No new portfolio, no owner_id change, no liquidation, no archive entry.
4. **Stamps:** `trades.model_version TEXT NULL` filled by a BEFORE INSERT trigger —
   `decisions.model_name` when `decision_id` resolves, else the `portfolio_model_epochs` row
   covering `executed_at`; explicit value preserved. `portfolio_model_epochs(id, portfolio_id,
   model_id, started_at, ended_at)` with one open epoch per portfolio (partial unique index);
   model-driven portfolios = the 5 LLM slots + `sys-daily-spy-*` / `sys-daily-spy-close-*` /
   `sys-daily-tlt-close-*` / `sys-picks-*` (not `sys-picks-consensus`) whose suffix is a slot,
   a legacy model id or `JEV_MODEL` + `lin-renko-agent-deepseek-flash`. Backfill seeds one epoch
   per existing model-driven portfolio (active: from the earlier of first performance date and
   first trade to open with its current model id; archived model books: closed at last activity
   + 1s, with the old model id) and fills every existing trade's `model_version` (decisions
   first, then epoch). Version stamp value = exact model id.
5. Existing broken old/new pairs stay archived and untouched (no merge) — the live slots keep the
   history they have today. Archived rows keep their historical owner ids.
6. Web display: `modelDisplayConfig` keyed by slot, names `Claude (haiku)`, `OpenAI (gpt-luna)`,
   `Gemini (flash-lite)`, `DeepSeek (flash)`, `MiniMax (flash)`; `getActiveOwnerIds` includes the
   `PORTFOLIO_MODELS` keys; S1's `isLlmOwnerId` now matches the 5 **slot** ids
   (`Object.keys(PORTFOLIO_MODELS)`) instead of the versioned `MODELS` values (S1's fixture
   `google/gemini-3.5-flash-lite` becomes `google/gemini-flash-lite`). One DeepSeek Flash row (S1).

## Simplest Acceptable Version
1. Migration A `20261215130000_rename_model_portfolios.sql`: update the 9 versioned `portfolios.owner_id`
   rows; `CREATE OR REPLACE` `is_anchored_benchmark_owner` with the 5 slot ids; `NOTIFY pgrst`.
2. Migration B `20261215140000_model_epochs_and_trade_version.sql`: create `portfolio_model_epochs` +
   RLS/grants/policy; `ALTER TABLE public.trades ADD COLUMN IF NOT EXISTS model_version TEXT`;
   `portfolio_model_epochs` backfill + `trades.model_version` backfill; BEFORE INSERT trigger
   `trg_fill_trade_model_version`; `NOTIFY pgrst`.
3. Migration C `20261215150000_leaderboard_metrics_portfolio_slots.sql`: replace `get_llm_leaderboard_metrics`
   with `portfolio_models(slot, model_id)`; slots for `active_llm_owners` (`p.owner_id`), model
   ids for `d.model_name` / `dp.model_name`, joins via `pm.model_id = mdec.m_name` / `mconv.m_name`;
   includes the latest `get_leaderboard_page` body verbatim so the newest metrics definition
   also carries the page RPC.
4. Engine: `PORTFOLIO_MODELS` / helpers in `core/config.py`; swap the owner-id derivation sites
   (Facts list) to the slot; `model-epoch --slot <slot>` CLI command; web display
   config + active-owner list; update fixtures/guard tests.

## Acceptance Criteria
- WHEN migrations apply, THE SYSTEM SHALL leave `portfolios` with the 9 renamed owner ids (same
  UUIDs) plus `deepseek-flash`, 1 `sys-*`/LLM row per slot, zero active rows whose owner id
  contains a version token, and archived rows unchanged.
- WHEN the engine resolves a portfolio for a model version anywhere (LLM analysis/dust/decision
  execution, daily SPY/TLT lanes, picks), THE SYSTEM SHALL look up/create the slot owner id; no
  path SHALL create a portfolio keyed by a versioned model id.
- WHEN `get_llm_leaderboard_metrics` runs, THE SYSTEM SHALL return 5 LLM rows named by slot ids
  with `average_confidence` / `conviction_score` / `activity` joined from decisions and
  `daily_predictions` via the mapped model id; `get_leaderboard_page` SHALL keep its shape and
  counts (5 LLM / 25 System).
- WHEN any trade is inserted (9 insert sites, `execute_portfolio_trade` RPC, repairs), THE SYSTEM
  SHALL store `trades.model_version` = decisions.model_name when a decision resolves, else the
  epoch model id covering `executed_at`; after backfill every trade of a model-driven portfolio
  SHALL have a non-null `model_version` and every non-model book trades SHALL be allowed NULL.
- WHEN `portfolio_model_epochs` is read, THE SYSTEM SHALL show exactly one open epoch per
  model-driven portfolio (unique partial index) and closed epochs for archived books.
- WHEN `cd apps/engine && ./.venv/bin/python3 main.py model-epoch --slot <slot>` runs twice with the
  same `PORTFOLIO_MODELS`, THE SYSTEM SHALL be a no-op the second time and never create/rename/delete
  a portfolio.
- WHEN `apps/engine/tests/test_model_registry_currency.py` runs, THE SYSTEM SHALL pin
  `PORTFOLIO_MODELS` (5 keys = slot ids, values = the `*_MODEL` values) and the `models.ts`
  mirror; retired-id scan still clean.
- WHEN `/` renders after Spec 1 + Spec 2, THE SYSTEM SHALL show the 5 model rows as slots
  (`isLlmOwnerId` matches slot ids; trust table still 32 rows, `LLMs` = 5, `System` = 27);
  `is_anchored_benchmark_owner` SHALL accept slot owner ids.

## Red Tests (fail today)
- `apps/engine/tests/test_model_registry_currency.py::test_portfolio_models_map_matches_the_five_family_slots`,
  `::test_web_models_ts_mirrors_portfolio_models_map`
- `apps/engine/tests/test_model_epochs.py::test_epoch_migration_inlines_portfolio_models_map`,
  `::test_trade_stamp_trigger_prefers_decision_then_epoch`, `::test_bump_command_opens_epoch_for_missing_and_is_idempotent`,
  `::test_bump_command_closes_old_epoch_and_opens_new_without_touching_portfolios`
- `apps/engine/anchoring/test_canonical.py::test_latest_is_anchored_benchmark_owner_accepts_slot_ids`
  (updated to resolve the newest migration that defines the function, not the fixed `20261214000000`
  path); `execution/test_stock_picks_trading.py::test_owner_id_preserves_model_case` updated to slot ids
- `apps/web/src/features/leaderboard/lib/model-helper.test.ts::getModelDisplayInfo LLM family labels`
- `apps/web/src/config/models.test.ts::isLlmOwnerId`, `::PORTFOLIO_MODELS`
- `apps/web/src/features/portfolios/lib/config.test.ts::treats version-free LLM slots as active owners`
- `scripts/test_model_epochs.sh` + `db/tests/013_model_epochs_test.sql` (throwaway PG16: seed two
  model-driven portfolios + one non-model book; insert trades with/without decision; assert
  `model_version` filled from decision then epoch, explicit value preserved, non-model book NULL;
  one-open-epoch index rejects a second open epoch; bump script/SQL no-op on re-run)

## Non-Goals
- No merge of archived old-version books into the slots; no deletion of their rows.
- No prompt-experiment/track key changes (`AUTORESEARCH_EXPERIMENT_OWNER_IDS`, `TRACKS`,
  `TRACK_MODELS` stay model-id keyed); no `decisions.model_name` backfill/rewrite.
- No new UI surface for the version stamp (queryable in DB; badge is a later Open item).
- No Jev slot map entry (`~typesafe/jev-latest` stays an identity mapping for its sys books);
  no change to `live-spy-trader` (model is `auto-go`, no versioned slot — its trades may stay
  NULL).
- No changes to `ARCHIVED_PORTFOLIO_OWNER_IDS` or Spec 1's population/table behaviour.

## Permitted Paths
- `specs/continuous-model-portfolios/{SPEC.md,RESEARCH.md}`
- `packages/config/models.json`
- `db/migrations/20261215130000_rename_model_portfolios.sql`,
  `db/migrations/20261215140000_model_epochs_and_trade_version.sql`,
  `db/migrations/20261215150000_leaderboard_metrics_portfolio_slots.sql`
  (migration A redefines `is_anchored_benchmark_owner` keeping the
  `anchor_archived_owner_ids_begin/end` markers; migration C re-inlines the 11 archived ids and the
  5 model ids, as `test_archived_portfolios.py::test_latest_leaderboard_rpc_sql_*` requires)
- `apps/engine/core/config.py`, `apps/engine/core/llm/**`, `apps/engine/analysis/analyze.py`,
  `apps/engine/analysis/post_analysis.py`, `apps/engine/attribution/service.py`,
  `apps/engine/audit/**`, `apps/engine/autoresearch/**`, `apps/engine/pipeline/**`,
  `apps/engine/execution/**`, `apps/engine/tasks/**`,
  `apps/engine/scripts/{picks_close_check,reset_state,backfill_postmortem_attribution}.py`,
  `apps/engine/cli/{parser,router,audit}.py` + CLI handlers
- `packages/database/database-types.ts` (regenerated via `scripts/check_types_drift.sh --write` for
  the new table/column)
- `apps/engine/tests/test_model_registry_currency.py`, `apps/engine/tests/test_archived_portfolios.py`,
  `apps/engine/tests/test_trade_broadcast_scope.py`, `apps/engine/anchor*/**`, and affected engine
  tests/fixtures
- `db/tests/013_model_epochs_test.sql`, `scripts/test_model_epochs.sh`, `scripts/test_leaderboard_rpc.sh`,
  `db/tests/011_leaderboard_sort_test.sql`
- `apps/web/src/config/models.ts`, `apps/web/src/config/models.test.ts`,
  `apps/web/src/features/leaderboard/**`, `apps/web/src/features/prompts/**`,
  `apps/web/src/features/autoresearch/**`,
  `apps/web/src/features/portfolios/lib/config.ts`, affected web tests/fixtures
- `wiki/concepts/model-registry.md`, `wiki/entities/leaderboard.md`,
  `wiki/concepts/system-portfolios.md`, `wiki/entities/{llm-leaderboard,database,daily-stock-picker,portfolio-auditor,strategy-explainer}.md`,
  `wiki/concepts/daily-spy-owner-allowlist.md`, `docs/benchify-overview.md`

## Forbidden Red-Line Paths
- Every existing migration (`db/migrations/202612*.sql` except the three new files above); the
  new migrations are Red-Line protected (`gate_policies.py:47`) and need sign-off /
  `ALLOW_REDLINE_EDIT=1` under verify.
- `apps/engine/gate_policies.py`, `apps/engine/agent_pre_tool_gate.py`, `.agents/**`, `.husky/**`,
  `.github/workflows/**`
- `apps/engine/execution/portfolio.py` (unchanged — the stamp is a DB trigger; no RPC signature
  change), `apps/engine/trading/**`, `packages/ui-design-system/**`
- Existing `execute_portfolio_trade` migrations/functions (no signature change).

## Verification Commands
- `pnpm biome check && pnpm --filter web typecheck && pnpm build:web`
- `cd apps/web && pnpm test --maxWorkers=4 --coverage`
- `cd apps/engine && ./.venv/bin/python3 -m pytest tests/test_model_registry_currency.py tests/test_archived_portfolios.py tests/test_model_epochs.py anchoring/ core/ execution/ audit/ pipeline/ -q`
- `bash scripts/test_model_epochs.sh`
- `./apps/engine/.venv/bin/ruff check apps/engine/ && ./apps/engine/.venv/bin/ruff format --check apps/engine/`
- `./.agents/skills/verify/scripts/verify.sh` (`ALLOW_REDLINE_EDIT=1` for the migrations)
- `./apps/engine/.venv/bin/python3 apps/engine/wiki_lint.py`
- Post-apply probes: 5 LLM slots + 25 sys with no version-token owner ids; `portfolio_trust_audits`
  RPC returns 5 LLM rows with non-null conviction/confidence; `trades.model_version` non-null on
  all model-driven trades; one open epoch per model-driven portfolio; `/` still 32 rows.

## Rollout & Rollback
- Rollout (the rename and the code that uses slot ids must switch **together** — in either
  direction a stray scheduled run would create a fresh $10k book: old engine + renamed DB makes
  versioned owners, new engine + unrenamed DB makes slot owners):
  1. From the main checkout, run a rolled-back dry run of A→B→C, then in one shell sequence during a
     quiet window (after 16:30 ET, before 09:00 ET, no engine workflow running) apply A→B→C on the
     primary (`docker exec -i market-bench-archive-db psql -U postgres -d market_bench_archive -v ON_ERROR_STOP=1 -f - < file`)
     and push the branch to `main` (engine runs from `origin/main`; web redeploys via timer,
     `~/.config/benchify/last-web-deploy` `ok` + `APP_COMMIT` = origin/main).
  2. Immediately check for strays: `select id, owner_id, created_at from portfolios where created_at > <window start>`
     → 0 rows; 43 portfolios total, the 9 renamed ids with the same UUIDs.
  3. Post-apply probes (SQL): `trades.model_version` null count for model-driven portfolios = 0;
     `portfolio_model_epochs` has one open epoch per model-driven portfolio; `get_llm_leaderboard_metrics(null)`
     returns 5 LLM rows named by slot ids; `/` shows 32 rows and the 5 slot labels.
- Rollback (one operation, same quiet-window rule): revert engine + web deploy **first** (so no
  run creates slot books), then in a new migration drop the trigger/column/`portfolio_model_epochs`,
  restore the 10 owner ids (`UPDATE ... SET owner_id = <old id>`), `NOTIFY pgrst`, and verify the
  43 portfolios / 10 old ids; no data is lost because the rename is an in-place UPDATE.

## Open
- Show the version stamp in the UI (portfolio detail trades table / "since" label) — deferred.
- Jev books and `lin-renko-agent-deepseek-flash` epoch naming (include plan above) to confirm
  during implementation if a pre-existing owner-id mismatch surfaces.
