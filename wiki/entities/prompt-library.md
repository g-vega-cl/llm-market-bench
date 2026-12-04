---
tags: [prompts, web, transparency, recipes, leaderboard]
category: entity
---

# Prompt Library

The public prompt library answers one question a visitor kept asking in the form "can I see your prompts?" — every trading prompt the benchmark runs, in one place. It is a read-only projection: bot prompts come from `strategy_recipes.graph_json`, the benchmark's own system prompts come from a generated catalogue, and the only write it offers is a fork into the visitor's own bot.

**The page publishes a template, not a live call.** `buildStagePromptPreview` is the web's rendering of the block graph; the runner (`apps/engine/recipes/push_hydrator.py`) emits its own output-format text, injects the portfolio ledger and any previous-stage output, and reads a strategy block longer than 4,000 characters in full where the preview keeps 4,000 (`utils/stage-blocks.ts`). The page therefore says "assembled prompt (template)" and names what a live run adds; it never claims byte equality with a run trace on `/recipes/live/$recipeId/runs`.

## Routes

- `/prompts` — index (`apps/web/src/routes/prompts/index.tsx`, loader `fetchPromptIndexFn`). Four blocks, in the order the question is asked: the benchmark's own AI traders, the most profitable published bot prompts, the benchmark's system prompts, then every starter and published bot prompt.
- `/prompts/$recipeId` — one bot prompt (`apps/web/src/routes/prompts/$recipeId.tsx`, loader `fetchPromptDetailFn`). Full assembled prompt, block list, cadence, copy and fork.
- `/prompts/system/$slug` — one of the benchmark's own prompts (`apps/web/src/routes/prompts/system/$slug.tsx`). Sections render with the frozen/mutable boundary visible.
- `/prompts/trader/$track` — one autoresearch track's tuned prompt (`apps/web/src/routes/prompts/trader/$track.tsx`, loader `fetchTraderPromptFn`). The full live `prompt_content`, the models that run it with their 30-day return, the week, and a copy button.

The footer (`apps/web/src/features/legal/SiteFooter.tsx`) links the library from Learn, and the `/recipes` gallery links it beside the sample backtest. `/prompts` is public: no `beforeLoad` guard, no sign-in needed to read.

## What a prompt actually is here

A listed prompt is rendered by `buildStagePromptPreview` (`apps/web/src/features/prompts/prompt-view.ts`) from the same `graph_json` the engine runs: strategy text, news and memories placeholders with their filters, technicals rules, and the immutable output-format block. Placeholders are marked as such on the page; the engine fills them with point-in-time data at run time.

A row is listed only when it is a starter template or public, is not archived, and contains a non-empty strategy block. The index read ships an 180-character `excerpt` per prompt rather than the full text, so one unauthenticated page does not carry every prompt's bytes into the hydration payload; only `/prompts/$recipeId` sends `promptText`. The last rule matters: `pinStageBlocks` injects the immutable output-format footer even into an empty graph, so without it a recipe with no strategy would be published as "a prompt" whose only text is the output schema.

## Ranking rule

The strip is headed "Most profitable · 30-day return" and reads `public.user_bot_leaderboard_stats` directly: `time_window_days = 30`, `has_activity = true`, joined to `strategy_recipes` with `!inner` on `is_public = true`, `is_template = false`, `archived_at is null`, ordered by `return_pct desc`, `limit 3`, with `count: 'exact'` on the same filter.

- **`has_activity` is the eligibility predicate, not `total_trades`.** The stats table defines `total_trades` as *closed exits* only, so a bot that bought and still holds has a real return but zero trades; `has_activity` is true for closed fills, open positions, active return days or a moved equity curve.
- **The filter and the count live in SQL.** Fetching a page of leaderboard rows and filtering in JS makes the "of M" a page size, and once M zero-return bots fill that page every losing-but-active bot disappears and the strip falsely reports no trading.
- **`get_leaderboard_page` is the wrong primitive here, twice over**: its `podium` is pinned to the composite-score top three regardless of sort (`supabase/migrations/20261201130000_leaderboard_sort_rank.sql`), and it has no activity predicate. Its composite score is therefore not shown on the strip; each card carries return, consistency, trades and win rate, and `Full leaderboard` links to the composite ranking.
- `eligibleCount` comes from the count query and `eligibleKnown` is false when that count failed, so the page withholds "of M" instead of printing a page size as a population.
- Ties break on `recipe_id`, so "Place #1" cannot swap between server renders, and the copy says a bot younger than 30 days is measured since inception (the stats fallback anchors at 10,000 when the window predates the bot).
- Templates never appear in the ranking because the leaderboard excludes them (`sr.is_template = FALSE` in the RPC and in the stats materialisation) and they are seeded `is_live = false`; they can still be backtested from `/recipes`.

## The benchmark's own AI traders

The first block answers "what do your own traders run?" — the tuned prompt each model portfolio actually trades on. It reads the live (`status = active`, `is_backtest = false`) `CORE_ANALYSIS_SYSTEM_PROMPT` row per autoresearch track from `prompt_experiments` (`readTraderPrompts`), and the 30-day return per model from the same `get_llm_leaderboard_metrics` RPC the leaderboard uses. `packages/config/models.json`'s `AUTORESEARCH_TRACKS` is the single source of truth for which models share a track, so the three tracks render as `track_openai` (GPT Luna), `track_claude` (Claude Haiku + DeepSeek) and `track_default` (MiniMax + Gemini); the page adds only display order and vendor labels (`features/prompts/traders.ts`), never raw ids.

A track with no active row is still listed, flagged `hasActivePrompt: false` and reading "no active prompt", so a quiet track reads as quiet rather than missing; there is no backtest fallback. A model with no leaderboard row shows `—`, not `0.00%`. The index ships a 180-character `excerpt` per track; only `/prompts/trader/$track` sends the full `prompt_content`, rendered as one `<pre>` block because the tuned prompt is a single assembled blob rather than the frozen/mutable/output split the static catalogue has. A failed trader read shows the heading plus a "could not be read right now" note (the section never silently vanishes); an unknown track or a failed detail read renders a 200 state with `robots: noindex,follow`, matching `/prompts/$recipeId`.

## The benchmark's system prompts

`packages/config/prompt-catalog.json` is generated by `apps/engine/scripts/export_prompt_catalog.py` from the engine constants — portfolio core analysis, daily S&P open-to-close, weekly sector, daily stock picker, bond yield, day-one earnings, post-earnings drift and options max-pain. Each tri-part prompt exports as three sections (`Constraints (frozen)`, `Strategy (mutable)`, `Output format (frozen)`) mirroring the split the autoresearcher depends on; the instructor-style prompts export instructions plus default criteria.

**Models are per prompt, not a house roster.** Each entry carries `models` as `core.config` slot names, and the web resolves them through `packages/config/models.json` to vendor labels: portfolio runs on all five tracks, sector on DeepSeek/MiniMax/Gemini/GPT, the stock picker and bond predictor on three, and the daily predictor, earnings, PEAD and max-pain prompts run on Jev (daily widened to DeepSeek/MiniMax/Jev by `ALLOWED_DAILY_SPY_MODELS`). A slot missing from the registry or the label map renders nothing and fails `apps/engine/tests/test_prompt_catalog.py`, which also pins the committed JSON against the constants.

The portfolio entry is titled **baseline prompt constants** and says so on the page: at run time `prompt_factory.py` swaps the strategy block for the track's active DB prompt, injects `render_prompt_blocks(...)` output, and prepends a MiniMax-only tool-use preamble. The catalogue cannot export another track's stored prompt, so it does not pretend to.

## Starter template provenance

The seeder (`apps/engine/recipes/starter_templates.py`) used to be insert-only: a template row kept whatever `graph_json` it had at first seed while `packages/config/starter-recipes.json` moved on, so the `/recipes` gallery (which reads the JSON) and every fork or backtest (which read the row) could disagree about the same template. `seed_starter_recipes` now updates `graph_json`, `description` and `cadence` when they differ, skips unchanged rows so a steady-state boot writes nothing, and never touches `updated_at`. `apps/engine/recipes/test_starter_templates.py` pins the insert, no-op and repair paths.

## Actions and non-goals

Reading is free. `CopyPromptButton` copies the assembled text with a clipboard fallback that reports success or failure both on the label and through a `role="status"` live region, because the button's accessible name stays the static action. `ForkPromptButton` calls the existing `forkRecipeFn` and lands the visitor in the Studio (`/recipes/$recipeId/edit`); a signed-out visitor is sent to the auth card with a return path.

Both dynamic routes validate what they can and refuse to be indexed when they render nothing: `/prompts/$recipeId` checks the segment is a UUID before it reaches the `uuid` column (a retired slug or `/prompts/system` would otherwise be a PostgREST `22P02` and a 500), and both it and `/prompts/system/$slug` emit `robots: noindex,follow` whenever their loader finds nothing, because an unknown id still renders a 200 state. The detail read returns three outcomes — `ok`, `missing`, `unavailable` — so a database failure says "could not be read" instead of blaming the bot's visibility. The library query carries an explicit 200-row ceiling and reports `libraryTruncated` with the database total rather than claiming to list everything.

Deliberately not built, so the next session does not re-propose them: a customization chat or any other LLM rewrite path (the only chat endpoint, `/chat`, is behind an email allowlist and any public one would be a new paid surface), transcripts or saved insights (no table), a composite score on the strip (it is not materialised where the activity predicate lives, so the strip states return against the leaderboard link instead), and a separate prompt-publication flag — publishing a bot still publishes its prompt text, which is the same `is_public` flag that admits it to the leaderboard. That last one is an accepted product tradeoff, not an oversight: forking a public bot has always handed a stranger the whole graph.

## Related

- [[entities/recipe-studio]]
- [[entities/web-app]]
- [[concepts/transparency-standard]]
- [[entities/design-system]]
