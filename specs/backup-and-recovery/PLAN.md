# Implementation Plan — Daily Encrypted Backup

Derived from `specs/backup-and-recovery/SPEC.md` (v4). This is the execution order, not a second design:
the SPEC holds the decisions, this file holds the sequence and the proof for each step.

**Definition of done:** three consecutive nights with an object on the drive, one drill that restored and
verified it, a 09:00 check that stayed silent, a failure path that alerted, pruning proven against
synthetic files, and `db-backup.yml` gone.

## Owner steps (nothing else is blocked on them except phase 2)

1. `sudo mkdir -p /mnt/docker-data/backups/market_bench_archive && sudo chown -R cv:cv /mnt/docker-data/backups`
2. Create the alerting credential once: a Telegram bot in BotFather, then
   `install -m 600 -D /dev/null ~/.config/benchify/ops.env` holding `TELEGRAM_OPS_BOT_TOKEN` and
   `TELEGRAM_OPS_CHAT_ID` for the operator's DM. It is **not** the trade feed's `TELEGRAM_TRADE_*`: that chat
   is public, and a dump line there reads as a product event. The file lives outside the repo so the edge
   deploy never rsyncs it to the MiniPC; each worker unit may set `OPS_ENV_FILE` to point elsewhere.

## Phase 0 — skeleton and key (no product code)

Files: none in the repo yet.
- Generate `backup@recovery` in `~/.gnupg`, encryption-only, no passphrase, `never` expiry: the nightly
  job and the drill both need it unattended, and the only passphrase in the design is on the kit archive.
- `chmod 700 ~/.gnupg`; record the key ID in a variable used by every script.

Proof: `echo test | gpg -e -r backup@recovery | gpg -d` prints `test`; `gpg --list-keys` shows one key.

## Phase 1 — the dump, run by hand

Files: `scripts/backup_dump.sh`, `scripts/lib/backup_common.sh` (owns `notify()`).
- `set -euo pipefail`; `findmnt -M /mnt/docker-data` or exit 13; target dir must exist on that mount.
- `docker exec -u postgres market-bench-archive-db pg_dump -Fc -Z0 market_bench_archive | zstd -19 -T0 |
  gpg --batch --no-tty --trust-model always -e -r backup@recovery > "$tmp"`, then `mv` into the final name.
- Trap removes `$tmp` on any exit. Three attempts, 5/15 s between them.
- After the rename: read back, sha256, compare to the written hash; exactly one encryption recipient
  matching the expected key id; the plaintext starts with `PGDMP`; size within 0.8–1.5× the 7-day median
  (a missing baseline with objects present is itself a failure); write `state.json`
  (`status, bytes, sha256, started_at, finished_at, key_id, pg_version`).

Proof: `./scripts/backup_dump.sh` → one file ~173 MB, exit 0, `state.json` written. Then the negative
paths, which are the ones that matter:
`DUMP_CMD=true ./scripts/backup_dump.sh` (empty dump → exit 10, no object),
`DUMP_CMD="printf 'not a dump'" ./scripts/backup_dump.sh` (no PGDMP header → exit 10),
`MOUNT_CHECK_CMD=false ./scripts/backup_dump.sh` (→ exit 13 before opening a file). Expected wall time
~1 min.

## Phase 2 — the timer at 00:00

Files: `~/.config/systemd/user/backup-dump.{service,timer}`.
- `OnCalendar=*-*-* 00:00:00`, `Persistent=true`, `RandomizedDelaySec=60`, `RequiresMountsFor=/mnt/docker-data`.
- Move `llm-bench-proxy-db.timer` from 00:01 to 00:20 (it currently fires inside the dump window).

Proof: `systemctl --user daemon-reload && systemctl --user enable --now backup-dump.timer`;
`systemctl --user list-timers backup-*` shows the next elapse; one manual `start` succeeds through the unit,
not just the script.

## Phase 3 — the alarm

Files: `scripts/backup_watch.sh`, `~/.config/systemd/user/backup-watch.{service,timer}` (09:00 daily).
- Read `state.json`; alert when: newest object >26 h, sha256 mismatch, drill >8 days, drill failed, or the
  file is missing while the state says ok.
- Dedupe to one message per 6 h per condition (a small `~/.local/state/backup-alerts.json`).
- Success path already sends one line from phase 1; failure sends the reason (`mount`, `pg_dump`, `gpg`,
  `hash`, `size`).

Proof: `./scripts/backup_watch.sh --stamp-hours-ago 30 --dry-run` prints the alert body and exits 1;
`--stamp-hours-ago 6` exits 0 silently. Then one real Telegram message received.

## Phase 4 — the drill

Files: `scripts/restore_drill.sh`, `~/.config/systemd/user/backup-drill.{service,timer}` (Sun 04:00).
- Decrypt the newest object; `docker run --rm` a `pgvector` image pinned to the same digest as production
  (`ankane/pgvector:latest` = PG 15.4 today), create `anon`, `authenticated`, `service_role` first.
- `pg_restore` must print no `error:` and no `errors ignored on restore`.
- Assert at least 82 tables / 6 views / 274 indexes / 127 policies / 3 triggers / 76 RLS tables / 4 extensions /
  94 functions (baseline measured 2026-12-11; a restore may exceed it after a migration, never fall below),
  and `max(trades.executed_at)`, `max(price_history.fetched_at)` within 7 days of the dump.
- Write `drill.json` beside `state.json` and send one Telegram line (pass/fail with the failing assertion).

Proof: `./scripts/restore_drill.sh --latest` → all assertions pass, container removed, `drill.json` written.
Negative proof: run it against the Dec 1 seed and expect the **policy count** assertion to fail at 114.

## Phase 5 — retention

Files: `scripts/prune_backups.sh`.
- Keep 30 dailies + 12 monthlies; never the newest object; never the seed until three verified nights;
  never prune when the newest object failed verification.
- `--dry-run` lists what would go.

Proof: create 45 zero-byte fixtures with plausible names, `--dry-run` then real run, assert the newest and
exactly 30+12 remain. Unit test covers the boundary.

## Phase 6 — remove the lie, seed the drive

Files: `.github/workflows/db-backup.yml` (delete), `.scratch/backups/…` (copy).
- Delete the workflow; the test that greps for a placeholder branch goes green by its absence.
- `cp` the Dec 1 dump to the drive as `seed-20261201.sql.gz`; keep it until phase 7 passes.

Proof: `gh workflow list` no longer shows *Database Backup*; the file exists on the drive.

## Phase 7 — soak

Three consecutive nights, no manual intervention. Each morning check: new object, `state.json` ok, 09:00
check silent, and on the fourth day one drill passes against a real recent dump.

Only then enable pruning on the timer and delete the seed.

## Test matrix (red first)

| Test | Green after |
|---|---|
| `test_backup_workflow.py::test_no_workflow_uploads_an_artifact_that_is_not_a_dump` | phase 6 |
| `test_backup_workflow.py::test_no_placeholder_branch` | phase 6 |
| `test_backup_script.py::test_partial_dump_fails_closed` | phase 1 |
| `test_backup_script.py::test_missing_mount_fails_closed` | phase 1 |
| `test_backup_drill.py::test_restore_asserts_objects_not_rows` | phase 4 |
| `test_backup_drill.py::test_stale_data_fails_the_drill` | phase 4 |
| `test_backup_script.py::test_stray_encrypt_to_does_not_widen_recipients` | phase 1 |
| `test_backup_watchdog.py::test_stale_stamp_alerts_once` | phase 3 |
| `test_operator_docs.py::*` (3 tests) | Part B, not this plan |
| `test_recovery_kit.py::*` | Part B |
| `test_contact.py::*`, `test_rto.py::*` | Part B/C |

Write the five backup tests **before** their phase and watch each fail for the stated reason; a test that
passes on today's tree is worthless (three of the v1 tests did).

## Failure modes this order is built to expose

- **Mount missing** → dump lands on the internal SSD. Phase 1 exits 13 before opening a file.
- **Silent partial stream** → `pipefail` plus trap; the object never appears under its final name.
- **Drive dying mid-write** → read-back hash differs; run fails and alerts.
- **Dump of a frozen database** → drill's recency assertion, not row counts.
- **Restore that loses RLS** → policy count, not row counts (46 of 119 vanish on a bare cluster).
- **Job silently stops** → 09:00 staleness check; silence from the nightly line is itself visible.

## Rollback

`systemctl --user disable --now backup-dump.timer backup-watch.timer backup-drill.timer`; restore the proxy
timer to 00:01; `git checkout` the deleted workflow; leave objects on the drive (inert) or `rm -rf` the
directory. No application data is touched at any phase.

## Out of scope here

Part B (wiki runbook, kits, redaction test, expiry watch) and Part C (email receipt) — separate branch,
started after phase 7.
