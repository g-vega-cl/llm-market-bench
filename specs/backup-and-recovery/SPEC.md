> **Status: SUPERSEDED** — historical contract; see newer specs and `wiki/` for current behavior.

# Encrypted Daily Backup & Operator Recovery

> **Owner decision, 2026-12-06 — there is no recovery kit.** Everything below that describes a kit, a
> card, `values.md` or an escrow (B1's kit copy, B5, B6, ideal end state 7–8, red test 12, and every
> acceptance criterion naming a kit) is **historical and void**. The shipped position is: no kit, no key
> escrow, no named successor. The gpg private key exists only in `~/.gnupg` on the workstation, and
> `wiki/entities/operator-runbook.md` says so under *Known gaps*. Everything else stands — the nightly
> dump, the Sunday drill and the 09:00 watchdog are deployed and proven.

Status: implemented — Part A shipped in `74438f05` and `f2c41257`; Part B is where this spec was wrong.
Supersedes v1–v3, which carried a cloud relay, a GitHub cron, a healthchecks.io dependency and a
`backup_runs` table.

## Goal

Two failures are uninsured, and both are insured only in appearance:

1. **There is no backup.** A scheduled workflow named *Database Backup* passes daily and has never
   contacted a database. The live data is one PostgreSQL primary on the workstation, streamed to a
   standby in the same room, with no dump at all and `archive_mode=off`, so no point-in-time history
   either. The only real dump is a single manual one from Dec 1.
2. **Recovery runs through one person's head.** Two hosts, six `.env` files plus one outside the tree,
   one Cloudflare tunnel, one GitHub repo, one Supabase auth project, two Alpaca paper accounts, ten
   cron jobs and 543 MB of Hermes state depend on credentials that exist on one disk and in memory.
   Nothing is written down and no restore has ever been rehearsed.

Success: **there is a verified dump from last night on the big drive, a script proved it restorable last
Sunday, and a stranger can rebuild the machine from the wiki plus a USB.**

## Owner decisions (settled, do not re-open)

- **One target, one time:** every day at **00:00**, encrypt a `pg_dump` of `market_bench_archive` to
  `/mnt/docker-data/backups/market_bench_archive/` on the 4 TB external drive.
- **Database only.** Hermes state, configs and the repo are the kit's job, not this job's.
- **No third-party service.** No healthchecks, no cloud bucket, no second vendor. Everything that
  watches or alerts runs on this machine.
- **Same spindle as the live database is accepted** (see *Accepted risk*).
- **The runbook goes in the project wiki**, obfuscated; live values live in the kit.
- **The backup key lives on this machine** (private keyring, mode 700), so the drill is unattended.

## Ideal end state

1. At 00:05 there is a new `market_bench_archive-<UTC>.dump.zst.gpg` on the external drive, and a
   Telegram line says so with its size — silence is the alarm.
2. The dump fails closed: no mount, no Postgres, a broken pipe, a partial stream or a short file means no
   object, a non-zero exit, and a Telegram message naming which of those happened.
3. Sunday 04:00, unattended: the newest object is decrypted, restored into a throwaway PG 15.4 cluster,
   and its object counts, RLS policies and data recency all asserted. Failure alerts.
4. 09:00 every day: a staleness check re-reads the drive; if last night's dump is missing, old, or its
   hash no longer matches what was recorded, that is an alert, not a log line.
5. The workflow that used to lie no longer exists.
6. `wiki/entities/operator-runbook.md` rebuilds the machine from bare metal with every live value
   replaced by a placeholder; a test refuses it if a real IP, UUID, email, key ID or home path appears.
7. Two complete kits (USB + sealed card) in two locations, each with a plaintext first page.
8. One named second person knows the kits exist.
9. Domain, TLS and token expiries are watched locally, warning at 60/30/14/7/1 days.
10. Every legal page names an address with a received-message receipt behind it.
11. RTO ≤ 4 h, measured once, recorded in the wiki.

## Accepted risk (priced, not hidden)

The target drive **is** Docker's root: `/dev/sda1` mounted at `/mnt/docker-data`, which is where
`archive_archive_pgdata` lives. So the dump protects against the failures you actually hit — a bad
migration, a dropped table, a wrong `DELETE`, a corrupted row, ransomware encrypting files it can reach —
and protects against **nothing** that kills the disk, the cable or the filesystem, because the source is on
it. A fire takes both. The only media that leaves the house is the monthly USB in the kit, so worst case is
up to ~35 days of loss. If that ever becomes unacceptable the fix is a second drive or a shorter USB
rotation, not a cloud account. Recorded so the trade stays visible; the drive has 3.3 TB free, so space is
not the constraint.

## Verified facts (measured 2026-12-06)

| Fact | Measurement |
|---|---|
| History | 1,077 hand-typed messages across 425 human sessions (telegram+local+cli, injection-filtered); **0** mention backup, restore or disaster recovery; **0** mention runbook or handover |
| Fake backup | `.github/workflows/db-backup.yml` runs daily, 5/5 successes Dec 1–6. Today's artifact is **109 bytes** and decompresses to `Self-hosted archive database backup: persistent volume archive_pgdata at Sun Dec 6 14:10:22 UTC 2026`. It never contacts a database |
| Real dump that exists | `.scratch/backups/market_bench_archive-20261201-120223.sql.gz`, **374 MB**, gzip intact, ends `PostgreSQL database dump complete`, 71 tables / 114 policies — already 4 tables and 5 policies behind production, one disk, never restore-tested |
| Server | **PostgreSQL 15.4**, vector 0.5.1. `wiki/concepts/hybrid-database-archival.md` and `docker/archive/README.md` say 16 — stale |
| Objects | 1217 MB: 82 tables, 6 views, 274 indexes, 127 policies, 3 triggers, 76 RLS tables, 4 extensions, 94 functions (re-measured 2026-12-11; 2026-12-06 was 75/6/257/119/3/69/4/90) |
| Dump cost | Primary: `pg_dump -Fc -Z0` = **32.1 s**, 1,416,142,228 B, 31 MB RSS, zero conflicts. `zstd -19` 95.9 s → **173,190,996 B** (8.2:1). Restore into PG 15.4 + vector 0.5.1 = **21.6 s** |
| Target drive | `/dev/sda1`, 3.6 TB ext4, label "Game Drive PS4", mounted `/mnt/docker-data`, **102 G used / 3.3 T free**; it is Docker's root (`docker info` → `Docker Root Dir: /mnt/docker-data`), root-owned and not writable by `cv` |
| Standby is not dumpable as-is | `hot_standby_feedback=off`, `max_standby_streaming_delay=30000`, `confl_snapshot=2`; a `pg_dump` there failed **2 of 3** times |
| No PITR | `wal_level=replica`, `archive_mode=off`, `archive_command=(disabled)` |
| Workstation | up 1 week 5 days, `Linger=yes`, user timers work; 132 G free on `/home` |
| Midnight collision | `llm-bench-proxy-db.timer` fires at **00:01:32**, inside the dump window |
| Staleness sources | `trades.executed_at`, `price_history.fetched_at` (both `timestamptz`) |
| Repository | **PUBLIC** (`g-vega-cl/llm-market-bench`); `wiki/` is tracked (319 files). The tunnel UUID and `192.168.88.7` are **already** public in `wiki/entities/secondary-minipc-edge.md` and `deploy_web.sh` |
| Secrets | 6 `.env` (gitignored, main checkout only) + 4 `.env.example`; plus `~/.config/benchify/archive.env` outside the tree, which `deploy_web.sh` prefers. No `~/.config/benchify/web.env` |
| Hermes | `state.db` 543 MB; 10 cron jobs (8 enabled) — 3 read `~/.hermes/prompts/`, 2 run `~/.hermes/scripts/`; runtime env `~/.hermes/.env` |
| Cron delivery | 6 of 8 enabled jobs deliver to `origin` — a session that does not survive a rebuild |
| Containers | 7 on the workstation (`proxy-probe` is a hand-run container bind-mounting gitignored `.scratch/providers-64k.json`), 10 on the MiniPC |
| gpg trust | An imported public key fails `--encrypt` with `Unusable public key` unless ownertrust is set or `--trust-model always` |
| Domains | `clvg.uk` 2027-02-25 (Cloudflare registrar + MX + SPF). `benchify.dev` 2027-09-25, **no MX** |
| Legal addresses | `privacy@benchify.dev` and `hello@benchify.dev` pointed at a domain that cannot receive mail; both now read `benchify@clvg.uk` in the worktree |
| Client bundle | `chat-types.ts:58` ships `ALLOWED_CHAT_EMAILS = ['g.vega.cl@gmail.com']` to every browser |

## Part A — the backup

**A1. Dump the primary, from inside its own container.**
`docker exec -u postgres market-bench-archive-db pg_dump -Fc -Z0 market_bench_archive`. Measured 32 s,
zero conflicts, 31 MB RSS. Not the standby: that path aborts on vacuum conflict (2 of 3 attempts) and its
host has no `pg_dump`.

**A2. Timer at 00:00, `backup-dump.timer`, `systemd --user`, `Persistent=true`, `RandomizedDelaySec=60`.**
`RequiresMountsFor=/mnt/docker-data` so a boot without the drive does not silently write to `/`.
`llm-bench-proxy-db.timer` moves from 00:01 to **00:20** to stop overlapping the dump window; both are
host units, no product change.

**A3. Fail closed, with `pipefail`.** `set -euo pipefail`; assert `findmnt -M /mnt/docker-data` and that
the target directory is on it; write to a temp path on the drive; `zstd -19 -T0`; `gpg --batch --no-tty
--trust-model always --encrypt -r backup@recovery`; rename into place only on exit 0. Three attempts with
5/15/45 s backoff; `trap` removes temps. **`pipefail` is load-bearing**: `false | gzip > f.gz` exits 0 and
leaves a 20-byte artifact — the exact defect this replaces.

**A4. Key custody: this machine holds the key, and the key has no passphrase.** One `backup@recovery`
keypair in the operator's own `~/.gnupg` (mode 700); the export of the secret half lives in both kits.
No passphrase: the nightly job and the Sunday drill both run unattended, and a passphrase that has to be
supplied at 00:00 is a passphrase that ends up in a file next to the key anyway. The **only** passphrase
in this design is the one on the kit archive (B6), so a stolen USB is not a data breach. Plainly: anyone
who owns this machine can decrypt its backups — and already has the plaintext database, so that is not
what the encryption is for. It is for the drive that can be removed, the USB that leaves the house, and
the disk that gets thrown away.

**A5. One target, verified after write.** `/mnt/docker-data/backups/market_bench_archive/`. Name:
`market_bench_archive-YYYYMMDDTHHMMSSZ.dump.zst.gpg`. After the rename, read the file back, hash it, and
compare with the hash of the stream written — a write that lands short on a failing drive is the one error
a size check alone misses. No rsync, no cloud, no rclone, no OAuth.

**A6. Retention.** 30 daily + 12 monthly (1st) = 42 objects × 173 MB ≈ **7.3 GB** on a drive with 3.3 TB
free. Prune oldest-first, keep the newest object unconditionally, never prune while the newest object
failed verification. If pruning ever wants to delete the object from last night, that is a bug, not a
tuning choice.

**A7. Verification, two tiers.** *Per run:* `pg_dump` exit 0; `gpg --list-packets` shows exactly one
recipient equal to the expected key ID; size within 0.8–1.5× the trailing 7-day median; read-back hash
matches. *Weekly, Sunday 04:00, unattended:* decrypt the newest object, restore into a throwaway
`pgvector` container pinned to **PG 15.4**, and assert:
- `anon`, `authenticated`, `service_role` created first, and `pg_restore` finishing with zero `error:`
  lines and no `errors ignored on restore`. A bare cluster loses **46 of 119 policies** (2026-12-06
  measurement; 127 policies in the 2026-12-11 baseline below) and 197 grants while every row count matches.
- object counts against the recorded baseline: 82 / 6 / 274 / 127 / 3 / 76 / 4 / 94 (measured 2026-12-11).
  A restore that falls below any class fails; a dump taken after a migration that added objects passes.
- recency: `max(trades.executed_at)` and `max(price_history.fetched_at)` within 7 days of the dump's
  timestamp — a dump of a frozen standby passes every other check.

**A8. The watchdog is this machine, and silence is the alarm.** On success the dump sends one Telegram
line (object name and size); on failure it sends the failure and the reason. A second timer at **09:00**
re-reads the drive, and alerts if the newest object is older than 26 h, its hash differs from `state.json`,
the weekly drill is older than 8 days or reported failure. Deduped to one message per 6 h. Alerts go to the
ops bot and chat (`TELEGRAM_OPS_BOT_TOKEN` / `TELEGRAM_OPS_CHAT_ID` in `~/.config/benchify/ops.env`, read by
`OPS_ENV_FILE`), never the trade-feed credentials: dump sizes, timestamps and failure reasons in the public
feed read as product events. `scripts/lib/backup_common.sh::notify()` has no fallback to
`TELEGRAM_TRADE_*` — absent ops credentials log a dropped message and return non-zero, so the watchdog does
not stamp a dedupe window over an alert that never left — and it records the provider `message_id`, the only
handle that can delete a misrouted post. It cannot fire when the machine or the drive is dead — that is the
accepted risk, stated once, not hidden in a log.

**A9. Delete the lying workflow.** `.github/workflows/db-backup.yml` is removed, not repaired. No workflow
may create or upload an artifact without a database behind it, enforced by checking the artifact's `PGDMP`
header — not the step's name, because a name-matching rule passes today (the literal `pg_dump` survives in
the never-taken Supabase branch).

**A10. No database writes.** The heartbeat is `state.json` on the drive plus the Telegram line; recency is
asserted against the restored data, not a canary table. That avoids the migration, the anon-writable table
(`pg_default_acl` hands every new table to `anon`) and the view `security_invoker` trap.

**A11. Seed, then forget.** Move the Dec 1 dump onto the drive as `seed-20261201.sql.gz` before the first
run; keep it until three consecutive nightly dumps have verified, then let retention take it. It is the
only full copy that exists today.

## Part B — operator recovery

**B1. The runbook is a wiki page, obfuscated, plus a real copy in the kits.**
`wiki/entities/operator-runbook.md`, in the order you need it: bootstrap the machine from bare metal
(image + version, user/sudo, docker + compose, `usermod -aG docker`, `enable-linger`, tailscale,
cloudflared), container/port map, deploy and verify, failover, restore, credential inventory by name and
location, external accounts and their recovery routes, cron fleet, and three checklists (workstation gone /
MiniPC gone / both gone).
Redaction rules, enforced by a test: **no** IPv4 address (public or RFC1918), **no** UUID, **no** email
address, **no** 40-hex key ID, **no** absolute home path, **no** token or password. Placeholders:
`<minipc-host>`, `<tunnel-uuid>`, `<gpg-key-id>`, `<operator-email>`, `<secret-path>`. Live values exist
only in the kit's `values.md`. The page describes *how*; the kit supplies *what*.

**B2. Ingress is a table with placeholders.** `~/.cloudflared/config.yml` admits in its own header that
ingress is dashboard-managed and its local block is stale — it omits `benchify.dev` and
`www.benchify.dev`. The wiki records the hostname→origin **shape** with `<tunnel-uuid>` placeholders and
the note that the dashboard is the source of truth; the kit carries `cert.pem`, the credentials JSON and
the live table.

**B3. Identity roots get named, values in the kit.** One identity account anchors the tailnet and the
personal Drive; one Cloudflare account holds both domains, DNS, the tunnel **and** the registrar; GitHub
recovery routes through the same mailbox. That concentration is written down as a decision, with a note
that losing it loses both domains and the tailnet at once.

**B4. A secrets manifest, not a file count.** A committed table of every secret-bearing path by role —
repo `.env`, the five `apps/*/.env`, `~/.config/benchify/archive.env`, `~/.hermes/.env` — with
`<secret-path>` placeholders in the wiki and real paths in `values.md`. Builder and test both read the
manifest, so neither can pass on an empty checkout: the worktree has zero `.env` files and v2's test would
have passed with an empty inventory.

**B5. The kit holds what the system reads, not what the repo contains:** all `.env` files and
`~/.config/benchify/archive.env`; `docker/archive/*.yml` **and** `init.sql` (it creates the three roles the
dump's grants reference); a `git bundle --all` (147 MB); `~/.hermes/{.env,auth.json,prompts,scripts,
skills,memories,cron/jobs.json,config.yaml}` plus the user units; `~/.ssh/{config,known_hosts}`;
`~/.cloudflared/*`; the wiki runbook; `values.md`; `MANIFEST.sha256`.

**B6. Two complete kits, not one split kit.** v2 put the only ciphertext on one USB and the only key on a
card elsewhere — each half useless alone, one fire from total loss. Now: USB **and** sealed card in
location 1, USB **and** sealed card in location 2. The tarball is `--symmetric` (AES256, scrypt) under a
single passphrase, written on the card. That is the only passphrase in the design — the keypair itself has
none (A4) — and it exists so a stolen USB is not a data breach. Encrypting the container *to* the key
stored inside it would make the kit unopenable; hence symmetric.

**B7. The card opens itself.** Plaintext first page: mount command, exact gpg open command, expected
filenames, key ID, TOTP as `otpauth://` URIs plus base32 fallback, and recovery codes for GitHub,
Cloudflare, registrar and SSH. Nothing says "start at the runbook § If both hosts are gone" — that section
lives inside the thing the card unlocks.

**B8. Refresh is a rule with a date, and drift is a test.** Any change to a secret-bearing file, or any 2FA
re-enrolment, rebuilds the kit within 7 days; the card carries build date and next-refresh-due. A test
hashes live secret paths and diffs them against the kit manifest, so a stale kit fails CI instead of being
discovered during a fire.

**B9. RTO defined, stored where it survives.** t0 = first human aware of the loss; t1 = `benchify.dev` 200
plus the ten largest table counts matching. Hardware, ISP and Supabase-unpause inside; shipping hardware
outside. Recorded in `wiki/entities/operator-runbook.md`, not in the database being restored. Acceptance:
**≤ 4 h, measured once on clean hardware**; a quarterly re-measure that regresses fails.

**B10. One named second person and one escrow location, printed on the card.** v2 deferred this, which left
the bus factor at 1. The attestation is a timestamped transcript from a **non-operator** who may ask the
owner no questions. *The owner still has to supply the name and location — the only item on this list a
session cannot produce.*

**B11. Cron continuity, honestly scoped.** Hermes runs only here, so losing this machine stops 8 jobs and
the alerting with them. The kit restores `jobs.json` plus `prompts/`, `scripts/`, `.env`, `auth.json`; the
restore step rewrites the 6 `deliver: origin` jobs to a durable channel and fires one to prove delivery.

**B12. Expiry watch, local, daily.** `scripts/check_expiries.py` via a `systemd --user` timer: RDAP for
`clvg.uk` and `benchify.dev`, TLS `notAfter` for `benchify.dev`, `benchify-archive-db.clvg.uk`,
`llm.clvg.uk`, plus CI token age. Warns at 60/30/14/7/1 days into Telegram. It cannot fire while the
machine is dead; both domains are at least a year out.

## Part C — email surface

**C1. `benchify@clvg.uk` everywhere.** Applied in the worktree (3 strings). Bump `updated` on the Privacy
Policy and Terms — both say their "Updated" date shows the current version, so changing the contact
without bumping it makes both documents false about themselves.

**C2. Delivery is a gate, not a wish.** Add the Cloudflare Email Routing rule, send from an external
mailbox, and record the received message's ID and date in `docs/contact.md`. Commit only with the receipt.

**C3. The personal Gmail in the bundle is a separate decision.** `ALLOWED_CHAT_EMAILS` ships to every
browser and gates chat-memory writes client-side. Move it server-side or accept it explicitly.

## Acceptance criteria

Part A
- WHEN `backup-dump.timer` fires at 00:00 THE SYSTEM SHALL publish exactly one object matching
  `market_bench_archive-\d{8}T\d{6}Z.dump.zst.gpg` under
  `/mnt/docker-data/backups/market_bench_archive/`, write `state.json` with status, bytes, sha256, dump
  time and key ID, and send one Telegram line
- WHEN `/mnt/docker-data` is not mounted THE SYSTEM SHALL exit non-zero without writing anything to `/`
- WHEN the dump exits non-zero or the stream is partial THE SYSTEM SHALL leave no object, no `status=ok`,
  and alert with the reason
- WHEN the read-back hash differs from the written hash THE SYSTEM SHALL fail and alert
- WHEN an object is published THE SYSTEM SHALL report exactly one encryption recipient equal to the
  expected key ID, and a size within 0.8–1.5× the trailing 7-day median
- WHEN the Sunday drill runs THE SYSTEM SHALL restore the newest object with zero `pg_restore` errors, at
  least the recorded object counts (82/6/274/127/3/76/4/94), and `max(executed_at|fetched_at)` within 7 days of the
  dump timestamp
- WHEN the 09:00 check finds the newest object older than 26 h, hash-mismatched, or the drill older than
  8 days THE SYSTEM SHALL alert in Telegram
- WHEN retention prunes THE SYSTEM SHALL never remove the newest object or the seed before three verified
  nightly runs

Part B
- WHEN `wiki/entities/operator-runbook.md` is scanned THE test SHALL find no IP, UUID, email, key ID,
  home path or token
- WHEN an engineer follows the runbook from a bare VM THE SYSTEM SHALL reach a healthy deploy, with
  timestamps
- WHEN a non-operator opens a kit using only its card THE SYSTEM SHALL produce a working restore, with a
  timestamped transcript and no questions asked of the owner
- WHEN any compose service or manifest secret path changes THE doc/manifest tests SHALL fail until both
  are updated
- WHEN a secret file changes THE kit manifest test SHALL report drift until the kit is rebuilt
- WHEN a domain is 14 days from expiry THE watch SHALL post to Telegram (faked clock, both domains)

Part C
- WHEN `legal-content.ts` is read THE addresses SHALL be `benchify@clvg.uk` and `docs/contact.md` SHALL
  carry a receipt no older than the edit

## Red tests (RED first, with homes)

Under `apps/engine/tests/`, hermetic: no network, no sleeps.

1. `test_backup_workflow.py::test_no_workflow_uploads_an_artifact_that_is_not_a_dump` — an uploaded
   `*backup*` artifact must carry a `PGDMP` header. **Fails today** (the artifact is 109 bytes of text).
2. `test_backup_workflow.py::test_no_placeholder_branch` — no `placeholder artifact`, no `PROJECT_URL`
   branch that skips the dump. **Fails today.**
3. `test_backup_script.py::test_partial_dump_fails_closed` — `false | gzip > f` exits non-zero under the
   script's own `pipefail`. **Fails today** (no script).
4. `test_backup_script.py::test_missing_mount_fails_closed` — with the mount absent, the script exits
   non-zero and creates no file under a plain `/mnt/docker-data` directory on `/`.
5. `test_backup_drill.py::test_restore_asserts_objects_not_rows` — a restore missing roles fails on the
   policy count (46 of 119), not passes on rows.
6. `test_backup_drill.py::test_stale_data_fails_the_drill` — a restored dump whose newest `executed_at` is
   30 days old fails.
7. `test_backup_script.py::test_stray_encrypt_to_does_not_widen_recipients` — one recipient, matching key
   id, asserted through the script (the gpg-only `test_backup_ciphertext.py` was deleted: it stayed green
   with the check removed).
8. `test_backup_watchdog.py::test_stale_stamp_alerts_once` — 26 h old alerts, 6 h old silent, repeat runs
   dedupe to one message; hash mismatch alerts.
9. `test_operator_docs.py::test_runbook_covers_every_compose_service` — **fails today** (no page).
10. `test_operator_docs.py::test_runbook_contains_no_sensitive_literals` — the redaction rule; **fails
    today**.
11. `test_operator_docs.py::test_secret_manifest_covers_every_env_path` — both directions, and fails when
    it finds zero files.
12. `test_recovery_kit.py::test_refuses_non_removable_and_missing_manifest_paths`.
13. `test_contact.py::test_contact_receipt_exists_and_is_newer_than_the_edit` — **fails today**.
14. `test_rto.py::test_recorded_rto_is_within_target` — **fails today**.

## Non-goals

- Any third-party backup, monitoring or alerting service.
- A second target: no MiniPC copy, no cloud bucket, no NAS.
- PITR / WAL archiving. RPO 24 h, stated plainly.
- Backing up Hermes state, configs or the repo here — the kit covers those.
- Automatic failover, quorum, a third node.
- Encryption at rest on the primary (different threat model).
- Backing up docker images (27.9 GB, rebuildable) or the 28.4 GB build cache.
- Restoring the Supabase **auth** schema — it lives in Supabase Cloud.

## Zone of change

Permitted: `wiki/entities/operator-runbook.md` (new), `wiki/**` (PG-16→15.4 fix), `docs/contact.md`,
`scripts/{backup_dump,restore_drill,prune_backups,backup_watch,build_recovery_kit}.sh`,
`scripts/check_expiries.py`, `docker/archive/backup/**`, user units
`~/.config/systemd/user/backup-*.{service,timer}` and the `llm-bench-proxy-db.timer` schedule (host,
documented in the wiki), `apps/engine/tests/test_{backup_workflow,backup_script,backup_drill,
backup_ciphertext,backup_watchdog,operator_docs,recovery_kit,contact,rto}.py`,
`apps/web/src/features/legal/legal-content.ts`, `.github/workflows/db-backup.yml` (**deleted**),
`apps/free_llm_proxy/docker-compose.yml` (track `proxy-probe`), `docker/archive/README.md` (version fix),
`specs/backup-and-recovery/**`.

Red-Line, needs a separate go: `sudo mkdir -p /mnt/docker-data/backups && sudo chown cv:cv` on the drive;
the Cloudflare Email Routing rule; anything touching the primary's `docker-compose.yml`.

## Verification commands

```bash
# run the nightly path now
systemctl --user start backup-dump.service; journalctl --user -u backup-dump -n 40 --no-pager

# it landed, and it is addressed to exactly one key
NEWEST=$(ls -1t /mnt/docker-data/backups/market_bench_archive/*.gpg | head -1)
ls -lh "$NEWEST"; gpg --list-packets "$NEWEST" | grep -E '^:pubkey enc packet: keyid'

# read-back hash equals the recorded one
sha256sum "$NEWEST"; jq -r '.sha256, .bytes, .status' /mnt/docker-data/backups/market_bench_archive/state.json

# the drill, by hand
./scripts/restore_drill.sh --latest --throwaway

# watchdog: fake a 30-hour-old stamp and confirm one Telegram message
./scripts/backup_watch.sh --stamp-hours-ago 30 --dry-run

# doc rot, redaction, manifest drift
cd apps/engine && ./.venv/bin/python3 -m pytest tests/test_operator_docs.py tests/test_recovery_kit.py -q
cd ../.. && pnpm wiki_lint
```

## Open

1. PITR via `archive_mode=on` + WAL shipping: RPO 24 h → minutes, one new failure mode. Revisit after 30
   days of daily history.
2. A second target if a spare drive ever exists — a file on another spindle, not a cloud account.
3. Whether the successor holds a kit outright or only the escrow reference.
4. `proxy-probe`'s config is gitignored and hand-mounted: track it or declare it unreproducible.
5. Pre-existing public leaks (tunnel UUID, `192.168.88.7` in tracked files) — scrub or accept.

## Rollback

`systemctl --user disable --now backup-dump.timer backup-watch.timer restore-drill.timer`; restore
`llm-bench-proxy-db.timer` to 00:01; revert the workflow deletion and the legal edit; leave the objects on
the drive (they are inert) or `rm -rf` the directory. Nothing in Part A mutates application data, so
rollback cannot lose a trade or a recipe.

## Changelog

- v1 (2026-12-06) — initial draft from the gap audit.
- v2 (2026-12-06) — after three independent audits: dump source standby→primary (measured conflict), runner
  MiniPC→workstation (missing tooling, no sudo), PG 16→15.4, retention corrected, object-count assertions,
  canary, two kits, secrets manifest, identity roots, three tests that passed vacuously.
- v3 (2026-12-06) — dropped healthchecks.io, R2/B2, gdrive and the GitHub cron; added a mutual peer
  watchdog and a drill against the peer copy.
- v4 (2026-12-06) — **single target.** Dropped: the MiniPC copy, rsync, the peer watchdog, `/srv`. Added:
  00:00 timer on `/mnt/docker-data/backups/market_bench_archive/` with `RequiresMountsFor` and an explicit
  mount assertion, read-back hash verification, 30 daily + 12 monthly, a 09:00 staleness check, a test for
  the missing-mount case, the Dec 1 dump as a seed, and the proxy-db timer moved off 00:01. Accepted risk
  rewritten for a target that shares the source's spindle.
- v5 (2026-12-06) — owner decision: **the kit is dropped.** No `build_recovery_kit.sh`, no `values.md`,
  no cards, no escrow, no named successor. The runbook now states the consequence in *Known gaps*: lose
  the workstation and the dumps are unreadable. `test_backup_ciphertext.py` deleted (it tested gpg, not
- v6 (2026-12-07) — **the alert channel is its own.** `notify()` read `TELEGRAM_TRADE_BOT_TOKEN` /
  `TELEGRAM_TRADE_CHAT_ID`, so every dump line, watchdog failure and drill result posted to the public trade
  feed as if it were a product event. Alerts now come from `TELEGRAM_OPS_*` in
  `~/.config/benchify/ops.env` (`OPS_ENV_FILE`), with no fallback: absent credentials drop the message and
  return non-zero, so the watchdog cannot stamp its dedupe window over an undelivered alert. The helper also
  records the provider `message_id`, which the previous version discarded — without it a misrouted post
  cannot be deleted. `apps/engine/tests/test_backup_notify.py` pins both the separation and the failure path.

