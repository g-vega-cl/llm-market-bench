---
tags: [agent, workflow, worktrees, skills, tdd, governance]
category: concept
---

# Agentic Worktree Spine and 4-Layer Context

`llm-market-bench` standardizes Antigravity CLI (`agy`), Pi, Hermes, and Grok (`.grok/`) as interchangeable full-stack coding peers sharing one 4-layer progressive context architecture, one `.agents/skills/` spine, isolated git worktrees, and deterministic sensor-gated verification.

## 1. Progressive 4-Layer Context Layout

To avoid 18 KB per-turn prompt bloat and silent rule truncation while keeping Hermes and Pi subdirectory discovery active:

1. **Layer 1 (Learn): Root Map (`AGENTS.md`, symlinked from `GEMINI.md`, `<= 5 KB`), On-Disk Memory & Scoped Rules** — Concise repository map plus the 4-layer agent loop (Learn, Guard, Review, Score), exact build/test commands, universal invariants, and `### QMD Search`. Multi-session or stalled tasks track live state in optional ephemeral `specs/<slug>/PROGRESS.md` (`Done` / `Failed Attempts` / `Next`) while keeping `specs/<slug>/SPEC.md` immutable (`<= 60` lines). Legacy `.hermes.md`, `.pi/APPEND_SYSTEM.md`, `.claude/`, and `opencode.json` remain removed so Antigravity, Pi, and Hermes load `apps/engine/AGENTS.md`, `apps/web/AGENTS.md`, `PRODUCT.md`, and `.agents/rules/design-spec.md` cleanly.
2. **Layer 2 (Guard): Deterministic Hooks, TDD & Blind-Spot Compounding** — Isolated `.worktrees/<slug>` execution with fail-closed `PreToolUse` / `tool_call` gates (`apps/engine/agent_pre_tool_gate.py`, `.pi/extensions/bench-gate.ts`), Ponytail Minimal-Code Ladder, and the rule to lock repeatable blind spots into skills/hooks plus regression tests rather than bloating `AGENTS.md`.
3. **Layer 3 (Review): Unified `.agents/skills/` Spine (symlinked to `.pi/skills/`), Cold Critique & Multimodal QA** — `/grill-me`, `wayfinder`, `/implement`, `/qa` (live browser + `360x800` and `1280x900` `.scratch/qa/` PNG capture and visual inspection via `read_file`), `/verify` (8-tier verification + `.agents/reviewer-profiles.json` cold subagent review), `/ship` (`disable-model-invocation: true`, deletes ephemeral `PROGRESS.md` after compounding), `qmd-wiki`, `last30days`, `unslop`, `code-hotspots`, `creative-ideation`, and `gemini-api-dev`. Seven migrated Hermes skills (including portfolio-mark-to-market) are landing in `.agents/skills/` on `feat/agent-harness-unification`.
4. **Layer 4 (Score): Compiled Memory & Behavioral Trace Evals** — `wiki/` reverse code graph (`apps/engine/wiki_graph.py`, `apps/engine/wiki_lint.py`, QMD MCP) paired with `apps/engine/agent_trace_eval.py` (`apps/engine/tests/test_agent_trace_evals.py`), scoring Antigravity, Pi, and Hermes JSONL traces across 7 workflow assertions (`--strict`, `--json`, `--latest`) to prevent silent regressions when editing prompts, skills, hooks, or models.

## 2. Plan-Gated Execution & Worktree Isolation

1. **Pre-Plan Alignment & Sign-Off**: Ambiguous prompts open with a 3-line Goal Card (`.agents/rules/communication.md`, [[concepts/goal-card-communication]]) and wait for confirmation before writing `SPEC.md` or editing code. Every approved task presents a compact plan naming exact files, invariants, and the failing TDD test case (inline for localized bug fixes; `<= 60`-line `specs/<slug>/SPEC.md` for multi-file features, migrations, or trading/risk logic, with large measurements moved to `specs/<task>/RESEARCH.md`) and waits for phase-scoped sign-off.
2. **Uninterrupted Worktree Run**: Once approved, `/implement` bootstraps `.worktrees/<slug>` via `scripts/worktree-new.sh` and executes end-to-end without pausing on micro-decisions, guarded by `apps/engine/agent_pre_tool_gate.py`, `.grok/hooks/pre-tool-gate.json` (4th harness; read-tool matcher parity landing on `feat/agent-harness-unification`), and `.pi/extensions/bench-gate.ts`. Tier 7 cold reviews in `.pi/agents/reviewer.md` are risk-tiered (required for `> 2` prod files, `db/migrations/`, `apps/engine/execution/`, `apps/engine/trading/`, `apps/engine/autoresearch/`, `apps/web/src/routes/`, or Red-Line paths; optional on localized low-risk diffs) and diff-scoped (1 automatic reviewer default, max 2 specialized on high-stakes diffs), classify findings into `BLOCKING`, `NON-BLOCKING` (max 5 items), and `OUT-OF-SCOPE` (max 3 items, plus optional 2-line advisory `SIMPLER DESIGN`), and stop after **2 rounds** (escalating on Round 2 `FAIL` or a 2-strike check stall). End-of-day reviews use the `daily-recap` CLI workflow (landing in apps/engine/cli/recap.py on `feat/agent-harness-unification` as command 36). `.agents/skills/verify/SKILL.md` ends with a 6-line Finish Gate (`Ready to /ship: YES / NO`).
3. **Hold Until `/ship`**: Verified worktree branches stay isolated until explicit `/ship` or PR merge, preventing unreviewed commits from triggering `docker/archive/watch_web_deploy.sh`. Never push while a cold reviewer is running; `/ship` appends sanity-checked `OUT-OF-SCOPE` items (`[UNVERIFIED]`, max 3) to `[[entities/triage-inbox]]` so `ROADMAP.md` stays product-focused.
4. **Always-On Turn Footer & Mechanical Finish Gate**: Every planning, coding, review, or deploy reply ends with `State:` (`TurnState` in `[[concepts/state-machines]]`) and a concrete `Next:` line so users never guess whether a feature is ready to ship. `apps/engine/agent_finish_status.py` verifies real git cleanliness and branch isolation for Hermes `hooks.pre_verify` (`--hermes-pre-verify`), Pi `.pi/extensions/finish-gate.ts` (`--pi-check`, `agent_before_settle` + live `setStatus` bar), and direct CLI checks (`--status`), capped at one invisible nudge per turn.

## 3. Fedora Persistence & Fast Hooks

- `.husky/pre-commit` runs strictly fast deterministic checks (`apps/engine/secret_scanner.py`, Ruff, targeted pytest, Biome, `tsc`, Vitest, and structural `apps/engine/wiki_lint.py`), omitting slow LLM `auto-wiki` calls and GPU `qmd embed`.
- `scripts/install-fedora-agent-units.sh` provisions lingering `systemd --user` timers for stale lockfile cleanup (`scripts/worktree-janitor.sh`), background `knowledge-db` mirror sync and locked QMD indexing/embedding (`scripts/qmd-garden.sh` calling `sync_knowledge_db.py --no-qmd` before serialized `qmd update`), and a persistent `tmux` PTY bridge (`scripts/pi-telegram-daemon.sh`) for `@llblab/pi-telegram`. The bridge unit also sets `PI_GOAL_AUTO_CONFIRM=1`: the bridge does not render `ctx.ui` dialogs, so an unanswered `pi-goal-x` goal or task-list confirmation would block the turn indefinitely.
- **Telegram Slash Command Parity**: `.pi/extensions/telegram-workflow-commands.ts` registers `/verify` and `/ship` with `@llblab/pi-telegram`'s native BotCommand menu and expands `.pi/skills/{verify,ship}/SKILL.md` into Pi's `<skill>` prompt block (because Telegram rejects `:` in command names and `@llblab/pi-telegram`'s `[telegram] ` prefix bypasses Pi's `/skill:` expansion), while Hermes exposes `.agents/skills/` via `skills.external_dirs` and pins `ship`/`verify` ahead of Telegram's 60-command menu cap via `platforms.telegram.extra.command_menu.priority`.

## Related

- [[entities/agent-rules]]
- [[entities/agent-pre-tool-gate]]
- [[entities/verify-skill]]
- [[entities/triage-inbox]]
- [[entities/wiki-linter]]
- [[entities/free-llm-proxy]]
- [[concepts/qmd-wiki-skill]]
- [[entities/knowledge-db-sync]]
