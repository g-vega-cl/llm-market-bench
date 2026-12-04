# Prompt Library — AI Traders Section

## Objective
Surface the benchmark's own tuned model-trader prompts on `/prompts`. The page currently leads with user bots and generic system prompts; the live per-track prompts in `prompt_experiments` (GPT Luna, Claude Haiku + DeepSeek, MiniMax + Gemini) are never shown. Add an "AI traders" section (3 track cards) plus a per-track detail route, read-only.

## Acceptance Criteria
- WHEN `/prompts` renders, THE SYSTEM SHALL show an "AI traders" section first, with one card per active track (`track_openai`, `track_claude`, `track_default`), each listing its models (label + 30-day return, `—` when no leaderboard row) and a one-line `change_description`, week range, char count, and a "Read the prompt" link.
- WHEN a track has no active non-backtest `CORE_ANALYSIS_SYSTEM_PROMPT` row, THE SYSTEM SHALL show "no active prompt" on that card (no backtest fallback).
- WHEN the trader-prompt read fails, THE SYSTEM SHALL render the "AI traders" heading with a "could not be read right now" note (section never silently vanishes).
- WHEN `/prompts/trader/$track` is opened with a known track, THE SYSTEM SHALL render the full prompt in one `<pre>` (pre-wrap, break-words) with change note, week, models + returns, and a Copy button; indexable.
- WHEN `$track` is unknown or the read fails, THE SYSTEM SHALL render a 200 "not found"/"could not be read" state with `robots: noindex,follow`.
- THE SYSTEM SHALL NOT render raw model ids; labels come from the registry. No DB writes, no migration.

## Permitted Paths
- `apps/web/src/features/prompts/api.ts`, `apps/web/src/features/prompts/api.test.ts`
- `apps/web/src/features/prompts/types.ts`
- `apps/web/src/features/prompts/traders.ts`, `apps/web/src/features/prompts/traders.test.ts`
- `apps/web/src/features/prompts/pages/PromptsIndexPage.tsx`, `apps/web/src/features/prompts/pages/PromptsIndexPage.test.tsx`
- `apps/web/src/features/prompts/pages/TraderPromptPage.tsx`, `apps/web/src/features/prompts/pages/TraderPromptPage.test.tsx`
- `apps/web/src/routes/prompts/trader/$track.tsx`
- `apps/web/src/features/prompts/catalog.test.ts`
- `wiki/entities/prompt-library.md`

## Forbidden Red-Line Paths
- `supabase/migrations/*`
- `apps/engine/autoresearch/evaluator.py`
- `.github/workflows/*`, new package dependencies

## Verification Commands
- `cd apps/web && pnpm test --maxWorkers=4 --coverage`
- `pnpm biome check && pnpm --filter web typecheck`
- `./.agents/skills/verify/scripts/verify.sh --web`