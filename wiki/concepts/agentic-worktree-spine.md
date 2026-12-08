---
tags: [agent, workflow, worktrees, skills, tdd, governance]
category: concept
---

# Agentic Worktree Spine and 4-Layer Context

`llm-market-bench` standardizes Antigravity CLI (`agy`), Pi, and Hermes as interchangeable full-stack coding peers sharing one 4-layer progressive context architecture, one `.agents/skills/` spine, isolated git worktrees, and deterministic sensor-gated verification.

## 1. Progressive 4-Layer Context Layout

To avoid 18 KB per-turn prompt bloat and silent rule truncation while keeping Hermes and Pi subdirectory discovery active:

1. **Layer 1: Root Map (`AGENTS.md`, symlinked from `GEMINI.md`, `< 6 KB`)** — Defines the Plan-Gated Worktree Workflow, Ponytail Minimal-Code Ladder (delete > configure > stdlib/repo > small vertical slice), exact build/test commands, universal invariants, and `### QMD Search`. Legacy `.hermes.md`, `.pi/APPEND_SYSTEM.md` (removed), `.claude/`, and `opencode.json` are removed so all three CLIs load progressive subdirectory rules cleanly.
2. **Layer 2: Scoped Domain & Product Rules** — `apps/engine/AGENTS.md` (import root hygiene, tool-first trading agents, local hermetic autoresearch, PostgREST `PGRST205` replica reload), `apps/web/AGENTS.md` (zero frontend compute, Voxel UI rules), `PRODUCT.md` ("show the receipts" anti-scammer proof positioning), and glob-triggered `.agents/rules/design-spec.md`.
3. **Layer 3: Unified `.agents/skills/` Catalog (symlinked to `.pi/skills/`)** — `/grill-me`, `wayfinder`, `/implement` (worktree TDD), `/qa` (live browser + Impeccable Voxel UI critique at 360px and desktop), `/verify` (8-tier verification + `.agents/reviewer-profiles.json` cold-context subagent review), `/ship` (`disable-model-invocation: true`), `qmd-wiki`, `last30days`, `unslop`, `code-hotspots`, `creative-ideation`, and `gemini-api-dev`.
4. **Layer 4: Compiled Memory & Reverse Code Graph** — `wiki/` queried on demand via `apps/engine/wiki_graph.py` and `apps/engine/wiki_lint.py` (`--affected-by`, `--topic-map`, plus skill/rule/symlink checks), exposed across all CLIs via `qmd` (`wiki`, `git-history`, `knowledge-db`, `specs`) and `context7` MCP servers in `.mcp.json`, `.pi/mcp.json`, and `.agents/plugins/context7/`.

## 2. Plan-Gated Execution & Worktree Isolation

1. **Pre-Plan Alignment & Sign-Off**: For features or ambiguous behavior changes, agents first echo the 1-sentence goal, propose the **Simplest Acceptable Version** with an explicit **Not building** list, and ask up to 4 product questions in one message with `(Recommended)` defaults before writing any `SPEC.md` or code (skipped for pure questions and obvious localized bug fixes). Every task then presents a compact plan naming exact files, invariants, and the failing TDD test case (inline in chat for localized bug fixes; `<= 60`-line `specs/<slug>/SPEC.md` for multi-file features, migrations, or trading/risk logic, with large measurements moved to `specs/<task>/RESEARCH.md`) and waits for explicit CLI or Telegram sign-off.
2. **Uninterrupted Worktree Run**: Once approved, `/implement` bootstraps `.worktrees/<slug>` via `scripts/worktree-new.sh` and executes end-to-end without pausing on micro-decisions, guarded by `apps/engine/agent_pre_tool_gate.py` and `.pi/extensions/bench-gate.ts`. Tier 7 cold reviews in `.pi/agents/reviewer.md` are diff-scoped (1 automatic reviewer default, max 2 specialized on high-stakes diffs), classify findings into `BLOCKING`, `NON-BLOCKING`, and `OUT-OF-SCOPE` (plus optional 2-line advisory `SIMPLER DESIGN`), and stop after **2 rounds** (escalating on Round 2 `FAIL` or a 2-strike check stall). `.agents/skills/verify/SKILL.md` keeps a throwaway `.scratch/` adversarial probe for trading, risk, API, migration, or safety-gate diffs, and ends with a 6-line Finish Gate (`Ready to /ship: YES / NO`).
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
