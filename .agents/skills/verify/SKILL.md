---
name: verify
description: Run an exhaustive verification protocol after coding to guarantee zero regressions, passing builds, hermetic test isolation, domain financial sanity, and strict architectural compliance.
---

# Code Verification Protocol

Run deterministic gates by blast radius, then finish with Tier 7 (Red-lane diffs) and `wiki_lint.py`. Full tier checklists live in `references/tiers-checklist.md` and `references/run-environment.md`.

## 1. Scope & commands

Run `./apps/engine/.venv/bin/python3 scripts/ship_preflight.py` or match your diff below. Small non-risky edits (`<= 2` prod files/docs) run targeted tests + scoped `verify.sh` (skip swarm unless asked).

| Scope | Required commands |
| :--- | :--- |
| Docs, skills, hooks, config | `./.agents/skills/verify/scripts/verify.sh --fast` (+ reviewer if Red-Line) |
| `apps/engine/**` (`<= 2` non-risky prod) | Targeted pytest + `./.agents/skills/verify/scripts/verify.sh --engine` |
| `apps/engine/**` (Red-lane / `> 2` prod / Red-Line) | `./.agents/skills/verify/scripts/verify.sh --engine` + cold reviewer |
| `apps/web/**` or `packages/ui-design-system/**` | `./.agents/skills/verify/scripts/verify.sh --web` + `/qa` (`.scratch/qa/` at `360x800`, `1280x900`) |
| Full-stack or `db/migrations/**` | `./.agents/skills/verify/scripts/verify.sh` + cold reviewer + MiniPC parity on `/ship` |

```bash
./.agents/skills/verify/scripts/verify.sh              # Full suite (-n 4 / --maxWorkers=4)
./.agents/skills/verify/scripts/verify.sh --sequential # Strictly 1 worker (low RAM)
./.agents/skills/verify/scripts/verify.sh --fast       # Lint, format, types, wiki_lint
./.agents/skills/verify/scripts/verify.sh --engine     # Engine lint, tests, coverage
./.agents/skills/verify/scripts/verify.sh --web        # Web lint, typecheck, build, tests
./apps/engine/.venv/bin/python3 apps/engine/wiki_lint.py
./apps/engine/.venv/bin/python3 apps/engine/agent_trace_eval.py --latest 5
```

Stage task files (including new files) before running `verify.sh` so red-line scan and diff footprint see them. Only prefix `ALLOW_REDLINE_EDIT=1` after explicit user sign-off on a Red-Line path.

## 2. Cold review & adversarial probe (Red-lane diffs)

1. Run `./apps/engine/.venv/bin/python3 scripts/swarm_orchestrator.py review --goal "<goal>" --workers 3` (or native cold subagent via `.agents/reviewer-profiles.json` and `.pi/agents/reviewer.md`) on risky diffs (`> 2` prod files, `execution/`, `trading/`, `autoresearch/`, `db/migrations/`, `apps/web/src/routes/`, Red-Line).
2. Verify every `BLOCKING` item at `file:line` or repro before fixing; cap at 2 rounds (Round 1 fixes `BLOCKING` only; escalate if Round 2 fails).
3. On trading, risk, API, migration, or safety-gate diffs, run a throwaway adversarial probe in `.scratch/` and delete it before commit.
4. Update affected `wiki/` pages when schemas, tools, models, or state enums change, then run `apps/engine/wiki_lint.py` (PostgREST schema parity and eight-tier details in `references/tiers-checklist.md`).

## 3. Finish Gate

Verify real git status (`python3 apps/engine/agent_finish_status.py --status`) and end with:

```text
Changed:        <short file/scope summary> (prod +X/-Y | tests +T/-U)
Checks:         <verify.sh target> PASS | Acceptance: <N/N> PASS | Tier 7: <PASS|WARN|FAIL|N/A>
BLOCKING:       0 (or numbered list)
NON-BLOCKING:   <count; max 5, or None>
OUT-OF-SCOPE:   <count; max 3 for wiki/entities/triage-inbox.md, or None>
Ready to /ship: YES | NO (<blocker>)
State: READY_TO_SHIP | BLOCKED | CODING
Next:  <Reply /ship to land, or the single next action>
```

Include an advisory `SIMPLER DESIGN:` line below only when returned by the reviewer.
