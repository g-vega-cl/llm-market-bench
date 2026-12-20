# Repair and extend autoresearch loops

Use after an audit classifies a track as broken, stalled, or uncovered, and the user has approved fixes. Diagnosis lives in `SKILL.md` and `audit-queries.md`; this file is the repair shape.

## Crash-loop repair (portfolio tracks)

1. **Separate dead from flat.** Dead = the track's owner list produced zero validated decisions in the evaluated week, or the analysis stage errored. Flat = N validated decisions, all HOLD, no fills — a legitimate output of a gated prompt. Make the crash input a decision-stream check with a minimum decision count; keep the trade floor only as a secondary signal, or a deliberately-cash agent rewrites its strategy every week and can never be scored.
2. **Persist the score on flat weeks.** `_apply_ratchet_and_resolve_parent` must call `update_variant_metrics` regardless of the crash label. Discarding the score is what makes the loop unteachable: the variant never learns that its HOLD streak lost to the baseline.
3. **Gate cold starts on a scored baseline.** Roll the stochastic reset only when the track already has a `metrics.score`. A track with no scored baseline must mutate incrementally, otherwise every cycle starts from zero and no lineage accumulates.
4. **Revert a bad active prompt before the next cycle** by promoting the last scored baseline variant, not by editing prompt text in place. Historical variants stay immutable.
5. **Tests (failing first):** flat week with validated decisions does not crash and persists metrics; zero decisions still crashes; no cold start without a scored baseline; a flat week that loses to baseline reverts.

## Adding a predictor autoresearch track (bond/TLT shape)

A covered predictor needs five pieces; miss one and the track silently runs the static prompt forever.

1. **Prompt module** in `core/llm/<x>_prompts.py`: `<X>_CONSTRAINTS_HEADER`, `<X>_MUTABLE_STRATEGIES`, `<X>_CONSTRAINTS_FOOTER`, a `<x>_full_prompt()` and a `split_<x>_prompt()` mirroring `daily_predictor_prompts.py`. Store the full prompt in `prompt_experiments`; rebuild header/footer from the constants so a mutated variant can never erase the frozen output contract.
2. **Reader wiring is read-only:** the predictor task loads the active variant per model (`get_active_variant(prompt_name=..., track_id=<model>)`), falls back to the baseline row, then to the constant prompt on read errors. It must never seed or write — baseline seeding belongs to the loop, so a missing row can never break the pre-market predictor. A model with no track keeps the static prompt — that is the uncovered state.
3. **Scoring:** reuse `calculate_daily_ratchet_metrics` from `tasks/daily_autoresearch.py` — it is ticker-agnostic and carries the participation hurdle `min(1, trade_rate / TARGET_MIN_TRADE_RATE)` that drives a never-trading prompt's score toward zero. Do not invent a second formula: the web audit components mirror these numbers, and the scoring symmetry contract breaks.
4. **Ratchet + variant:** score the last evaluated window, compare with `select_baseline_candidate` (defaults: `MIN_BASELINE_SAMPLE` + shrinkage — never pass `min_sample=1` for a predictor loop), demote the previous `active` row to `saved`, insert the new variant as `active` with `metrics`, `research_output.selected_tools`, `is_cold_start`, and one `AUTORESEARCH_INSIGHT` memory scoped to the loop. On a losing week, demote the tag you started from (`previous_tag`), not `decision["parent_tag"]` — after a revert the latter is the baseline you just promoted, and demoting it deletes the only scored prompt in the lineage.
5. **Wiring:** call the new loop at the end of the existing `run_daily_autoresearch` command and piggyback the same workflow step. Do not add a CLI subcommand: `cli/parser.py` sits at its LOC ceiling and `tests/test_workflow_schedule.py` requires each `workflow_dispatch` option to appear as a bare `main.py <action>` in exactly one step.

**Coverage honesty:** a model whose prediction path has no system prompt (a single-turn API with a compiled context bundle) cannot take a prompt track. Report it as uncovered; do not fake a track whose mutations are never read.

## Rules that keep the loop honest

- **Minimal diffs.** Repair the gate, the score plumbing, or the writer — not the whole strategy subsystem. The user's ask is usually "make it trade again", not "redesign the loop"; a new schema or a rewritten scoring formula is a separate, explicitly approved change.
- **No forced-trading incentive on the portfolio ratchet.** The portfolio score stays risk-adjusted-return based. Cash is a legitimate position; adding a participation hurdle to it rewards churn. The predictor loops already carry one, and it only bites where `HOLD` is a permitted output — TLT predictions are always UP/DOWN, so there the hurdle is inherited but inert.
- **`dry_run=True` writes nothing.** Guard the baseline seed too, alongside the demote/insert/memory calls, and assert it in a test (`upsert` and `insert` not called). A dry run that seeds a prompt row is not a dry run.
- **Verify the prompt the agent will actually load.** After activating a variant, resolve it in a fresh process through `resolve_track_id(model)` → `get_active_prompt(track_id=...)` and check that the retired strategy's marker is gone; the 60s per-process cache can serve the old text to a stale process.

## Loud per-track failures

Wrap each per-track call, count failures, log one structured summary line per run, and exit non-zero when every track failed. The default failure mode of these loops is a green job with zero artifacts, because the per-track `except` swallows the traceback and the process returns 0.

## Status hygiene

- Set stale `active` rows whose track no longer has a live model to `saved`. Left active, the experiment matrix claims coverage that does not exist.
- Never rewrite historical execution timestamps to fix a DST bug; fix the writer so new rows are correct and leave the ledger immutable.
- After any prompt or track change, run `wiki_lint.py`, then `qmd update && qmd embed`, and update the loop's wiki page in the same pass.
