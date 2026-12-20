# Agent Harness Unification, Shared Skills, Daily Recap CLI, and Trace Eval Fixes

## Objective
Eliminate recurring Pi/Hermes friction identified in the 2026-12-20 log audit by unifying shared skills, adding a deterministic `daily-recap` CLI command, fixing `agent_trace_eval.py` Hermes blind spots, closing `agent_pre_tool_gate.py`/`verify.sh`/`finish-gate.ts` gaps, and resolving rule/skill contradictions.

## Simplest Acceptable Version
Migrate active Benchify skills from `~/.hermes/skills/` into `.agents/skills/` (slimmed `< 16,000` bytes each, path-clean for `wiki_lint.py`, symlinked into `.pi/skills/`), add `daily-recap --json` in `apps/engine/cli/recap.py` (wired in `parser.py` + `router.py` without editing `core/config.py`), register `/grill_me` in `telegram-workflow-commands.ts`, fix the 4 Hermes schema blind spots in `agent_trace_eval.py`, close `sudo`/`timeout`/`nice`/`xargs`/destructive-git/`.grok` gaps in `agent_pre_tool_gate.py` & `gate_policies.py`, fix `verify.sh:189` `PROD_PY` + import-root list + `free_llm_proxy` ruff parity in `pre-commit`/`ci.yml`, fix `finish-gate.ts` `verify.sh` matching + `agent_finish_status.py` Q&A default, and resolve `verify/SKILL.md` & `implement/SKILL.md` & `ship/SKILL.md` contradictions.

## Non-goals
- Do NOT touch `.agents/skills/grill-me/SKILL.md` (dirty user edit on `main`) or `apps/engine/core/config.py` (owned by engine slice).
- Do NOT touch `apps/engine/{execution,trading,tasks,audit}/**`, `apps/web/`, or `wiki/`.

## Acceptance Criteria
- WHEN Pi or Antigravity inspects `.agents/skills/` / `.pi/skills/`, THE SYSTEM SHALL expose slim (`< 16 KB`) shared skills for `portfolio-mark-to-market`, `trade-alert-forensics`, `ci-parity-triage`, `frontend-change`, `requirements-grilling` (+ `references/probing-a-running-product.md`), `system-portfolio-execution`, and `autoresearch-loop-audit`.
- WHEN `daily-recap --json` runs with injected client/mock data, THE SYSTEM SHALL output open-vs-now portfolio returns, archived exclusion, Alpaca receipt coverage, and `trades.reasoning` without ad-hoc `.scratch` scripts.
- WHEN `agent_trace_eval.py` scores Hermes sessions, THE SYSTEM SHALL recognize `delegate_task`, `browser_exec` screenshots + `vision_analyze`, deferred `tool_call(mcp__qmd__*)`, and ignore synthetic `role='user'` notices in `plan_before_edit`.
- WHEN `agent_pre_tool_gate.py` sees `sudo cat .env`, `timeout 5 git push --force`, `git checkout .`, `git switch -f`, `git branch -D`, or `source deploy_secondary.sh`, THE SYSTEM SHALL block/ask consistently; `git restore --staged` SHALL be allowed.
- WHEN `verify.sh`, `finish-gate.ts`, `agent_finish_status.py`, `verify/SKILL.md`, `implement/SKILL.md`, and `ship/SKILL.md` run or are checked, THE SYSTEM SHALL have zero contradictory rules, catch `backtest_*.py` in `PROD_PY`, and keep all `SKILL.md` `< 16 KB`.

## Permitted Paths
- `specs/agent-harness-unification/SPEC.md`
- `.agents/**` (excluding `.agents/skills/grill-me/SKILL.md`)
- `.pi/**`, `.grok/**`, `.husky/pre-commit`, `.github/workflows/ci.yml`
- `apps/engine/{agent_pre_tool_gate.py,gate_policies.py,agent_finish_status.py,agent_trace_eval.py}`
- `apps/engine/cli/{recap.py,parser.py,router.py,test_recap.py,test_cli.py}`
- `apps/engine/tests/{test_agent_*.py,test_wiki_graph_and_fast_hooks.py}`

## Forbidden Red-Line Paths
- Approved by user ("Spec and execute all of them") for scoped hardening in `agent_pre_tool_gate.py`, `gate_policies.py`, `agent_finish_status.py`, `verify.sh`, `.husky/pre-commit`, `.github/workflows/ci.yml`. Do not edit `db/migrations/*` or `apps/engine/autoresearch/evaluator.py`.

## Verification Commands
- `cd apps/engine && ./.venv/bin/python3 -m pytest tests/test_agent_*.py cli/test_recap.py cli/test_cli.py tests/test_wiki_graph_and_fast_hooks.py -q`
- `ALLOW_REDLINE_EDIT=1 ./.agents/skills/verify/scripts/verify.sh --fast`
