# Ops Security, Free LLM Proxy, Backup Drills, Watchdogs, and Workflow Fixes

## Objective
Fix all verified P0 and P1 security, deploy, backup/restore, watchdog, workflow, and `free_llm_proxy` reliability defects from the 2026-12-20 audit.

## Simplest Acceptable Version
Lock down `.env` file permissions (`chmod 600` + `--chmod=F600` in `deploy_secondary.sh`), exclude `*.db` from deploy rsync, add real `mtm-loop` heartbeat healthcheck and `live-spy-trader` health probe in Compose/deploy, fix `restore_drill.sh` (`ON_ERROR_STOP=1`, case-insensitive grep, `write_drill fail` on all exits), `verify_restore.py` table GRANT check, `backup_dump.sh` temp-file cleanup, `backup_watch.sh` corrupt-JSON alert, `trade_watch.py` (containers, `nullslast`, `grep -c`, stderr, SSH `checked_at`, `gaierror`/`Errno 101`, consecutive weather), `predictor_lane_watch.py` (`ActiveState`, `parse_ts` guard, post-reboot guard), `free_llm_proxy` (bare paid bypass, `grok-plan` tombstone, 401 rate-limit/async logging, SSE empty `[DONE]`, 4xx breaker scope, `discovery.py` logging, honest `thinking_effort` logging), and workflow timeouts/duplicates/shell-interpolation hygiene.

## Non-goals
- Do not touch `apps/engine/execution/`, `apps/engine/trading/`, `apps/engine/tasks/`, `apps/web/`, `.agents/`, `wiki/`, or live MiniPC deployment.
- Do not dump, print, or read `.env` file contents.

## Acceptance Criteria
- WHEN `deploy_secondary.sh` runs, THE SYSTEM SHALL enforce `F600` on synced env files, exclude `*.db`, and fail if `live-spy-trader` or `mtm-loop` fails its health probe (heartbeat `/tmp/mtm_loop.heartbeat`).
- WHEN `restore_drill.sh` runs a `.sql.gz` seed restore or hits any failure path, THE SYSTEM SHALL stop on SQL error (`ON_ERROR_STOP=1`), match case-insensitive `error:`, and record `drill.json: fail`.
- WHEN `verify_restore.py`, `backup_dump.sh`, `backup_watch.sh`, `trade_watch.py`, and `predictor_lane_watch.py` run failure injections, THE SYSTEM SHALL alert/fail closed cleanly without silent drops or leaked temp files.
- WHEN `free_llm_proxy` receives bare paid-provider ids, bare/prefixed `grok-plan`, invalid Bearer floods, empty SSE `[DONE]`, or caller `400/413/422`, THE SYSTEM SHALL fail closed/over without bypassing plan ordering, stalling the loop, or tripping global cooldowns.
- WHEN GitHub workflows are linted/checked, manual predictor dispatches SHALL allow >15m, `daily-predictor.yml` SHALL drop duplicate `audit-portfolios`, and `${{ inputs.* }}` SHALL pass through `env:`.

## Permitted Paths
- `specs/ops-security-proxy-and-watchdogs/SPEC.md`
- `apps/free_llm_proxy/**`
- `docker/archive/{deploy_secondary.sh,docker-compose.secondary.yml,nginx.secondary.conf}`
- `scripts/{restore_drill.sh,verify_restore.py,backup_dump.sh,backup_watch.sh,predictor_lane_watch.py}`
- `apps/engine/scripts/trade_watch.py`
- `apps/engine/tests/{test_trade_watch.py,test_predictor_lane_watch.py,test_backup_*.py}`
- `.github/workflows/{sector-predictions.yml,autoresearch.yml,daily-predictor.yml,calendar.yml,lighthouse.yml,smid-compounder.yml,future-forces.yml,frontier-tech.yml,wiki-lint.yml}`
- `specs/backup-and-recovery/SPEC.md` (count sync only)

## Forbidden Red-Line Paths
- Approved by user ("Spec and execute all of them") for scoped workflow timeout/dup/injection fixes in `.github/workflows/*`. Do not touch `db/migrations/*` or `apps/engine/autoresearch/evaluator.py`.

## Verification Commands
- `cd apps/free_llm_proxy && ../engine/.venv/bin/python3 -m pytest -q`
- `cd apps/engine && ./.venv/bin/python3 -m pytest tests/test_backup_*.py tests/test_trade_watch.py tests/test_predictor_lane_watch.py -q`
- `bash -n docker/archive/deploy_secondary.sh scripts/restore_drill.sh scripts/backup_dump.sh scripts/backup_watch.sh`
