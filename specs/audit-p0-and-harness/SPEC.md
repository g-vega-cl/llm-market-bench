# Audit P0 Security, Engine/Proxy Stability, Ops, and Agent Tooling Fixes

## Objective
Fix all P0 security, engine, proxy, edge-deploy, backup, web, and agent-tooling bugs identified in the 2026-12-13 repository and transcript audit.

## Simplest Acceptable Version
Close the `/chat` service-role RLS bypass and unrestricted `SECURITY DEFINER` RPCs; fix engine/proxy P0 runtime bugs (`conftest.py` `.env` leak, `fetch_daily_newsletter` dispatch, `attestation.py` retry loop, proxy `usage: null` and monotonic capped circuit breaker); repair `deploy_secondary.sh`, `nginx.web.secondary.conf`, `prune_backups.sh`, `backup_watch.sh`, `restore_drill.sh`, `wiki-lint.yml`, `/login` 404, and `/renko`; and unify agent finish-gate, worktree hooks, skills, and audit scripts.

## Non-goals
- Large dead-code deletion (`GardenBackdrop`, `features/today/`) and 700-LOC god-module splits (`runner.py`, `live_intraday_agent.py`, `sector_trading.py`, `stock_picks_trading.py`, `fetch-portfolios.ts`) stay in dedicated follow-up worktrees.

## Acceptance Criteria
- WHEN `/chat` calls `query_database_table` or an unknown tool, THE SYSTEM SHALL run on the RLS-enforced client with an explicit table/column allowlist and reject unknown tools.
- WHEN `get_stock_context_and_trades` runs, THE SYSTEM SHALL project real `trades`/`decisions` columns and check PostgREST errors.
- WHEN `open_daily_session_leg`, `close_daily_session_leg`, `pop_next_queue_item`, `cleanup_old_market_feelings`, or `cleanup_old_correlation_runs` are invoked by `anon`/`authenticated`, THE SYSTEM SHALL deny execution (`service_role` only, `SET search_path = public`), and `tool_execution_logs` SHALL enforce RLS.
- WHEN `pytest tests/test_alpaca_broker.py` runs with ambient `.env` keys, THE SYSTEM SHALL pass without leaking secrets.
- WHEN an LLM invokes `fetch_daily_newsletter`, THE SYSTEM SHALL dispatch it; `test_tools_consistency.py` SHALL enforce bidirectional dispatch parity.
- WHEN `drain_pending_receipts` retries a non-`trade_id` receipt, THE SYSTEM SHALL count attempts from the raw `client_order_id` and stop at `max_attempts`.
- WHEN `free_llm_proxy` receives `"usage": null`, malformed JSON, or epoch `ratelimit-reset`, THE SYSTEM SHALL handle them without 500s or unbounded cooldowns.
- WHEN `deploy_secondary.sh` runs, THE SYSTEM SHALL build/restart backend/replica services only (not `web-app`), and `prune_backups.sh` SHALL retain monthly backups when `< 12` months exist.
- WHEN `agent_finish_status.py`, `agent_trace_eval.py`, `hotspots.py`, `state_audit.py`, `wiki_lint.py`, `worktree-new.sh`, or `verify.sh` run, THE SYSTEM SHALL obey the unified `READY_TO_SHIP` contract, symlink `.husky/_`, and eliminate false positives.

## Permitted Paths
- `db/migrations/20261213180000_harden_security_definer_rpcs_and_tool_logs.sql`, `docker/archive/{init.sql,deploy_secondary.sh,nginx.web.secondary.conf}`, `scripts/{prune_backups.sh,backup_watch.sh,restore_drill.sh,worktree-new.sh}`, `.github/workflows/wiki-lint.yml`, `apps/engine/**`, `apps/free_llm_proxy/**`, `apps/web/src/{features/chat,shared/auth,routes/renko.tsx,features/portfolios}/**`, `.agents/**`, `.pi/extensions/finish-gate.ts`, `wiki/concepts/state-machines.md`, `package.json`, `biome.json`, `.swp`

## Forbidden Red-Line Paths
- Approved by user ("Go ahead with all fixes") for migration, `verify.sh`, `wiki-lint.yml`, `gate_policies.py`, and `.agents/hooks.json`; do not touch `autoresearch/evaluator.py` or `single_prompt_ratchet.py`.

## Verification Commands
- `ALLOW_REDLINE_EDIT=1 ./.agents/skills/verify/scripts/verify.sh`
