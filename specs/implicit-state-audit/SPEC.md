# Implicit State Machine Discovery & Prevention

## Objective
Prevent new implicit state machines at diff time, provide a hotspot-ranked deterministic candidate scanner plus audit skill to surface existing ones across Python, TypeScript, and SQL migrations, and refresh `wiki/concepts/state-machines.md` §3.

## Simplest Acceptable Version
Restore an explicit state-space check in `.pi/agents/reviewer.md`, ratchet new migration `*status TEXT` columns to require `CHECK` constraints in `test_migration_grants.py`, add a stdlib `apps/engine/state_audit.py` scanner cross-ranked with `hotspots.py` plus `.agents/skills/state-audit/SKILL.md`, and run one audit pass to refresh `wiki/concepts/state-machines.md` §3.

## Prior Art (QMD)
- `[[concepts/state-machines]]`, `[[concepts/staff-engineer-verification]]`, `[[entities/verify-skill]]`, `[[entities/triage-inbox]]`

## Non-goals
- No production trading, DB migration, or UI state-machine refactors in this branch.
- No global AST linter banning `useState<boolean>` or `Optional[...]`.
- No edits to red-line paths (`db/migrations/*`, `.agents/hooks.json`, `verify.sh`, `.github/workflows/*`).

## Acceptance Criteria
- WHEN `.pi/agents/reviewer.md` is audited by `test_verify_skill.py`, THE SYSTEM SHALL verify an explicit state-space / implicit-lifecycle check referencing `wiki/concepts/state-machines.md`.
- WHEN a new migration (`> 20261210`) adds a `*status TEXT` column without an inline or table-level `CHECK` constraint referencing that column, THE SYSTEM SHALL fail `test_migration_grants.py`.
- WHEN `apps/engine/state_audit.py` runs across Python, TypeScript, and SQL migrations, THE SYSTEM SHALL return deterministic hotspot-weighted candidates (`--top`, `--json`, `--no-git`) with colocated `< 100ms` tests in `apps/engine/test_state_audit.py`.
- WHEN `.agents/skills/state-audit/SKILL.md` is executed against this repo, THE SYSTEM SHALL refresh `wiki/concepts/state-machines.md` §3 with verified, concrete `P0`/`P1`/`P2` implicit state debt and prune stale resolved rows.

## Permitted Paths
- `specs/implicit-state-audit/SPEC.md`
- `.pi/agents/reviewer.md`
- `.agents/skills/state-audit/SKILL.md`, `.pi/skills/state-audit`
- `apps/engine/state_audit.py`, `apps/engine/sql_state_scan.py`, `apps/engine/test_state_audit.py`
- `apps/engine/tests/test_migration_grants.py`, `apps/engine/tests/test_verify_skill.py`
- `wiki/concepts/state-machines.md`

## Forbidden Red-Line Paths
- `db/migrations/*`, `.agents/hooks.json`, `.agents/skills/verify/scripts/verify.sh`, `.github/workflows/*`

## Verification Commands
- `cd .worktrees/implicit-state-audit/apps/engine && ./.venv/bin/python3 -m pytest test_state_audit.py tests/test_migration_grants.py tests/test_verify_skill.py`
- `cd .worktrees/implicit-state-audit && ./.agents/skills/verify/scripts/verify.sh --engine`
- `cd .worktrees/implicit-state-audit && ./apps/engine/.venv/bin/python3 apps/engine/wiki_lint.py`
