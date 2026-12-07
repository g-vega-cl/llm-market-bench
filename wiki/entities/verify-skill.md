---
tags: [verification, skill, testing, linting, agent-tooling]
category: entity
---

# Verify Skill

The **verify skill** (`.agents/skills/verify/`) is the post-coding verification protocol for LLM Market Bench. It is invoked after every coding round or via `/verify` to audit changes against production standards — guaranteeing zero regressions, passing builds, hermetic test isolation, financial and domain sanity, architectural compliance, and Principal / Distinguished Engineer / Technical Fellow code quality.

The skill ships as two files:

- `.agents/skills/verify/SKILL.md` — the protocol describing eight verification tiers, the interactive decision triage, and the required report format.
- `.agents/skills/verify/scripts/verify.sh` — a bundled runner that executes the relevant checks.

## Verification Tiers

The protocol audits every changed file through eight tiers; none may be skipped.

- **Tier 1: Static hygiene, size ceilings & hotspot forensics** — Ruff (`E, F, I, UP, B, SIM, C901, DTZ, S110, S112, S307, S602, S605`) and Biome must pass with zero warnings. Enforces a 400-LOC soft ceiling and 800-LOC hard ceiling per file, colocated tests (`foo.py` ↔ `test_foo.py`, `foo.tsx` ↔ `foo.test.tsx`), checks `apps/engine/hotspots.py` for `CRITICAL`/`HIGH` risk files, and validates engine production import root hygiene.
- **Tier 2: Build & type integrity** — `pnpm run typecheck` (`tsc --noEmit`) and `pnpm run build` must pass. Vitest (`pnpm test`) and Biome do not perform type checking because they only transpile; `pnpm run typecheck` is mandatory on all TypeScript changes. Also covers subprocess safety (no compound or multiline `-c` commands), scratch-script usage, and CI workflow secret parity for new `core/config.py` keys.
- **Tier 3: Hermetic testing & coverage** — Tests must make zero external network calls and pass without ambient environment variables. Engine coverage must stay ≥ 70%, web coverage ≥ 40%. Bug fixes require a failing-without-change regression test.
- **Tier 4: Domain, API & financial invariants** — Financial bounds checks (implied volatility, spot prices, option deltas, put/call distribution), spot vs futures separation, explicit HTTP 401/403/429/400 handling, weekend and zero-row handling, `America/New_York` timezone enforcement, trade idempotency, FIFO lot matching, short-position prevention, RLS on new migration tables, self-hosted PostgreSQL and PostgREST schema parity (verifying migrations hermetically via `apps/engine/tests/test_migration_grants.py` and confirming new `sys-*` portfolio provisioning online), and tool-definition parity across `tools.json`, `core/llm/tools.py`, `program.md`, and `test_tools_consistency.py`.
  - **Secondary edge replica & PostgREST schema reload (MANDATORY on migrations)** — Physical streaming replication on the MiniPC edge replica (`cv-minipc@minipc`) does **not** forward PostgreSQL `NOTIFY` events (`NOTIFY pgrst, 'reload schema'`), and the standby PostgREST runs with `PGRST_DB_CHANNEL_ENABLED: false`. Because `docker/archive/nginx.secondary.conf` routes all `GET` read queries directly to the MiniPC PostgREST instance, leaving the replica un-restarted causes silent `PGRST205: Could not find table ... in schema cache` failures on public web read paths (`https://benchify-archive-db.clvg.uk`). Whenever migrations are created or applied, the agent MUST deploy to the MiniPC edge node (unsandboxed, after verifying Tailscale SSH with `ssh -o BatchMode=yes cv-minipc@minipc true` — if Tailscale check-mode prompts for browser login, ask the user to authenticate via `ssh cv-minipc@minipc` first):
    ```bash
    ./docker/archive/deploy_secondary.sh cv-minipc@minipc
    ```
    (which syncs configs, executes `docker compose restart archive-postgrest` on the replica to force a schema cache reload, and probes local read health). Then execute a live read probe against `SUPABASE_PROJECT_URL` (`https://benchify-archive-db.clvg.uk/rest/v1/<new_or_modified_table>?limit=1`) to confirm `200 OK` and zero `PGRST205` errors.
- **Tier 5: Architecture, UI/UX & design system** — Zero frontend compute ([[concepts/zero-frontend-compute]]), consumption of `@llm-market-bench/ui-design-system` components, zero arbitrary Tailwind values, single dark theme, fluent responsive layout with no explicit breakpoints, and tool-first LLM architecture.
- **Tier 6: Observability & error resilience** — `logger.exception("...")` in `except` blocks ([[concepts/observability-standard]]) and no swallowed errors.
- **Tier 7: Principal / Distinguished Engineer / Technical Fellow critical code & architecture review** — Diff-scoped adversarial review (the git diff and direct callers/callees) by spawning **1** isolated read-only subagent by default (max **2** specialized non-overlapping reviewers on high-stakes diffs: migrations, money/order execution, auth/RLS, or `> 300` non-test lines) via `invoke_subagent` (`TypeName: "research"`, `Role: "Principal / Distinguished Engineer / Technical Fellow Reviewer"`) on Antigravity, `reviewer` on Pi, or `delegate_task` on Hermes. Findings are strictly split into `BLOCKING` (requires concrete `Repro:` evidence; causes `FAIL`), `NON-BLOCKING` (in-diff cleanup; `WARN` only, does not block `/ship`), `OUT-OF-SCOPE` (max 3 one-liners; 30-second sanity check, then logged as `[UNVERIFIED]` in `[[entities/triage-inbox]]` at `/ship`), plus optional 2-line advisory `SIMPLER DESIGN` (never causes `FAIL`). Cold reviews are capped at **2 rounds** (Round 2 checks Round 1 fixes only; Round 2 `FAIL` stops and escalates). Mandates state-space minimization ("make illegal states unrepresentable", banning $2^N$ boolean flag sprawl), the 10/10 Methodical Agentic Debugging Protocol (locate/reproduce -> hypotheses -> evidence -> state isolation -> minimal fix), diff-scoped McCabe complexity (`C901` ≤ 15), and the System Design Interview rubric (append-only financial mutability, index/query shape alignment, cache invalidation, SPOFs and graceful degradation, and 10x scale limits). See `[[concepts/staff-engineer-verification]]` and `[[concepts/state-machines]]`.
- **Tier 8: Wiki & documentation synchronization** — **Mandatory sync**: Updates concept and entity pages for any modified formulas, models, tools, schemas, state machines, or UI flows. Enforces state machine synchronization against `[[concepts/state-machines]]`. Enforces strict config parity against `packages/config/tools.json` and `packages/config/models.json` via `apps/engine/wiki_lint.py`, preserves existing tool definitions during auto-wiki generation, refreshes `wiki/concepts/code-hotspots.md` via `hotspots.py --write-wiki`, auto-indexes new pages via `wiki_lint.py --fix`, and regenerates QMD vector embeddings (`qmd update && qmd embed`). Guarantees all backtick file references are root-relative and internal wikilinks resolve.

## The Runner

The runner script supports flags to scope the suite:

```sh
./.agents/skills/verify/scripts/verify.sh              # full suite (4 workers by default)
./.agents/skills/verify/scripts/verify.sh --sequential # full suite (strictly 1 worker, low CPU/RAM)
./.agents/skills/verify/scripts/verify.sh --fast       # lint, format, types, wiki (no builds/tests)
./.agents/skills/verify/scripts/verify.sh --engine     # engine-only
./.agents/skills/verify/scripts/verify.sh --web        # web-only
./.agents/skills/verify/scripts/verify.sh --hotspots   # hotspot & churn forensics only
```


It synchronizes the wiki (`hotspots.py --write-wiki`, `wiki_lint.py --fix`, `qmd update && qmd embed`), verifies database migration grants and RLS integrity (`apps/engine/tests/test_migration_grants.py`), runs Ruff (`check`, `format --check`, and diff-scoped `C901` complexity), Biome, `hotspots.py`, TypeScript typecheck, the web production build, hermetic pytest with coverage (`--cov-config=.coveragerc`), and web tests with coverage. Test execution is capped at 4 workers (`pytest -n 4`, `pnpm test --maxWorkers=4`) for parity with `.husky/pre-commit`; `--sequential` drops the whole suite to 1 worker on low-memory hosts.

Unbounded `pytest -n auto` and an unpinned `pnpm test` are prohibited in both the runner and the skill protocol, so a full verify can never starve the host. CI is the only place that still uses `-n auto`, because it runs on dedicated runners; the local 4-worker cap never changes import resolution, so the `apps/engine` working-directory parity check is unaffected by the worker count.

### Subagent Delegation and Reviewer Contract

Tier 7 delegates cold-context adversarial review through each runtime's native subagent tool (`invoke_subagent` on Antigravity, `reviewer` on Pi, `delegate_task` on Hermes), passing strictly the 1-sentence goal and `git diff` with zero author rationalizations. The canonical diff-scoped audit checklist, finding classes (`BLOCKING`, `NON-BLOCKING`, `OUT-OF-SCOPE`, advisory `SIMPLER DESIGN`), and per-runtime bindings live in `.pi/agents/reviewer.md` and `.agents/reviewer-profiles.json` rather than being duplicated here.

### Migration Detection & Edge Replica Reminder

When `supabase/migrations/` exists, the runner additionally inspects `git diff --name-only HEAD~1 HEAD -- supabase/migrations/` and `git status --porcelain -- supabase/migrations/`. If any migration was touched in the recent commit or is dirty in the working tree, it prints a `[DATABASE / REPLICA MANDATE]` notice explaining that physical streaming replication does not propagate `NOTIFY` events, that the standby PostgREST does not auto-reload its schema cache without a container restart, and that the operator must run `./docker/archive/deploy_secondary.sh cv-minipc@minipc` and verify a live read probe against `SUPABASE_PROJECT_URL` with zero `PGRST205` errors. See [[entities/secondary-minipc-edge]] and [[concepts/hybrid-database-archival]].

### QMD Embed Failure Tolerance

`qmd embed` runs with its output captured to a temp file. A failure whose output matches a GPU VRAM constraint (`cuda error` or `out of memory`) is downgraded to a warning — the run continues, and BM25 keyword search remains fully updated because `qmd update` already completed. Any other `qmd embed` failure prints the captured output to stderr and aborts the run with a non-zero exit, so genuine embedding regressions are never silently swallowed.

## Triage and Finish Gate

Section 3 and Section 4 of `.agents/skills/verify/SKILL.md` are the single source of truth for decision triage and the closing report. Verification pauses for `[[concepts/grill-me]]`-style triage only when a `BLOCKING` fix changes product semantics or Round 2 returns `FAIL`, and ends every run with the 6-line **Finish Gate** (`Ready to /ship: YES / NO`), queuing sanity-checked `OUT-OF-SCOPE` items for `[[entities/triage-inbox]]` at `/ship`.

## Related

- [[concepts/state-machines]]
- [[concepts/staff-engineer-verification]]
- [[concepts/grill-me]]
- [[concepts/project-linting]]
- [[concepts/code-hotspots]]
- [[concepts/observability-standard]]
- [[concepts/zero-frontend-compute]]
- [[entities/hotspots]]
- [[entities/wiki-linter]]
- [[entities/triage-inbox]]
- [[entities/agent-rules]]
- [[entities/secondary-minipc-edge]]
- [[concepts/hybrid-database-archival]]
