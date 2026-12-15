---
tags: [models, providers, registry, cost, audit]
category: concept
---

# Model Registry & Currency

`packages/config/models.json` is the single source of truth for which LLM the platform runs in each pipeline slot. It is read by the Python engine (`apps/engine/core/config.py`) and mirrored by hand into the web layer (`apps/web/src/config/models.ts`), so the registry, the gateway routing table, and the UI labels must be kept in step.

## Current Lineup (verified 2026-11-17 against live provider catalogs)

| Slot | Model id | Provider / endpoint | List price (in / out per 1M) |
| :--- | :--- | :--- | :--- |
| `OPENAI_MODEL` | `gpt-6-luna` | OpenAI `chat/completions` | $0.20 / $1.20 |
| `ANTHROPIC_MODEL` | `claude-haiku-5-5` | Anthropic `messages` | newest Haiku tier |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Gemini `generateContent` (direct key) | $0.30 / $2.50 |
| `GEMINI_EMBEDDING_MODEL` | `gemini-embedding-001` | Gemini embeddings, 768 dims | — |
| `DEEPSEEK_MODEL` / `DEEPSEEK_FLASH_MODEL` | `deepseek-flash` | DeepSeek OpenAI-compatible | flash tier (served by V4.1-Flash-1017) |
| `MINIMAX_MODEL` | `MiniMax-M3.1-Flash` | `api.minimax.io/anthropic` | $0.15 / $0.60 |
| `JEV_MODEL` | `~typesafe/jev-latest` | free-llm-proxy → OpenRouter Decisions | — |

Utility flows route through the free-llm-proxy `auto-go` alias instead of a paid slot; see [[concepts/auto-go-utility-llm]] and [[entities/free-llm-proxy]].

## Continuous Model Portfolios (version-free slots)

`PORTFOLIO_MODELS` in this JSON maps each family slot to its current model id (`claude-haiku` → `claude-haiku-5-5`, `gpt-luna` → `gpt-6-luna`, `gemini-flash-lite` → `gemini-3.5-flash-lite`, `deepseek-flash` → `deepseek-flash`, `minimax-flash` → `MiniMax-M3.1-Flash`). A portfolio's `owner_id` is the **slot**, so the book (UUID, equity, positions, trades, performance, trust history) runs continuously across model bumps. Model version ids still key `decisions.model_name`, `daily_predictions.model_name` and the `AUTORESEARCH_*` prompt tracks; every trade records the version that took it in `trades.model_version` (trigger `trg_fill_trade_model_version` stamps the decision's model first, else the covering epoch). `portfolio_model_epochs` stores the model version each portfolio ran under, at most one open epoch per portfolio (partial unique index).

Engine helpers `portfolio_owner_for_model(model)` and `model_for_portfolio(owner)` live in `apps/engine/core/config.py` (identity fallback for Jev); `apps/web/src/config/models.ts` mirrors `PORTFOLIO_MODELS`. The leaderboard RPC and `is_anchored_benchmark_owner` inline the same five pairs (migrations `20261215130000_rename_model_portfolios.sql`, `20261215140000_model_epochs_and_trade_version.sql`, `20261215150000_leaderboard_metrics_portfolio_slots.sql`).

**Bumping a model version** is a config edit plus an idempotent epoch run: update `*_MODEL` and `PORTFOLIO_MODELS` in `packages/config/models.json`, add the retired id to `model-aliases.ts`, then run `cd apps/engine && ./.venv/bin/python3 main.py model-epoch --slot <slot>`. It closes the slot's open epoch and opens one for every portfolio of that family (the LLM book plus its `sys-daily-spy*`, `sys-daily-tlt-close*`, `sys-picks*` books); it never creates, renames or deletes a portfolio and is a no-op on a second run with the same mapping. The run also resolves the provider catalog's minor/snapshot revision (`core/llm/model_catalog.py`: Gemini `version`, DeepSeek `name`; nullable `provider_revision` on the epoch); a changed revision for the same model id closes the old epoch and starts a new one. The portfolio detail subtitle shows the latest epoch's raw `model_id`, optional `provider_revision`, and start date.

**Slot/model boundary for consumers:** anything querying `portfolios.owner_id` needs the slot (`portfolio_slot_filter` in `apps/engine/autoresearch/metrics.py`, `portfolio_owner_for_model` elsewhere), while `decisions.model_name`, `daily_predictions.model_name` and the `AUTORESEARCH_*` lists stay on model ids and need `model_for_portfolio` / `portfolioSlotForModel` / `modelForPortfolioSlot` when the key originates from a portfolio (e.g. `picks_model_tracks()`, `/prompts` returns join, `/autoresearch` daily-score labels, arena reasoning fallback).

## Renames Are Identity Changes

A model string is not only a routing key. It is also an identity key:

- System portfolio owner ids are derived from the version-free slot (`portfolio_owner_for_model` then `sys-daily-spy-{slot}`, `sys-daily-tlt-close-{slot}`, `sys-picks-{slot}` in `apps/engine/core/config.py` / `apps/engine/execution/daily_session_orders.py` / `apps/engine/execution/picks_legs.py`). A **model version bump** keeps the slot owner id, so the same book continues and the version is recorded in `trades.model_version` + `portfolio_model_epochs`. Changing a **slot key** in `PORTFOLIO_MODELS` still creates a new portfolio: the old book stops trading and its track record stays frozen under the previous id.
- `AUTORESEARCH_EXPERIMENT_OWNER_IDS`, `AUTORESEARCH_TRACKS`, and `AUTORESEARCH_TRACK_MODELS` are keyed by the same strings, so a rename forks the prompt-evolution lineage unless those lists are updated in the same commit. See [[concepts/multi-track-autoresearch]].
- Historical rows (`daily_predictions.model_name`, `decisions.model_name`, `sector_predictions.model_name`, `earnings_predictions.model_name`, `memories.metadata.track_id`) keep the old id forever; anything that joins on model name across the rename boundary must accept both values. Two live examples: `db/migrations/20261117120000_leaderboard_accept_minimax_m31_owner_id.sql` widens the leaderboard verifier exemption to `IN ('MiniMax-M3', 'MiniMax-M3.1-Flash')`, and `db/migrations/20261117130000_market_feeling_default_minimax_m31.sql` moves the `market_feeling.model_used` column default forward without rewriting history.

### Read-Side Rules After a Rename

- **Display helpers must not relabel history.** `apps/web/src/config/model-aliases.ts` is the single place allowed to name a retired id: it maps `gpt-5.6-luna` → `GPT-5.6 Luna`, `MiniMax-M3` → `MiniMax M3`, `deepseek-v4-flash` → `DeepSeek Flash` (same backend, renamed), and `claude-haiku-4-5` → `Claude Haiku 4.5` (retired by the 5.5 swap; `claude-haiku-5-5` is the live `MODELS.ANTHROPIC` slot and is deliberately absent from the map). It exports `legacyModelLabel(modelName)` (case- and whitespace-tolerant lookup returning `undefined` for live ids) and `isLegacyModelId(modelName)`. The module is presentation-only — it performs no I/O and never imports the live registry, so it can never be consulted when calling a provider. `getAgentDisplayName` (daily score), `getModelDisplayName` (sector predictions) and `getModelDisplayInfo` (leaderboard) consult it before their family-substring fallbacks, so an old row renders as the model that actually ran instead of being silently relabelled as its successor.
- **The leaderboard ranks the five version-free LLM slots.** `get_llm_leaderboard_metrics` (migration `20261215150000_leaderboard_metrics_portfolio_slots.sql`) restricts `portfolios.owner_id` to `PORTFOLIO_MODELS` keys (`claude-haiku`, `gpt-luna`, `gemini-flash-lite`, `deepseek-flash`, `minimax-flash`) and maps each slot to its current model id when joining `decisions.model_name` / `daily_predictions.model_name`, so the family book carries its history across model versions. Retired model books keep their rows and equity in `portfolios` but drop off the leaderboard (archived ids are excluded, and their historical owner ids are not active slots).
- **Mechanical `sys-*` portfolios need an explicit archive list.** They are not in the model slots, so a retired `sys-daily-tlt-close-gpt-5.6-luna` would otherwise stay "active" forever. `ARCHIVED_PORTFOLIO_OWNER_IDS` in this same JSON file is the declaration, read by `isActiveOwnerId()` (web) and `is_archived_portfolio()` (engine). Archived owners drop off every active surface, appear on `/retired-agents`, and stop receiving `portfolio_performance` writes; nothing is deleted. A superseded **agent** book is retired the same way, but only after it is flat — archiving a book that still holds positions freezes its mark mid-trade while the equity keeps drifting, and a lane that comes back into service under an archived id would trade without being marked.
- **A changed slot key starts a fresh $10k portfolio** unless owner ids are migrated: `Portfolio.load()` creates the missing row with initial cash and Reg T metrics, so the new id trades immediately while the old id freezes. Model-version bumps no longer do this — the owner id is the family slot and the version is stamped per trade. Provision only the mechanical `sys-*` rows that match the arenas each model actually runs in (for SPY: `deepseek-flash`, `minimax-flash`, and `~typesafe/jev-latest` close-only, enforced by `ALLOWED_DAILY_SPY_MODELS` / `is_allowed_daily_spy_owner` in `apps/engine/execution/daily_trading.py`; for TLT: `gpt-luna`, `deepseek-flash`, and `~typesafe/jev-latest`; for Picks: `deepseek-flash`, `minimax-flash`, `gpt-luna`), because close-phase liquidation iterates *existing* portfolios rather than creating them.

## API-Surface Gates That Turn a Rename Into a Code Change

A model can be listed in a provider catalog and still be unusable with the payload this app sends. Before swapping an id, probe with the production payload shape:

- **OpenAI Chat Completions + function tools** require `reasoning_effort="none"`. Passing any other effort (or omitting it) returns 400 "Function tools with reasoning_effort are not supported ... use /v1/responses". `gpt-6-luna` and `gpt-5.6-luna` both honour `"none"`; the `gpt-6.2` family does not — it rejects `none` outright *and* rejects tools with any accepted effort, so it only works through the Responses API. Adopting `gpt-6.2` is a handler project, not a config edit. See [[concepts/thinking-agents]].
- **Anthropic 5.5-generation models** reject `{"thinking": {"type": "enabled", "budget_tokens": N}}` and require adaptive thinking plus `output_config.effort`. `get_anthropic_thinking_kwargs` in `apps/engine/core/llm/handlers/anthropic.py` special-cases the literal string `haiku-5-5`; moving to Sonnet/Opus 5.5 means generalising that check first.
- **Gemini 4 Hydrogen** accepts `thinking_level` of `LOW`/`MEDIUM`/`HIGH`/`XHIGH` only (`MINIMAL` and `thinking_budget` are 400s) and silently ignores temperature/top_p/top_k.
- **MiniMax-M3.1-Flash** is a verified drop-in on the Anthropic-compatible endpoint, with and without a thinking budget, at half the M3 price.

## Currency Audit Procedure

1. Read `packages/config/models.json` whole, then grep for hand-maintained copies (`apps/web/src/config/models.ts`, workflow `env:` blocks, CLI defaults, prompt text, gateway `preferred_patterns`).
2. Hit every provider's model-listing endpoint from a scratch script (never commit keys) and diff the configured ids against the live catalog.
3. Probe each configured and candidate model with the production payload shape, tiny output. Distinguish "unknown parameter" (model exists, payload wrong) from "model not found" and from 401/402/403 (credential/billing, which outranks any version gap).
4. Check real usage, not just config: free-llm-proxy `call_logs` for routed provider/model, and per-table `model_name` + `created_at` freshness in the archive DB.
5. Price the delta before recommending; state the multiplier.

`apps/engine/tests/test_model_registry_currency.py` pins the outcome of that procedure: canonical ids per slot, `core.config` re-export parity, `PORTFOLIO_MODELS` parity with the `*_MODEL` values, owner-id list coherence (`AUTORESEARCH_EXPERIMENT_OWNER_IDS`, `AUTORESEARCH_TRACKS`, `AUTORESEARCH_TRACK_MODELS` must all reference configured models), the `models.ts` mirror, and a repo-wide scan proving no retired id survives in production code outside the display-alias map. The scan walks `apps/engine`, `apps/web/src`, `packages/config`, and `.github/workflows`, skipping test directories and `test_*`/`*.test.*`/`*.spec.*` files, and matches `MiniMax-M3` only as an exact id (`MiniMax-M3(?![\w.-])`) so the live `MiniMax-M3.1-Flash` successor is never flagged. A companion assertion keeps `model-aliases.ts` a pure static map — it must still name every retired id (or historical rows would render raw) and must contain no `fetch(`, no `supabase`, and no import of `~/config/models`. `apps/web/src/config/model-aliases.test.ts` covers the label lookups, case/whitespace tolerance, the live-id negative cases (including `claude-haiku-5-5` resolving to `undefined`), and the retired `claude-haiku-4-5` label.

## Deferred Upgrades (assessed 2026-11-17, not adopted)

- **`gpt-6.2-sol` / `gpt-6.2-astra`** — requires a Responses API tool loop; 10x/8x the `gpt-6-luna` price. Deferred as a handler project.
- **`gemini-4-hydrogen`** (GA 2026-11-12) and **`gemini-3.8-flash`** — available, but 5x/2.5x the flash-lite input price and Hydrogen changes thinking/sampling semantics. The Gemini slot stays on the cost-efficient tier by choice.
- **`gemini-embedding-2`** — a swap requires re-embedding every stored vector and may change dimensionality; a migration, never a string edit.
- **Claude Sonnet/Opus 5.5** — needs the adaptive-thinking generalisation above plus a tier price jump.

## Related

- [[concepts/thinking-agents]] — per-provider thinking/tooling contracts
- [[concepts/model-anomalies]] — failure modes per model family
- [[concepts/multi-track-autoresearch]] — per-model prompt lineages keyed by these strings
- [[entities/free-llm-proxy]] — provider routing table and zero-cost alias behaviour
- [[concepts/system-portfolios]] — owner-id derivation for systematic portfolios
- [[entities/gemini-api-dev]] — Gemini model catalog, pricing, and thinking-level constraints
