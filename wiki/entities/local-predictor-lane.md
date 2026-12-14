---
tags: [engine, scheduling, operations, predictions]
category: entity
---

# Local Predictor Lane

The three weekly predictor jobs run on this workstation's systemd user timers instead of GitHub's `schedule:` trigger, which drifted up to ten hours late: the Sunday 2026-12-13 slot fired on Monday 2026-12-14 at 04:16 ET, and every `sector-trade.yml` run since Nov 16 landed 5-14 hours past its cron minute.

## Units

| lane | timer | runs |
| --- | --- | --- |
| `sector` | Sun 19:00 ET | `tasks/evaluate_predictions.py` → `tasks/predictor_autoresearch.py` → `tasks/sector_predictor.py` |
| `daily-ar` | Sun 19:30 ET | `main.py daily-autoresearch` → `main.py stock-picker-autoresearch` |
| `autoresearch` | Sun 20:00 ET | `main.py autoresearch` → `python -m marketing.cli --event weekly_digest` |

`scripts/install-predictor-lane-units.sh` writes `~/.config/systemd/user/llm-bench-predictor-*.{service,timer}` pointing at the main checkout and enables the timers. `Persistent=true` re-runs a slot missed while the host was down; `TimeoutStartSec=5400` covers a whole lane (the runner caps each step at 2100 s), replacing the 15-minute GitHub job cap that killed the MiniMax generation step.

## Runner and receipt

`scripts/predictor_lane_runner.py --lane <lane>` loads `apps/engine/.env` (or the main checkout's copy when run from a worktree), forces `ARCHIVE_DB_URL=http://127.0.0.1:3001` so writes go to the local PostgREST instead of the Cloudflare tunnel, waits up to 60 s for that PostgREST after a boot catch-up, and runs each step as its own subprocess. A file lock serialises the three lanes, because `Persistent=true` can start all of them at once.

Each lane writes `~/.hermes/state/predictor_lane_<lane>.json` twice: a `running` receipt before the first step — so a kill at the systemd cap still leaves evidence — and a final one with `status`, per-step exit codes and elapsed seconds, the DB URL, and for the sector lane the newest `prediction_date` row count. `--dry-run` prints the plan without executing.

## Watchdog

`scripts/predictor_lane_watch.py` is a script-only Hermes cron job (Monday 07:30 ET) that stays silent while healthy. It reports: a cycle older than 3 days or short of 4 models × 4 timeframes, any prediction still `pending` past its target date, a lane timer that is not `enabled`, a lane receipt missing / failed / `running` for over 2 hours / older than 48 hours (shorter than the weekly cadence, so one missed Sunday speaks on the Monday), a sector receipt claiming fewer than 16 rows, and a `fred_series_cache` older than 5 days — the keyless macro fallback freezes once no keyed lane refreshes it.

## GitHub side

`sector-predictions.yml`, `daily-predictor.yml` and `autoresearch.yml` keep `workflow_dispatch` only; `apps/engine/tests/test_workflow_schedule.py` asserts they carry no schedule trigger so the work cannot run twice. The weekday daily predictor still arrives via the [[entities/cron-dispatcher]] newsletter chain.

## Rollback

`systemctl --user disable --now llm-bench-predictor-{sector,daily-ar,autoresearch}.timer`, then revert the workflow change — the GitHub crons return exactly as they were.

## Related

- [[entities/sector-predictor-arena]]
- [[entities/daily-market-predictor]]
- [[entities/cron-dispatcher]]
