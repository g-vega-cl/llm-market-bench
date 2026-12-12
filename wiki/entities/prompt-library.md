---
tags: [prompts, web, transparency, leaderboard]
category: entity
---

# Prompt Library

The public prompt library answers "can I see your prompts?" in one place, publishing every active trading and prediction prompt the benchmark runs. Since December 2026 (`specs/strip-bot-builder/SPEC.md`), the user-bot prompt sections, `/prompts/$recipeId`, starter templates, and `forkRecipeFn` were removed; the library now serves the benchmark's live AI trader tracks and frozen system prompts only.

## Routes

- `/prompts` (`apps/web/src/routes/prompts/index.tsx`, loader `fetchPromptIndexFn`): Public index rendering two sections: active AI trader tracks (`traders`) and system prompts from `packages/config/prompt-catalog.json` (`system`).
- `/prompts/trader/$track` (`apps/web/src/routes/prompts/trader/$track.tsx`, loader `fetchTraderPromptFn`): Live `CORE_ANALYSIS_SYSTEM_PROMPT` (`status = active`, `is_backtest = false`) from `prompt_experiments` for an autoresearch track (`track_openai`, `track_claude`, `track_default`), paired with 30-day returns from `get_llm_leaderboard_metrics` and a copy button.
- `/prompts/system/$slug` (`apps/web/src/routes/prompts/system/$slug.tsx`): Benchmark system prompts with frozen/mutable boundaries visible.

The footer (`apps/web/src/features/legal/SiteFooter.tsx`) links to `/prompts` from Learn. All prompt routes are public with no sign-in guard.

## Active AI Trader Tracks

`readTraderPrompts` in `apps/web/src/features/prompts/api.ts` reads live active variants per track from `prompt_experiments` (`track_id`, `variant_tag`, `week_start`, `week_end`, `change_description`, `prompt_content`) and maps model memberships from `packages/config/models.json` `AUTORESEARCH_TRACKS` (`track_openai` for `gpt-6-luna`, `track_claude` for `claude-haiku-5-5` + `deepseek-flash`, and `track_default` for `gemini-3.5-flash-lite` + `MiniMax-M3.1-Flash`).

## Related

- [[entities/web-app]]
- [[entities/autoresearch]]
- [[entities/leaderboard]]
- [[concepts/prompt-section-splitting]]
