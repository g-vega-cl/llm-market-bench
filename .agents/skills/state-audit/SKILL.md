---
name: state-audit
description: Discover, rank, and systematically collapse implicit state machines across Python, TypeScript/React, and SQL migrations using hotspot-weighted static scanning and cold semantic verification.
---

# Implicit State Machine Audit

Use this skill when running a periodic repo-wide audit (*"find all implicit state machines in my app"*), triaging recurring bug clusters, or planning a state-space minimization refactor.

## 1. Stage A — Deterministic Candidate Scan

Run the hotspot-weighted candidate scanner from the repository root:

```bash
./apps/engine/.venv/bin/python3 apps/engine/state_audit.py --top 20
```

Useful filters:

```bash
./apps/engine/.venv/bin/python3 apps/engine/state_audit.py --surface sql --top 15
./apps/engine/.venv/bin/python3 apps/engine/state_audit.py --surface python --top 15
./apps/engine/.venv/bin/python3 apps/engine/state_audit.py --surface web --top 15
./apps/engine/.venv/bin/python3 apps/engine/state_audit.py --json --no-git
```

The scanner ranks candidates by `signal_score * domain_weight * hotspot_multiplier` (combining `apps/engine/hotspots.py` fix-ratio and domain blast radius across DB/execution, engine/proxy, and web UI).

## 2. Stage B — Semantic Verification (Zero-Noise Filter)

Do not treat raw scanner hits as backlog items. Fan out read-only `research` subagents across 3 slices (DB/Execution, Engine/Proxy, Web) to inspect the top candidates:

1. **Identify the actual state variables** (`file:line` or `table.column`).
2. **Count representable vs. valid states** (e.g., 3 booleans = 8 representable, 4 valid -> 4 illegal).
3. **Require a concrete failure mode**: name at least one reachable illegal state, stuck transition, or double-write path. **Drop any candidate without a concrete failure mode** (harmless UI toggles and static config objects are not debt).
4. **Assign severity**:
   - `P0`: Money, trade ledger, order mirror, or stranded/corrupted DB row.
   - `P1`: Async race, retry storm, thundering herd, silent task drop, or skipped schedule window.
   - `P2`: UI flicker, layout shift, double-submit, or stranded interactive control.

## 3. Record in the Canonical Registry

Update §3 (**Implicit State Debt & Refactoring Backlog**) in `wiki/concepts/state-machines.md`:
- Remove any row whose explicit FSM and guards have already landed.
- Add verified findings with `Priority`, `Surface`, `Current Implicit Mechanism (file:line)`, `Concrete Illegal State`, and `Target Refactored State`.
- Run `./apps/engine/.venv/bin/python3 apps/engine/wiki_lint.py` to verify all backticked paths and `[[wikilink]]` targets resolve.

## 4. Collapse Safely (One Machine per Worktree)

Never bundle multiple state-machine refactors into one PR. Pick one `P0`/`P1` row at a time and execute via `.agents/skills/implement/SKILL.md`:
1. **Enforce at the lowest authoritative layer**:
   - SQL: `CHECK` enum + cross-column `CHECK` + `BEFORE UPDATE` transition trigger + CAS writes.
   - Python: `StrEnum` / tagged dataclass union + explicit `ALLOWED_TRANSITIONS` guard failing fast.
   - Web: Discriminated union + pure helper/reducer (`useState` sprawl collapsed into one phase union).
2. **Prove invariants mechanically**: add a Hypothesis `RuleBasedStateMachine` test (see `apps/engine/tests/test_portfolio_invariants_pbt.py`) or exhaustive transition-matrix unit test.
3. **Promote in docs**: move the completed machine from §3 (Debt) to §2 (Canonical Registry) in `wiki/concepts/state-machines.md`.
