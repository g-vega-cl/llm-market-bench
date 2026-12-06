# Remaining Recovery Gaps

Status: v2, decisions taken 2026-12-06. R4, R5, R7 done in `fix/recovery-gaps`; R3 is a Hermes cron job;
R1/R2 dropped; R6, R8, R9/R10 explained below and left open.

## Decisions

| # | Was | Decision |
|---|---|---|
| R1/R2 | Build `build_recovery_kit.sh` + `values.md` | **Dropped.** No kit, no `values.md`, no cards. The runbook now says there is no escrow and what that costs. |
| R3 | RDAP + TLS watcher with 60/30/14/7/1-day tiers | **One cron job, one week's notice.** Runs daily, silent until a domain is inside 7 days. |
| R4 | Legal pages misstate their version | **Done.** All three bumped to `2026-12-06`. |
| R5 | Personal address in the client bundle | **Done.** Two cases, both closed. (a) `ALLOWED_CHAT_EMAILS` was dead code — nothing read it — so it was deleted. (b) `ALLOWED_LLM_LOGS_EMAILS` was a real gate, so the list moved to `LLM_LOGS_ALLOWED_EMAILS` on the server and the route now asks `canViewLlmLogsFn()` for a yes/no. Verified: `grep -r g.vega.cl dist/client` returns 0 files, sourcemaps included. |
| R7 | Two vacuous tests | **Deleted** `test_backup_ciphertext.py` (it tested `gpg`, not our script). The script-level rejection tests added in `f2c41257` carry the coverage. `test_backup_drill.py` stays: it tests `verify_restore.py`'s assertions, which are real logic. |
| R8 | No prune timer | **Deferred** until three clean nights (target 2026-12-09). What prune does is answered below. |
| R9/R10 | Successor, escrow, RTO | **Open, owner-only.** Explained below. |

The kit's removal has one consequence, written into the runbook rather than implied: the gpg private key
exists only in `~/.gnupg` on the workstation. Lose that host and the dumps on the drive cannot be opened —
the file survives, the means to read it does not. That is the trade accepted for not building the kit.

## R3 — the expiry cron (implemented)

`~/.hermes/scripts/domain_expiry.sh`, wired to a `no_agent` Hermes job: daily 09:00, output delivered to
Telegram verbatim, **empty output sends nothing**, so silence is the normal state.

- Queries RDAP (`rdap.org/bootstrap`) for `clvg.uk` and `benchify.dev`; reads the `expiration` event.
- Prints one line per domain inside 7 days: `clvg.uk expires 2027-02-25 (6 days)`.
- Prints a failure line when RDAP is unreachable, so a dead endpoint is not mistaken for a healthy domain.
- No LLM in the loop: the job is a shell command, so running it daily costs nothing.

## R6 — what `proxy-probe` is, and why rebuilding it is optional

It is a second instance of the `free_llm_proxy` image (`free_llm_proxy-free-llm-proxy:latest`), started
2026-11-25, publishing `127.0.0.1:8087 → 8086`, with a provider catalogue that advertises 64k context. It
exists to probe provider behaviour without disturbing the live proxy on `:8086`.

It carries two bind mounts from gitignored `.scratch/`: `providers-64k.json` (read-only, the whole point)
and `proxy-probe-data` (writable state). Nothing in the repository can recreate it, and the config it runs
is not in version control — so the next person cannot tell what made it behave the way it did.

**Recommendation:** either it earns its keep, in which case it belongs in
`apps/free_llm_proxy/docker-compose.yml` under `profiles: [probe]` with a tracked, sanitised provider file
(three lines of YAML and one file), or it should be stopped and removed. A sandbox nobody can rebuild is
neither.

## R8 — what prune does

`scripts/prune_backups.sh` keeps, in order: the newest object unconditionally; the last 30 objects by
count; and the first object of each of the last 12 months. It deletes the remainder oldest-first, so
steady state is ~41 objects / ~7 GB. It never touches `seed-20261201.sql.gz` unless `SEED_GRACE_OK=1`. It
refuses to run at all when `state.json` records a failed run, so a bad night cannot take yesterday's good
copy with it. `--dry-run` reports and removes nothing. Rehearsed on 45 fixtures: kept 30, removed 15, seed
preserved.

It is not on a timer yet, deliberately: until three consecutive nights have produced a verified object,
the only copies that exist are the ones already on the drive, and a pruning bug would be unrecoverable.
Target: enable `backup-prune.timer` (Sunday 05:00) on 2026-12-09, dry-run first, then delete the seed.

## R9/R10 — successor, escrow, RTO

- **Successor** is the person who takes the machine over if you cannot: they need the repository location,
  the runbook, and the ability to act on the alerts. Today that person does not exist, so a bus is a
  permanent outage.
- **Escrow** is where the thing that opens the backups is kept so someone else can use it. With the kit
  dropped, escrow is empty: the key is on one disk, in one directory, on one host.
- **RTO** is how long recovery takes, measured rather than guessed.
  `wiki/entities/operator-runbook.md` currently says `_not yet performed_`, so the 4-hour target is an
  aspiration.

Nothing here can be produced from a session. Naming a person and a location is a decision, and the only
artifact either needs is one sentence in the runbook.

## Still open

1. R6 — keep `proxy-probe` (and make it reproducible) or delete it.
2. R8 — enable the prune timer after the three-night soak.
3. R9/R10 — a successor's name, an escrow location, one timed restore.

## Changelog

- v1 (2026-12-06) — first pass over what the shipped backup still lacked, every fact measured.
- v2 (2026-12-06) — owner decisions applied: kit dropped, expiry watch reduced to one cron, legal dates
  bumped, address removed, vacuous test deleted. v1's recovery-kit items are void.
