# Local Cron Dispatcher

## Goal
Replace `apps/cron-dispatcher` (Cloudflare Worker) with Fedora `systemd --user` timers (primary) and an idempotent MiniPC Docker fallback loop (`workflow-dispatcher`).

## Permitted Paths
- `specs/local-cron-dispatcher/SPEC.md`
- `apps/engine/scripts/workflow_dispatcher.py`
- `apps/engine/tests/test_workflow_dispatcher.py`
- `apps/engine/tests/test_workflow_schedule.py`
- `scripts/install-cron-dispatcher-units.sh`
- `docker/archive/docker-compose.secondary.yml`
- `docker/archive/deploy_secondary.sh`
- `apps/cron-dispatcher/` (delete)
- `pnpm-lock.yaml` (sync workspace removal)
- `wiki/entities/cron-dispatcher.md`
- `wiki/entities/local-predictor-lane.md`
- `wiki/entities/macro-tracker.md`
- `wiki/index.md`

## Design
- **Shared module:** `apps/engine/scripts/workflow_dispatcher.py` runs on both Fedora (`apps/engine/.venv/bin/python3`) and MiniPC (`Dockerfile.trader`, `python3 -m scripts.workflow_dispatcher --loop`). Uses stdlib `zoneinfo` (`America/New_York`), `httpx`, and `dotenv`.
- **Slots (Mon-Fri ET):**
  - `newsletter-open` `09:17` -> `generate-newsletter.yml` `inputs={"session": "open"}` (fallback refuses dispatch at `>= 09:29` ET).
  - `ingest-open` `09:35` -> `ingest.yml`
  - `ingest-midday` `11:35` -> `ingest.yml`
  - `ingest-close` `15:30` -> `ingest.yml`
  - `newsletter-close` `17:00` -> `generate-newsletter.yml` `inputs={"session": "close"}`
- **Dedup:** Before dispatching any slot, query `GET /repos/{owner}/{repo}/actions/workflows/{file}/runs?created=>={window_start_iso}&per_page=10`. Skip dispatch if any run exists with `created_at` in `[slot - 2m, slot + 12m)` (or inside `[slot_start, now]` for `--slot`). Also track `(slot_name, ny_date)` in-memory in `--loop` mode.
- **Fallback window:** `--loop` wakes every `20s`, writes `/tmp/workflow_dispatcher.heartbeat`, and evaluates slots in `[slot + 2m, slot + 12m)`. `newsletter-open` is capped at `< 09:29` ET (i.e. `[09:19, 09:29)`).
- **Token resolution:** `GITHUB_PAT` env (or `apps/engine/.env`). In `--slot` mode, falls back to `gh auth token` CLI if `GITHUB_PAT` is unset. In `--loop` mode, logs a warning once and sleeps without crash-looping if `GITHUB_PAT` is unset.
- **Fedora units:** `scripts/install-cron-dispatcher-units.sh` installs 5 `systemd --user` timers (`OnCalendar=Mon..Fri *-*-* HH:MM:00 America/New_York`, `AccuracySec=10s`, `Persistent=false`). Supports `--no-enable` and `TARGET_REPO_ROOT`.
- **MiniPC fallback:** `workflow-dispatcher` service in `docker/archive/docker-compose.secondary.yml` (`Dockerfile.trader`, `128M` memory limit, heartbeat healthcheck `<= 120s`, `env_file: ../../apps/engine/.env`). Added to `BUILD_SERVICES`, `UP_SERVICES`, and health probe in `docker/archive/deploy_secondary.sh`.

## Invariants
- Zero duplicate workflow dispatches per ET slot (DST-safe via `ZoneInfo("America/New_York")`).
- `.github/workflows/ingest.yml` and `.github/workflows/generate-newsletter.yml` stay `workflow_dispatch`.
- No secrets committed; never log `GITHUB_PAT`.
- Unit tests are hermetic (`< 100ms`, zero sockets/DNS/sleep).
- No backticked deleted paths in `wiki/`.

## Done When
- `pytest tests/test_workflow_dispatcher.py tests/test_workflow_schedule.py tests/test_docker_archive_secrets.py` passes.
- `ruff check` and `ruff format --check` pass on touched Python files.
- `wiki_lint.py` passes.
- `verify.sh --engine` passes and 1 fresh cold reviewer returns zero blocking findings.
