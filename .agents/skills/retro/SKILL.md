---
name: retro
description: Run weekly git-churn, harness-friction, and skill-pruning retrospective. Invoke with /retro.
disable-model-invocation: true
---

# Weekly Retro & Skill Pruning

Manual-only (`disable-model-invocation: true`). Aggregates the last week's git churn/fix density (`apps/engine/hotspots.py`), agent trace friction and unused-skill startup tax (`apps/engine/harness_audit.py`), and open debt in `wiki/entities/triage-inbox.md`.

## Run

```bash
./apps/engine/.venv/bin/python3 apps/engine/hotspots.py --retro --since "7 days ago" --latest 20
# Structured outputs:
./apps/engine/.venv/bin/python3 apps/engine/hotspots.py --retro --since "14 days ago" --markdown
./apps/engine/.venv/bin/python3 apps/engine/hotspots.py --retro --since "7 days ago" --json
```

## Review Loop

1. **Hotspots**: For any production file with fix ratio `>= 35%`, schedule a focused refactor or regression test before adding features there.
2. **Skill Pruning (eval-backed)**: For model-invocable skills listed under `Pruning Candidates` across `>= 10` traces, either mark them `disable-model-invocation: true` (0B startup tax) or delete them if plain prompts match their quality.
3. **Gate & Stop-Hook Friction**: If `gate_blocks` or `stop_hook_continuations` spiked, inspect the offending traces with `apps/engine/agent_trace_eval.py --latest 5` and fix the root workflow gap.
4. **Triage Debt**: Clear stale `[UNVERIFIED]` items from `wiki/entities/triage-inbox.md` (verify, fix, or delete false alarms).
