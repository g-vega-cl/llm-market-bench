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
- **Tier 7: Principal / Distinguished Engineer / Technical Fellow critical code & architecture review** — Rigorous counterfactual audit ("Could this have been done better?"). Enforces mandatory adversarial red-team review by spawning an isolated `research` subagent on the cold git diff using the cold-context prompt template to eliminate author bias and sycophancy. The subagent is delegated through the host agent platform's native tool — `invoke_subagent` (`TypeName: "research"`, `Role: "Principal / Distinguished Engineer / Technical Fellow Reviewer"`) on Antigravity, or `delegate_task` on Hermes — so the protocol stays portable across agent runtimes. Mandates state-space minimization ("make illegal states unrepresentable", banning $2^N$ boolean flag sprawl, requiring explicit state transition matrices, and deriving state over caching mutable state). Enforces the 10/10 Methodical Agentic Debugging Protocol (5-step investigative loop: locate/reproduce -> hypotheses -> evidence -> state isolation -> minimal fix) to eliminate shotgun debugging. Runner script (`verify.sh`) deterministically flags silent exception swallowing (`contextlib.suppress(Exception)`) and shotgun surgery (>10 production files). Audits changes through the 5-step System Design Interview rubric (data mutability/append-only rules, index/query shape alignment, end-to-end data flow and cache invalidation, SPOFs and graceful degradation, and scale limits). Enforces anti-sycophancy (the delete check, comparing against an alternative design, "Tidy First"), SOLID and functional core / imperative shell separation, diff-scoped McCabe cyclomatic complexity (`C901` ≤ 15), explicit CAP/PACELC trade-off stances (CP for ledger/trade mutations, AP for read paths), idempotency, and physical resource intuition (zero N+1 queries, $O(1)$ dictionary lookups). Unmistakable tactical/hygiene defects (swallowed exceptions, unused imports, formatting drift, missing idempotency guards, broken wikilinks, improper imports) are auto-fixed immediately; user choices, structural pushback, and high-attention operational/risk items route through the **Interactive Decision & Attention Triage** (`[[concepts/grill-me]]` style). See `[[concepts/staff-engineer-verification]]` and `[[concepts/state-machines]]`.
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

### Subagent Delegation Across Agent Runtimes

Tier 7's adversarial review depends on spawning a cold-context `research` subagent, but the delegation primitive differs per host platform. The skill protocol names both: `invoke_subagent` on Antigravity (parameterized with `TypeName: "research"` and `Role: "Principal / Distinguished Engineer / Technical Fellow Reviewer"`), and `delegate_task` on Hermes. Only the 1-sentence goal plus the git diff is passed through the cold-context prompt template — no justifications, no rationalizations.

### Cold-Context Reviewer Prompt Axes

The adversarial reviewer prompt template carries six audit axes, and the subagent must address each:

1. **Correctness & Edge Cases** — off-by-one, null/empty, timezone, and market-hours boundaries.
2. **Concurrency & Race Conditions** — interleaved writers, partial failures, retry storms.
3. **Invariants & Idempotency** — re-running mid-flight must not duplicate data or corrupt state; financial mutations must be CP-safe.
4. **Complexity & Smells** — exceeding 10 decision branches (`C901`), shotgun surgery, leaked abstraction boundaries.
5. **Performance & Leaks** — N+1 query loops, unindexed queries, unstripped vector embeddings, unbounded table scans.
6. **L8–L10 Systemic Architecture & Subtraction** — whether the entire abstraction or table should be deleted rather than optimized, whether cross-node replication coherence is preserved (Primary PostgreSQL vs MiniPC PostgREST replica), and whether hardware/compute blast-radius isolation holds.

### Migration Detection & Edge Replica Reminder

When `supabase/migrations/` exists, the runner additionally inspects `git diff --name-only HEAD~1 HEAD -- supabase/migrations/` and `git status --porcelain -- supabase/migrations/`. If any migration was touched in the recent commit or is dirty in the working tree, it prints a `[DATABASE / REPLICA MANDATE]` notice explaining that physical streaming replication does not propagate `NOTIFY` events, that the standby PostgREST does not auto-reload its schema cache without a container restart, and that the operator must run `./docker/archive/deploy_secondary.sh cv-minipc@minipc` and verify a live read probe against `SUPABASE_PROJECT_URL` with zero `PGRST205` errors. See [[entities/secondary-minipc-edge]] and [[concepts/hybrid-database-archival]].

### QMD Embed Failure Tolerance

`qmd embed` runs with its output captured to a temp file. A failure whose output matches a GPU VRAM constraint (`cuda error` or `out of memory`) is downgraded to a warning — the run continues, and BM25 keyword search remains fully updated because `qmd update` already completed. Any other `qmd embed` failure prints the captured output to stderr and aborts the run with a non-zero exit, so genuine embedding regressions are never silently swallowed.

## Interactive Decision & Attention Triage

`SKILL.md` Section 3 defines the triage step that runs after automated checks and the Tier 7 subagent audit complete — and after unmistakable tactical/hygiene defects (swallowed exceptions, unused imports, formatting drift, missing idempotency guards, broken wikilinks, improper imports) are auto-fixed. Remaining choices and high-attention risks are never buried in a wall of report text or answered with a generic *"Proceed with fixes?"* prompt; they are triaged like `/grill-me` (`.agents/skills/grill-me/SKILL.md`).

**When to run vs. skip** — skip directly to the report (Section 4) when zero decision or high-attention items remain. Run the loop whenever a finding involves:

- **User choices or tradeoffs** — multiple viable fixes, counterfactual architecture alternatives, behavior or UX changes, file-split boundaries.
- **Structural pushback** flagged `WARN`/`FAIL` in Tier 7.
- **High-attention operational or risk items** the user must explicitly act on or acknowledge — a Tier 4 MiniPC edge replica deploy / live read probe after DB migrations, missing CI workflow secrets, or concrete 10x failure risks.

**The loop:**

1. **Pre-question summary** — show what already passed (or was auto-fixed) versus what needs a decision or attention.
2. **One question at a time** via `ask_question` (Antigravity) or `clarify` (Hermes), walking in dependency order. Put the `(Recommended)` option first, provide concrete mutually-exclusive fix options, and always include a deferral option (`"Defer / track as debt"` for code items, `"Acknowledge — handle later"` for operational items).
3. **Design-spec guardrail** — check `.agents/rules/design-spec.md` before proposing any UI/UX fix option; never propose banned patterns (floating tooltips, popovers, SVG title hovers, modals, accordions).
4. **Batch apply & single re-verification** — collect all answers across the loop first, apply every chosen fix together in one batch, run one re-verification pass over the affected checks, then emit the final Section 4 report.

## Report Format

`SKILL.md` Section 4 concludes every run with an eight-row status table — one row per tier — using PASS / WARN / FAIL plus notes and action items, followed by a mandatory 4-bullet **Principal / Distinguished Engineer / Technical Fellow Critique**:
1. **Subagent Verdict & Link**: `PASS` / `WARN (Debt Incurred)` / `FAIL` with clickable link `[principal-fellow-reviewer](conversation://<id>)`
2. **Tactical Defects Caught & Fixed**: Concrete bugs, bad practices, or principle violations caught by the subagent and resolved during verification
3. **Unresolved Structural Pushback & Fragilities**: What is still flimsy, leaky, or coupling too many modules, and what counterfactual design would eliminate it
4. **What Breaks First at 10x / Edge Cases**: Concrete failure modes under re-runs, partial crashes, regime shifts, or 10x scale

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
- [[entities/agent-rules]]
- [[entities/secondary-minipc-edge]]
- [[concepts/hybrid-database-archival]]
