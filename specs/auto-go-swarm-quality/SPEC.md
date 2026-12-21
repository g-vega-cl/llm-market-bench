# Auto-Go Swarm Quality Workflows & Empirical Audit

## Objective
Add a portable `auto-go` swarm orchestrator (`scripts/swarm_orchestrator.py`) for Antigravity, Pi, and Hermes running three quality workflows (cold review panel, test-gated edge-case/mutation probe, Best-of-N worktree patch racing) with an empirical audit ledger and historical bug replay benchmark to measure real quality lift over a single-agent baseline.

## Simplest Acceptable Version
Three `< 400`-LOC Python modules in `scripts/` spawn headless `pi -p --mode json --no-session --model auto-go` workers with explicit timeouts, log structured metrics to `$XDG_DATA_HOME/llm-market-bench/swarm-audit/runs.jsonl`, wire the `review` panel into `/verify` Tier 7 on every diff, and replay 5 to 10 historical bug commits to score catch/win rates against Worker 1 baseline.

## Prior Art (QMD)
- `[[entities/free-llm-proxy]]`, `[[entities/verify-skill]]`, `[[concepts/staff-engineer-verification]]`, `[[concepts/agentic-worktree-spine]]`, `[[concepts/state-machines]]`, `[[concepts/test-latency-guards]]`.

## Non-goals
- Editing `apps/free_llm_proxy/providers.json` or adding new proxy aliases (strict `auto-go` everywhere).
- Editing Red-Line scripts (`verify.sh`, hooks, `gate_policies.py`, `agent_trace_eval.py`).
- Auto-committing, auto-merging, or leaving ephemeral worktrees or scratch probes inside the repo.

## Acceptance Criteria
- WHEN `scripts/swarm_orchestrator.py review --goal <text> [--base <ref>] [--workers 3]` runs, THE SYSTEM SHALL spawn `N` (default 3, 180s cap each) read-only `pi -p --mode json --no-session --model auto-go --tools read,bash` workers using `.pi/agents/reviewer.md`, tag Worker 1 as `baseline`, deduplicate `BLOCKING` findings, return surviving verdicts plus `UNVERIFIED: K/N workers failed` on partial failure, and fail closed (`UNVERIFIED`, non-zero exit) on `0/N` successes.
- WHEN `scripts/swarm_orchestrator.py probe --goal <text> [--workers 2]` runs, THE SYSTEM SHALL spawn `N` (default 2, 300s cap) workers in isolated scratch copies outside the repo (following `.agents/skills/verify/references/mutation-harness.md`: baseline green pass first, never count collection errors or skips as caught) and report only verified failing edge-case tests or killed/missed mutants.
- WHEN `scripts/swarm_orchestrator.py race --task <text> [--workers 3]` runs, THE SYSTEM SHALL create `N` (default 3, 300s cap) ephemeral git worktrees, run headless `pi -p` workers against `auto-go`, referee each candidate with deterministic `verify.sh` or targeted tests, output ranked passing diffs without committing, and remove every ephemeral worktree in `finally`.
- WHEN any workflow finishes, THE SYSTEM SHALL append one JSONL row to `$XDG_DATA_HOME/llm-market-bench/swarm-audit/runs.jsonl` capturing mode, tokens, wall-clock, per-worker `StrEnum` status, optional routed provider/model from `GET https://llm.clvg.uk/v1/logs`, and marginal lift over Worker 1 baseline.
- WHEN `scripts/swarm_orchestrator.py replay-audit --commits <N>` and `report` run, THE SYSTEM SHALL replay 5 to 10 historical bug-fix commits from `git log` in isolated worktrees (never mutating current checkout), compare single-agent baseline vs swarm catch/fix rates per 100k tokens, and print a keep/cut summary table.
- WHEN `/verify` Tier 7 runs (`.agents/skills/verify/SKILL.md`, `.agents/reviewer-profiles.json`), THE SYSTEM SHALL invoke `scripts/swarm_orchestrator.py review` on every diff regardless of risk tier while preserving the 2-round review cap and 6-line Finish Gate.

## Permitted Paths
- `specs/auto-go-swarm-quality/SPEC.md`
- `scripts/swarm_orchestrator.py`, `scripts/swarm_workers.py`, `scripts/swarm_audit.py`
- `apps/engine/tests/test_swarm_orchestrator.py`
- `.agents/skills/verify/SKILL.md`, `.agents/reviewer-profiles.json`
- `wiki/entities/verify-skill.md`, `wiki/concepts/staff-engineer-verification.md`

## Forbidden Red-Line Paths
- `apps/free_llm_proxy/*`, `db/migrations/*`, `.github/workflows/*`, `.agents/skills/verify/scripts/verify.sh`, `apps/engine/agent_pre_tool_gate.py`, `apps/engine/agent_finish_status.py`, `apps/engine/agent_trace_eval.py`, `apps/engine/gate_policies.py`, `.husky/*`, `.pi/extensions/*`

## Verification Commands
- `cd apps/engine && ./.venv/bin/python3 -m pytest tests/test_swarm_orchestrator.py tests/test_verify_skill.py`
- `./apps/engine/.venv/bin/ruff check scripts/swarm_orchestrator.py scripts/swarm_workers.py scripts/swarm_audit.py apps/engine/tests/test_swarm_orchestrator.py`
- `cd apps/engine && ./.venv/bin/python3 wiki_lint.py`
- `./.agents/skills/verify/scripts/verify.sh --engine`
