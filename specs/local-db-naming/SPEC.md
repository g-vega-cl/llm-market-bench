# Local DB Naming Cleanup

## Objective
Remove `supabase` naming for the self-hosted local Postgres/PostgREST database across migrations, types, env vars, engine Python, web TypeScript, workflows, guardrails, and active docs so only Supabase Cloud Auth (`SUPABASE_AUTH_*`) and the external Knowledge DB (`MISC_SUPABASE_*`) keep the Supabase name.

## Context (QMD Wiki)
- `[[concepts/hybrid-database-archival]]`, `[[concepts/auth-db-client-separation]]`, `[[entities/database]]`

## Simplest Acceptable Version
Move `supabase/{migrations,tests,TYPE_GENERATION.md}` to `db/`, delete stale CLI artifacts, rename `supabase-types.ts` to `database-types.ts`, standardize on `ARCHIVE_DB_*` (with a temporary env-var bridge in engine `core/config.py` and `.github/workflows/*.yml`), rename all `get_supabase_client` / `SUPABASE_*` local-DB symbols in `apps/engine/`, `tests/`, and `apps/web/src/`, and enforce the boundary with a fast regression test.

## Non-goals
- Renaming `market_bench_archive`, `docker/archive/`, or `benchify-archive-db.clvg.uk`.
- Swapping `supabase-py` / `@supabase/supabase-js` or rotating JWT `iss: "supabase"`.
- Touching `SUPABASE_AUTH_*`, `MISC_SUPABASE_*`, `specs/`, `raw/`, or `wiki/concepts/supabase-grant-convention.md`.

## Acceptance Criteria
- WHEN any engine or test module connects to the archive DB, THE SYSTEM SHALL use `get_db_client` / `get_async_db_client` / `ARCHIVE_DB_*` (falling back to `SUPABASE_PROJECT_URL` / `SUPABASE_SERVICE_ROLE_KEY` with a deprecation warning only at the env boundary).
- WHEN `apps/web/src/lib/db.ts` or `auth.ts` loads credentials, THE SYSTEM SHALL ignore generic `SUPABASE_URL`, `SUPABASE_ANON_KEY`, and `SUPABASE_SERVICE_ROLE_KEY`.
- WHEN migrations or SQL contract tests run, THE SYSTEM SHALL resolve them from `db/migrations/` and `db/tests/` with `supabase/config.toml` and `supabase/.temp/` removed.
- WHEN `apps/engine/tests/test_no_local_supabase_drift.py` runs, THE SYSTEM SHALL fail if any file outside the transport boundary imports `supabase` or uses `get_supabase_client` / `SUPABASE_PROJECT_URL`.

## Permitted Paths
- `db/**`, `packages/database/**`, `apps/engine/**`, `apps/web/**`, `tests/**`, `scripts/**`, `docker/archive/**`, `.github/workflows/**`, `.husky/pre-commit`, `.agents/skills/**`, `AGENTS.md`, `README.md`, `wiki/**`, `specs/local-db-naming/**`

## Approved Red-Line Paths
- `apps/engine/gate_policies.py`, `.husky/pre-commit`, `.agents/skills/verify/scripts/verify.sh`, `.github/workflows/*.yml`

## Verification Commands
- `cd apps/engine && ./.venv/bin/python3 -m pytest -n 4 --cov=. --cov-config=.coveragerc`
- `./apps/engine/.venv/bin/ruff check apps/engine/ && ./apps/engine/.venv/bin/ruff format --check apps/engine/`
- `pnpm biome check && pnpm --filter web typecheck && pnpm build:web`
- `cd apps/web && pnpm test --maxWorkers=4 --coverage`
- `./.agents/skills/verify/scripts/verify.sh`
