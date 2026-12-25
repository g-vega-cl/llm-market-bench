# Bug-Free Multi-Agent Audit Loop

## Goal Card
- **Goal**: Rebase `.worktrees/bug-free-audit` onto `main`, verify and finish all 36 Hermes audit findings (including `agent_pre_tool_gate.py`, `secret_scanner.py`, and atomic Postgres short reservation/COVER settlement for `system_shorts.py`), then sweep engine, proxy, cron, and web until a fresh 3-agent cold cohort reports zero blocking bugs.
- **Done when**: Fresh 3-agent cold cohort (engine, proxy/cron, web) confirms zero blocking bugs and `./.agents/skills/verify/scripts/verify.sh` passes cleanly inside `.worktrees/bug-free-audit` (capped at 3 repair rounds).
- **Invariants**:
  - Zero commits, pushes, merges to `main`, or production deploys without explicit `/ship` approval.
  - Zero weakened tests, deleted assertions, or skipped tests; hermetic tests only (`< 100ms`, no sockets/DNS/sleep).
  - Preserve financial accounting, attestation, billing, RLS, and PostgREST GRANT contracts (`tests/test_migration_grants.py`, `tests/test_migration_sql_contracts.py`).
  - Keep `apps/engine` imports relative to `apps/engine` and `apps/web` presentation-only.
- **Not doing**: Unrelated UI redesigns, new product features, or production MiniPC deploys.

## Permitted Paths
- `apps/engine/**` (including `agent_pre_tool_gate.py`, `secret_scanner.py`, execution, tasks, notifications, anchoring, audit, local_autoresearch, tests)
- `apps/free_llm_proxy/**`
- `apps/cron-dispatcher/**`
- `apps/web/**`
- `db/migrations/*.sql` (new migration for atomic short reservation/COVER)
- `specs/bug-free-audit/**`

## Plan
1. Rebase `feat/bug-free-audit` onto `main` (`e069d6d8`), resolve `.agents/rules/design-spec.md`, and run baseline `./.agents/skills/verify/scripts/verify.sh` to see current pass/fail state of Hermes's 40 edited files.
2. Implement the 3 previously blocked/partial items via Red-Green-Refactor TDD:
   - `apps/engine/agent_pre_tool_gate.py`: block blanket pathspecs (`:/`, `*`, `:*`, `.` variants).
   - `apps/engine/secret_scanner.py`: stop skipping lines merely for `<`, `>`, `...`, or `example` when real secret patterns match.
   - `db/migrations/20261225130000_atomic_system_short_ops.sql` + `apps/engine/execution/system_shorts.py`: add unique partial index / atomic Postgres RPCs for short reservation and COVER settlement (with RLS/GRANTs and clean fallback/tests).
3. Run Round 1 cold 3-agent parallel audit (`research` read-only subagents with zero prior history):
   - Auditor 1 (Engine): verify all 24 Hermes engine findings + audit engine execution, tasks, anchoring, audit, notifications, local_autoresearch, and new migration/guardrails.
   - Auditor 2 (Proxy & Cron): verify all 5 Hermes proxy/cron findings + audit `apps/free_llm_proxy/` and `apps/cron-dispatcher/`.
   - Auditor 3 (Web): verify all 7 Hermes web findings + audit `apps/web/src/features/chat/`, `apps/web/src/features/llm-logs/`, `apps/web/src/routes/`, and `apps/web/src/shared/auth/`.
4. Cross-verify every `BLOCKING` finding against exact `file:line` / repro; fix confirmed bugs with failing-first TDD tests.
5. Repeat fresh cold 3-agent cohort audits (up to 3 total repair rounds) until all 3 fresh auditors return `BLOCKING: []` and full `./.agents/skills/verify/scripts/verify.sh` is green.
