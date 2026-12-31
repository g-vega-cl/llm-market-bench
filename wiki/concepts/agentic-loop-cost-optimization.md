---
tags: [agents, loops, cost-optimization, caching, context, scheduled-tasks]
category: concept
---

# Agentic Loop Cost Optimization

This page consolidates the operational guidance from Steve Sewell's *"The hidden cost of agentic loops"* plus architectural guardrails for long-running agent workflows. It is written for agents that run on a schedule, not just interactive coding sessions.

## Core Cost Mechanics

1. **Cache writes are the hidden cost driver.** On frontier models, a 1-hour cache write can cost ~40× more per token than a cache read. Repeated large tool outputs or frequent cold-session restarts can make cache writes 40%–90% of total spend.
2. **Stale context compounds every turn.** Keeping old build logs or resolved PRs in a long conversation makes the agent pay for them on every subsequent check. After ~40 reads, a cached block can cost as much as the original 1-hour write.
3. **Cache TTLs create a timing paradox.** Hits reset the TTL clock (1 hour on Claude Code plans; 5 minutes on API keys unless `promptCacheTtl` is set to `1h`; 30 minutes on newer OpenAI API models). Letting a long conversation idle past its TTL forces an expensive full cache rewrite on the next wake-up.

## Choose the Session Shape by Task Lifespan

| Task Type | Recommended Setup | Why |
| :--- | :--- | :--- |
| Everyday interactive coding | Leave defaults alone. | Caching and auto-compaction are tuned for focused, single-job sessions. |
| Short-running loops (e.g., one PR until CI passes) | Keep the same conversation; use `/loop 30m ...` in Claude Code. | A warm session inside the cache window makes repeated reads the cheapest option. |
| Long-running loops / software factories (Sentry monitors, Slack triage, PR charts) | Scheduled task + fresh session every run + short state handoff. | Prevents unbounded context growth and avoids re-reading resolved history. |

## The Two-File State Handoff

Fresh sessions alone can cost more when the agent re-discovers state from scratch. Point every scheduled, fresh-session loop at a folder with two files:

**`thread-instructions.md`** (static, written once) — job, execution rules, explicit stop conditions:

```markdown
Check for new Sentry errors and replies on open bugs.
Reproduce each new bug before opening a PR.
If there's already a PR, update it.
If nothing's changed, stop.
```

**`thread-state.md`** (dynamic, agent-maintained, overwritten each successful run) — compact snapshot:

```markdown
Checked through 9 a.m. Checkout timeout has a fix in PR #42. Waiting for CI.
If it fails again, run the test with two tabs open.
```

Scheduled prompt:

```markdown
Read thread-instructions.md and thread-state.md.
Do the job. After a successful check, replace thread-state.md with the latest checkpoint, open work, and anything the next run needs.
Keep it under 10 lines. Fetch older details only if you need them.
```

Best practices: pass snapshots, not append-only histories; specify exact carry-over fields (root cause, ruled-out fixes, verification test) instead of "give me a short summary."

## Compaction and Cache Timing Rules

- **Do not wake agents just to keep caches warm.** Polling every 30 minutes to preserve a 1-hour cache triggers 48 reads/day, exceeding the cost of the original write while accumulating new logs.
- **Do not set aggressive global auto-compact thresholds.** A very low limit (e.g., 75k tokens) can cause a "compaction loop of death" where the model summarizes without dropping enough context, burning output tokens.
- **Do not rely on plain-English compaction requests.** "Summarize this down to a tiny note" usually appends a note to the existing context. Use explicit commands like `/compact` when you genuinely need room mid-debug.
- **Do not compact every turn.** Replacing conversation history invalidates the prompt cache and forces an expensive rewrite on the next request.

## Platform Notes

Separate where you view run history from what the agent loads into context:

- **Claude Code Desktop:** Code → Scheduled → New task → Local; select the folder with the two handoff files and paste the prompt. Each run starts fresh; use History to inspect past runs. Reserve `/loop` for short-running tasks.
- **OpenAI Codex Desktop:** "Schedule this every 30 minutes in this project. Start a new chat each run," plus the handoff prompt. View past runs under Scheduled. "Come back to this chat" retains history.
- **Antigravity:** In Automations, explicitly select "New conversation each run" (the local GUI default reuses the conversation; `/automation` defaults to fresh conversations).
- **T3 Code:** The `thread-compaction` mod offers Standard, Eager, Stateless (fresh every turn), and Loop (fresh run with an editable state note).

## Supplementary Architectural Rules

1. **Replace LLM polling with deterministic scripts and event triggers.** Disk checks, worktree cleanup, and stuck-process checks belong in cron, webhooks, or streaming monitors (e.g., Claude Code's `Monitor`). Invoke an LLM only when an anomaly is detected.
2. **Route monitoring loops to cheaper models.** Do not run 10-minute status checks on frontier reasoning models. Triage/status loops on Haiku/Flash-class models can cut per-token cost by ~40× before caching.
3. **Account for hidden TTL drops.** Subagents and subscription accounts that spill into usage credits can drop from a 1-hour cache TTL to 5 minutes. Design long automations assuming a 5-minute window if they rely on subagents or API keys.

## Application to Benchify

- **Nightly slow loop** (`scripts/nightly_slow_loop.py`) is already close to the recommended pattern: one candidate per run, a fresh `pi --print --no-session` session, an isolated worktree, a 300-second agent timeout, a ≤2-file/≤+100-LOC budget, and `verify.sh --fast` before any branch is kept. Keep it stateless per candidate; do not add a shared long-lived context. A cheaper model is the main remaining cost lever for the agent step, but it must still be trusted with the Green-lane fix/verify contract.
- **Daily predictor / market loops** are one-shot per scheduled run, not chat loops. Use the existing deterministic prefilters and gates before invoking an LLM; do not poll just to keep a cache warm.
- **Local autoresearch** (`apps/engine/local_autoresearch`) is a batch tournament over local Strata inference, not a long-lived agent conversation. The relevant cost controls are the bounded tournament budget, seed/archetype diversity, and early pruning; the two-file handoff pattern does not apply.
- **Anthropic prompt caching** ([[concepts/anthropic-prompt-caching]]) is wired across tool loops, extraction, discovery, and predictors, with telemetry for reads/creates. Cache writes remain the cost driver; large tool outputs should be truncated or replaced by deterministic lookups before they enter a long context.

## Loop Inventory and First Pilot

| Loop | Shape | Session / context | Cost control | Learning applied |
| :--- | :--- | :--- | :--- | :--- |
| `scripts/nightly_slow_loop.py` | One candidate per night | Fresh `pi --print --no-session`; isolated worktree; no shared context | ≤2 files, ≤+100 net LOC, 300s agent timeout, `verify.sh --fast` | Already the fresh-session pattern; add an explicit cheap model and a JSON token/cost receipt. |
| `scripts/predictor_lane_runner.py` | One scheduled lane at a time | Engine subprocesses; serialised by `predictor_lane.lock` | 1800s step timeout; one lane per lock | One-shot runs do not need a handoff; serialisation prevents concurrent cost spikes. |
| `apps/engine/local_autoresearch` | Batch tournament (100 iterations / 10 archetypes) | Local Strata inference; no chat context | Bounded budget, seed diversity, early pruning | Keep the batch shape; the two-file handoff does not apply. |
| Live trader / BTC agents | Long-running process | State in the database, not the prompt | Capped tool steps; model reserved for trading decisions | Use durable state, not context; do not route trading decisions to a cheap model. |
| GitHub scheduled jobs / cron dispatcher | One-shot or deterministic | No persistent session | Existing prefilters and timeout | Replace any remaining LLM polling with a deterministic check; invoke an LLM only on an anomaly. |

**First pilot:** add a JSON-mode token receipt and optional model override to `nightly_slow_loop.py`, defaulting the agent to `auto`, and log `{candidate, model, input_tokens, output_tokens, duration_s, result, reason}` to `~/.hermes/state/nightly_slow_loop.jsonl`. Keep the worktree/verify gates authoritative; the receipt is for auditing, not a substitute for them. Reuse the same receipt shape in `swarm_workers.py` if you want one cost ledger for all headless pi work.

## Related

- [[concepts/anthropic-prompt-caching]]
- [[entities/local-autoresearch]]
- [[concepts/early-pruning]]
- [[concepts/agents]]
