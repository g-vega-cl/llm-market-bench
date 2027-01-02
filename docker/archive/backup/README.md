# Backup machinery

One nightly `pg_dump` of `market_bench_archive`, encrypted, on the 4 TB external drive. Nothing here
talks to a cloud service, and nothing here is a scheduled GitHub workflow.

## What runs

| Timer | When | Script | What it does |
|---|---|---|---|
| `backup-dump.timer` | 00:00 daily | `scripts/backup_dump.sh` | `pg_dump -Fc -Z0 \| zstd -19 \| gpg` into `/mnt/docker-data/backups/market_bench_archive/` |
| `backup-watch.timer` | 09:00 daily | `scripts/backup_watch.sh` | Alerts when the newest dump is >26 h old, hash-mismatched, or the drill is >8 days old |
| `backup-drill.timer` | Sunday 04:00 | `scripts/restore_drill.sh --latest` | Restores the newest dump into a throwaway PG 15 cluster and asserts object counts + recency |

Install with `docker/archive/backup/install_units.sh --enable`. The units run from the **main
checkout**, not a worktree, and as `systemd --user` (no root).

## Files on the drive

```
/mnt/docker-data/backups/market_bench_archive/
  market_bench_archive-YYYYMMDDTHHMMSSZ.dump.zst.gpg   # the dumps
  seed-20261201.sql.gz                                # the last pre-scheme manual dump
  state.json                                           # last run: status, bytes, sha256, key id
  drill.json                                           # last drill: status, counts, ages
  history.tsv                                          # timestamp + bytes, used for the size band
  history.sha                                          # object + sha256
```

Retention: 30 daily + 12 monthly (`scripts/prune_backups.sh`), newest never removed. **Not yet
scheduled** — pruning stays manual until three clean nights have been verified, then a `backup-prune`
timer enables it and the seed dump is deleted.

## Run any of it by hand

```bash
scripts/backup_dump.sh --dry-run      # dump, verify, print the target name, publish nothing
scripts/backup_dump.sh                # the real thing (~1 minute)
scripts/backup_watch.sh               # exits 1 and messages if anything is stale
scripts/restore_drill.sh --latest     # ~6 minutes; needs docker
scripts/prune_backups.sh --dry-run    # lists what would go
```

## Restore by hand (the emergency path)

```bash
DUMP=/mnt/docker-data/backups/market_bench_archive/market_bench_archive-<stamp>.dump.zst.gpg
gpg --decrypt "$DUMP" | zstd -d | docker exec -i <postgres-container> pg_restore -U postgres -d <db>
```

Restore into an **empty** database. `pg_restore` into a populated one produces a partial, confusing
mix. Create the roles `anon`, `authenticated` and `service_role` first, or every grant and policy in
the dump is skipped and the restored database comes up unprotected while looking complete.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | ok |
| 10 | verification failed (not a gpg stream, size outside band, read-back hash mismatch) |
| 11 | dump pipeline failed (empty output, `pg_dump` error, broken pipe) |
| 12 | no public key for `backup@recovery` in the keyring |
| 13 | target not mounted, or backup directory missing |
| 14 | less than 5 GiB free on the target |
| 20–22 | drill: cluster never ready / restore errors / assertion failed |

## Setup, once

1. `sudo mkdir -p /mnt/docker-data/backups/market_bench_archive && sudo chown -R "$USER":"$USER" /mnt/docker-data/backups`
2. `gpg --quick-generate-key 'backup@recovery' ed25519 cert never` then
   `gpg --quick-add-key <fpr> cv25519 encr never` — no passphrase, because the job is unattended and a
   passphrase stored next to the key is not a passphrase.
3. `docker/archive/backup/install_units.sh --enable`

## Why it is built this way

- **The mount is asserted with `findmnt`.** Without it, an unmounted drive would let the dump land on
  the internal SSD and look successful.
- **`set -euo pipefail`.** `false | gzip > f.gz` exits 0 and leaves a 20-byte file; the old workflow
  did exactly that with a placeholder string.
- **Read-back hash.** A drive that fails mid-write produces a file of the right name and the wrong
  bytes.
- **Object counts in the drill, not row counts.** A restore into a cluster without the three roles
  loses 46 of 119 policies (2026-12-06 measurement; 127 in the 2026-12-11 baseline) while every row arrives.
- **Recency from the data.** A dump of a frozen standby passes every structural check.
