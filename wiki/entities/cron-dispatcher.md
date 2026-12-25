---
tags: [cron, dispatcher, systemd, docker, minipc, github-actions, multi-workflow]
category: entity
---

# Cron Dispatcher

The **Cron Dispatcher** (`apps/engine/scripts/workflow_dispatcher.py`) schedules GitHub Actions workflows from local hosts using `workflow_dispatch`. It replaces the retired Cloudflare Worker dispatcher (apps/cron-dispatcher).

## Architecture: Fedora Primary + MiniPC Fallback

- **Fedora primary (`systemd --user` timers):** `scripts/install-cron-dispatcher-units.sh` installs 5 Mon-Fri `America/New_York` timers (`AccuracySec=10s`, `Persistent=false`) that invoke `python3 -m scripts.workflow_dispatcher --slot <name>`.
- **MiniPC fallback (Docker loop):** The `workflow-dispatcher` service in `docker/archive/docker-compose.secondary.yml` runs the same module with `--loop`, waking every 20 seconds and updating `/tmp/workflow_dispatcher.heartbeat` for its healthcheck (`<= 120s`). It only dispatches inside `[slot + 2m, slot + 12m)` when no run already started in that slot window.

### Scheduled Time to Workflow Mapping

| Slot | ET Time (Mon-Fri) | Workflow File | Inputs | Fallback Window | Downstream Chaining |
|---|---|---|---|---|---|
| `newsletter-open` | 9:17 AM ET | `generate-newsletter.yml` | `{"session": "open"}` | 09:19 to 09:28 ET (refuses `>= 09:29`) | Triggers `daily-predictor.yml` (`daily-predictor`) on completion |
| `ingest-open` | 9:35 AM ET | `ingest.yml` | none | 09:37 to 09:46 ET | None |
| `ingest-midday` | 11:35 AM ET | `ingest.yml` | none | 11:37 to 11:46 ET | None |
| `ingest-close` | 3:30 PM ET | `ingest.yml` | none | 15:32 to 15:41 ET | None |
| `newsletter-close` | 5:00 PM ET | `generate-newsletter.yml` | `{"session": "close"}` | 17:02 to 17:11 ET | Triggers `daily-predictor.yml` (`evaluate-daily-predictions`) on completion |

> [!NOTE]
> All weekly and weekend auto-research tasks (Sunday `sector`, `daily-ar`, and `autoresearch` lanes) remain `workflow_dispatch`-only in GitHub Actions and run via workstation `systemd --user` timers (`scripts/install-predictor-lane-units.sh`).

## Deduplication and Retries

- Before any dispatch, `has_existing_run_in_window()` queries `GET /repos/g-vega-cl/llm-market-bench/actions/workflows/{workflow_file}/runs` and skips dispatch if any run has `created_at` in `[slot - 2m, slot + 12m)`.
- If the runs check fails (HTTP error), dispatch fails closed instead of risking a duplicate trigger.
- In `--loop` mode, `(slot_name, ny_date)` is also tracked in memory.
- Dispatch `POST` retries up to 3 times with linear backoff (`1s * attempt`).

## Token Resolution

- Reads `GITHUB_PAT` from environment (or `apps/engine/.env`).
- In `--slot` mode (Fedora), falls back to `gh auth token` if `GITHUB_PAT` is unset.
- In `--loop` mode (MiniPC), logs a warning once and keeps updating its heartbeat without crash-looping if `GITHUB_PAT` is unset.
- `docker/archive/deploy_secondary.sh` syncs `apps/engine/.env` to MiniPC with `0600` permissions.

## Operations

- Install Fedora timers: `./scripts/install-cron-dispatcher-units.sh` (pass `--no-enable` to render unit files without enabling).
- Deploy MiniPC fallback: `./docker/archive/deploy_secondary.sh cv-minipc@minipc`.
- Dry-run a single slot: `cd apps/engine && ./.venv/bin/python3 -m scripts.workflow_dispatcher --slot newsletter-open --dry-run`.
- Legacy cleanup: delete the old `market-bench-cron-dispatcher` worker in the Cloudflare dashboard or via wrangler once local timers are active.

## Related

- [[concepts/hybrid-database-archival]] — Local storage and Cloudflare Tunnel routing
- [[entities/daily-market-predictor]] — predictions and evaluation workflow
- [[concepts/ingestion]] — ingest workflow and timing
- [[entities/pipeline]] — full pipeline overview
- [[concepts/execution]] — execution phase
- [[entities/web-app]] — dashboard
