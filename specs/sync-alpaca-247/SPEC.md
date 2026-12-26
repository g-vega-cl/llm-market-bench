# 24/7 Alpaca order-status sync

## Goal

Keep `order_attestations` and `trades.alpaca_status` current for the 24/7 live BTC
traders, whose Alpaca GTC crypto receipts fill outside the equity session.

## Done when

- `llm-bench-sync-alpaca.timer` fires every 15 minutes, every day, in America/New_York.
- A filled Alpaca order is stamped `FILLED` in the archive DB within one timer tick.
- The predictor watchdog alerts when the sync's last successful run is over 90 minutes
  old at any hour or weekday.

## Invariants

- Installer remains the single source of truth for both systemd units.
- `llm-bench-sync-alpaca.service` stays a `oneshot` with `flock`, `Persistent=true`,
  and no `[Install]` section.
- GitHub `sync-alpaca.yml` stays `workflow_dispatch` only; no duplicated cron.
- `OnCalendar` must parse with `systemd-analyze calendar`.

## Not doing

- No schema or migration changes, no historical backfill, no GitHub cron restoration.
- No polling interval change (stays 15 minutes) and no changes to order submission.
- No `.github/workflows/*` edits in this branch (Red-Line); the stale schedule comment in
  `sync-alpaca.yml` stays as-is until a separately approved redline edit.

## Permitted Paths

- `scripts/install-sync-alpaca-units.sh`
- `scripts/predictor_lane_watch.py`
- `apps/engine/tests/test_sync_orders.py`
- `apps/engine/tests/test_predictor_lane_runner.py`
- `apps/engine/tests/test_predictor_lane_watch.py`
- `wiki/concepts/alpaca-order-sync.md`
- `wiki/entities/alpaca-audit.md`
- `wiki/entities/local-predictor-lane.md`
- `wiki/entities/triage-inbox.md`
- `specs/sync-alpaca-247/SPEC.md`

## Verification Commands

- `cd apps/engine && ./.venv/bin/python3 -m pytest -n 4 -q tests/test_sync_orders.py tests/test_predictor_lane_runner.py`
- `cd apps/engine && ./.venv/bin/python3 -m ruff check scripts/ predictor_lane_watch.py 2>/dev/null || ./.venv/bin/python3 -m ruff check ../scripts/install-sync-alpaca-units.sh tests/test_sync_orders.py tests/test_predictor_lane_runner.py`
- `systemd-analyze calendar '*-*-* *:00/15:00 America/New_York'`
- `bash scripts/install-sync-alpaca-units.sh && systemctl --user list-timers 'llm-bench-sync-alpaca*' --no-pager`
