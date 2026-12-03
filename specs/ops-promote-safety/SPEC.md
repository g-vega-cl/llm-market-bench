# Promote & deploy safety gates

## Objective

Four hazards in `docker/archive/` let a bad state be reached silently: a standby is promoted without
checking it was streaming, two deploys can interleave, a proxy can be rebound from a byte-identical
file at a different path, and the promotion script can be run from the wrong host. Each becomes a
gate that exits non-zero with an actionable message. Nothing here changes PostgreSQL, nginx or
compose configuration; the gates are orchestration only.

## Scope & Permitted Paths

- `specs/ops-promote-safety/SPEC.md`
- `docker/archive/promote_to_primary.sh`
- `docker/archive/deploy_web.sh`
- `docker/archive/deploy_secondary.sh`
- `docker/archive/ensure_proxy_config.sh`
- `apps/engine/tests/test_secondary_cluster_config.py` (extend)
- `wiki/entities/secondary-minipc-edge.md`, `wiki/entities/open-operations-followups.md`, `ROADMAP.md`

## Non-goals

- `/strata/` routing and failover gaps (separate SPEC, items 2 and 3 of the follow-up page).
- Any change to `nginx.conf`, `nginx.secondary.conf`, `docker-compose*.yml`, PostgreSQL settings, or
  the `.promoted` sentinel's meaning.
- Moving thresholds into a config file.

## Invariants

- Bash + coreutils only; no new dependency (no `jq`, no `shellcheck` requirement at runtime).
- Every gate exits non-zero **before** the first mutation it guards. A gate that runs after the
  promote/rsync/recreate it was meant to block is a bug, not a partial win.
- Messages go to stderr, name the flag or env var that overrides them, and never print passwords.
- Idempotent: a second run in the same state behaves identically.
- Tests stay hermetic — file reads and string assertions only, no sockets, no `docker`, sub-second.

## Work Item 1 — replication-lag gate (highest value; data-loss risk)

In `promote_to_primary.sh`, when `pg_is_in_recovery()` is `t`, query the receiver **before**
`pg_ctl promote`:

```sql
SELECT status,
       COALESCE(pg_wal_lsn_diff(pg_last_wal_receive_lsn(), pg_last_wal_replay_lsn()), 0)::bigint
FROM pg_stat_wal_receiver;
```

Refuse to promote when any of these hold:

- no row returned (standby is not connected to a primary at all),
- `status <> 'streaming'`,
- replay lag in bytes exceeds `${PROMOTE_MAX_LAG_MB:-32}` (environment override, default 32 MB).

Refusal messages, to stderr, exit 1, including the observed value:

    ERROR: standby is not streaming (status=<status>); refusing to promote. Re-run with --force-lag to override.
    ERROR: replay lag <N> MB exceeds threshold <M> MB; refusing to promote. Override: --force-lag or PROMOTE_MAX_LAG_MB=<N+>.

`--force-lag` is the only bypass. It must not be silent: print
`WARNING: --force-lag given; promoting with <N> MB of unreplayed WAL — that window is discarded.`
before proceeding. The header comment block documents both the env var and the flag.

Acceptance criteria (all asserted mechanically in the test file):

1. Script contains `pg_stat_wal_receiver`, `pg_last_wal_replay_lsn`, and `pg_last_wal_receive_lsn`.
2. Contains `PROMOTE_MAX_LAG_MB` and the literal `--force-lag`.
3. `text.index('pg_stat_wal_receiver') < text.index('pg_ctl promote')` — the gate is textually before
   the promotion.
4. Both refusal strings appear, each containing `refusing to promote`.
5. The `--force-lag` warning string appears.

## Work Item 2 — deployer-level lock

Each of `deploy_web.sh`, `deploy_secondary.sh`, `promote_to_primary.sh` takes a per-host,
per-script lock at the top, mirroring `ensure_proxy_config.sh:42`:

```bash
LOCK_FILE="${TMPDIR:-/tmp}/benchify-<script>.$(hostname -s).lock"
exec 9>"${LOCK_FILE}"
if ! flock -n 9; then
    echo "ERROR: another <script> run is already in progress on this host (${LOCK_FILE})." >&2
    exit 1
fi
```

Fail fast (`-n`), not wait: a stalled watcher must not hold the lock for minutes while a second run
queues behind it. `<script>` is `deploy-web`, `deploy-secondary`, `promote-primary` respectively.

Acceptance criteria:

1. Each file contains `flock -n 9` exactly once.
2. Each lock path contains the hyphenated script token above and `hostname -s`.
3. The `flock` call appears before the first of `docker`, `rsync`, `git -C`, or `bash "` in each file.
4. Each file's lock failure message names its own script token.

## Work Item 3 — assert the mount source, not just the bytes

In `ensure_proxy_config.sh`, byte equality is not sufficient: the container may serve the right bytes
from a different host path, which is exactly the mount-source flip. Add to **both** the
`running_md5 == host_md5` branch (line ~90) and the post-recreate assertion loop (~line 135) a source
check:

```bash
mount_source="$(docker inspect --format \
  "{{range .Mounts}}{{if eq .Destination \"${CONTAINER_CONF}\"}}{{.Source}}{{end}}{{end}}" \
  "${CONTAINER}" 2>/dev/null || true)"
expected_source="$(realpath "${HOST_CONF}")"
```

On mismatch, exit 1:

    ERROR: <container> serves the right bytes from an unexpected source: <mount_source> (expected <expected_source>).
           Fix the compose bind mount or pass the path that is actually mounted.

Empty `mount_source` (no such destination, e.g. container not yet created) is a hard failure in the
post-recreate path, and a skip with a warning (`WARNING: ... no bind mount for <dest>`; cannot assert
source) in the early branch where no recreate happened.

Acceptance criteria:

1. The inspect format string contains `.Mounts` and `.Source`.
2. `realpath` is used on the host config path.
3. The mismatch message contains `unexpected source`.
4. The check appears in the file after the `running_md5` comparison.

## Work Item 4 — host guard on promotion

In `promote_to_primary.sh`, before the `[1/4]` block: both `market-bench-archive-db-replica` and
`market-bench-archive-proxy-replica` must exist as containers on this host; otherwise exit 1:

    ERROR: this host is not the MiniPC edge node (<missing> not found); run promote_to_primary.sh on the MiniPC.

Acceptance criteria:

1. A guard block references `PROXY_CONTAINER` before the string `pg_is_in_recovery`.
2. The message contains `run promote_to_primary.sh on the MiniPC`.

## Work Item 5 — `--check-only` so the gates are drillable

`promote_to_primary.sh --check-only` evaluates the host guard and the lag gate, prints one line per
gate (`host guard: PASS`, `replication gate: PASS (streaming, lag <N> bytes)`), and exits 0/1
**without** promoting, rewriting routing, or writing the sentinel.

Acceptance criteria:

1. `--check-only` appears in the argument handling and in the header comment.
2. Its early exit happens before `pg_ctl promote` and before `printf ... > "${SENTINEL}"`.
3. Test asserts `text.index('--check-only') < text.index('pg_ctl promote')`.

## Test Plan

Extend `apps/engine/tests/test_secondary_cluster_config.py` with one test function per acceptance
block above (five functions), reusing its existing `ARCHIVE_DIR` constants; add
`ENSURE_PROXY_SCRIPT` and `DEPLOY_WEB_SCRIPT` path constants. Assertions are `read_text()` and string
order, matching the file's established style. No subprocess, no docker, no network; target runtime
well under 100 ms.

## Verification Commands

```bash
cd /home/cv/Documents/Code/llm-market-bench
./apps/engine/.venv/bin/python3 -m pytest apps/engine/tests/test_secondary_cluster_config.py -q
for s in docker/archive/promote_to_primary.sh docker/archive/deploy_web.sh \
         docker/archive/deploy_secondary.sh docker/archive/ensure_proxy_config.sh; do bash -n "$s" || echo "SYNTAX $s"; done
command -v shellcheck >/dev/null && shellcheck docker/archive/{promote_to_primary,deploy_web,deploy_secondary,ensure_proxy_config}.sh
./.agents/skills/verify/scripts/verify.sh --fast
./apps/engine/.venv/bin/python3 apps/engine/wiki_lint.py
```

Live drill (only after approval, and only the read-only form):

```bash
ssh cv-minipc@minipc 'cd ~/llm-market-bench/docker/archive && bash promote_to_primary.sh --check-only; echo "exit=$?"'
```

Expected: both gates PASS, exit 0, and `docker inspect` shows the replica still `pg_is_in_recovery = t`
with the `.promoted` sentinel absent. A full promote is **not** part of this SPEC's verification.

## Rollback

`git revert` of the single commit. Nothing mutates data; a reverted script behaves exactly as today.
`--check-only` and the gates are additive, so a partially applied change still fails closed.

## Verified against the live node (2026-12-03, read-only)

- The mount template works and returns the deployed path:
  `docker inspect --format '{{range .Mounts}}{{if eq .Destination "/etc/nginx/nginx.conf"}}{{.Source}}{{end}}{{end}}' market-bench-archive-proxy-replica`
  → `/home/cv-minipc/llm-market-bench/docker/archive/nginx.secondary.conf`. So on this host the
  expected source is the deployed directory, **not** the workstation's repo checkout — which is
  exactly the flip this gate is meant to catch.
- The lag query returns one row as written: `streaming | 0` (status, lag bytes).

## Revision after cold review

The first implementation passed `verify --fast` and the structural tests, and the cold reviewer still
found five ways the gates were reachable-but-useless. The contract therefore changed; what follows
supersedes the acceptance criteria above where they disagree.

1. **Freshness has two axes, not one.** `status='streaming'` with a near-zero LSN diff also describes
   a receiver whose primary died mid-stream and which never noticed. The gate now also refuses when
   `now() - last_msg_receipt_time` exceeds `PROMOTE_MAX_STALL_SEC` (default 60 s), so silence is its
   own refusal.
2. **Compare bytes, not floored megabytes.** `lag_mb > MAX_LAG_MB` admitted up to 1 MiB over the
   threshold; the comparison is `lag_bytes > MAX_LAG_MB * 1048576`.
3. **Thresholds are base-10.** `PROMOTE_MAX_LAG_MB=08` passes `^[0-9]+$` and then dies (or, for `010`,
   silently means 8) inside `(( ))`. Both thresholds are normalised with `$((10#...))`, and a
   non-numeric value exits 2 before any gate runs.
4. **An unreadable recovery state aborts before `--check-only` can claim PASS.** Previously the gate
   block was skipped for anything other than `t`, so the drill reported "SKIPPED (already read-write
   primary)" on a state where a real run exits 1.
5. **`--check-only --force-lag` says what it did.** The verdict line is set per branch
   (`PASSed under --force-lag ...`) instead of being overwritten with a blanket PASS.
6. **Contention is temporary failure, not failure.** All three deployers exit **75** (`EX_TEMPFAIL`)
   when the lock is held, and `watch_web_deploy.sh` treats 75 as retryable: it rewinds
   `last-attempted-web-sha` to the previous SHA and exits 0. Without this the watcher — which records
   the SHA *before* invoking the deployer — would treat a manual deploy colliding with it as a failed
   build and skip that commit until the next push. `watch_web_deploy.sh` is therefore a permitted path.
7. **The mount-source check is strict in both branches.** The byte-equal early return now also refuses
   a container that mounts nothing at the destination (config baked into the image, or a directory
   mount), and both call sites exit explicitly rather than relying on `set -e`.
8. **The lock descriptor does not leak across the rebind call.** `promote_to_primary.sh` invokes
   `ensure_proxy_config.sh` with `9>&-`, so the child's own fd 9 lock cannot alias the caller's.
9. **Behavioural coverage.** `apps/engine/tests/test_promote_gate_behaviour.py` runs
   `tests/fixtures/promote_gate_probe.sh`, which drives the real script against a stub `docker` and
   asserts exit codes for each refusal above, plus "`--check-only` mutates nothing". String assertions
   alone would have let findings 1-7 pass CI; this is the test that would not.

A second review confirmed findings 1, 2 and 4 as fixed with revert-verified coverage, and found that
findings 3 and 5 were fixed in code but not pinned by any test. It also found the retry protocol
stopping at the rebind helper. Round two closed all of it:

10. **The retry protocol covers the rebind helper too.** `ensure_proxy_config.sh` exited 1 on its own
    lock (`flock -w 300`), and `deploy_web.sh` re-exited whatever it got, so contention there still
    looked like a failed build to the watcher. It now exits 75 as well; the watcher's rewind is the
    same code path.
11. **No success line before a possible failure.** The "already serves ...; no recreate needed."
    message printed before the strict mount assertion, so a failing run emitted a success-looking line
    immediately above its ERROR. The message now comes after the assertion and names the source.
12. **The lag message cannot contradict itself.** It reported floored MiB (`33554433 bytes (32 MB)
    exceeds threshold 32 MB`); it now reports bytes and KiB against the threshold in both units.
13. **The probes are pinned by revert tests.** Boundary cases were added (exactly 32 MiB passes, one
    byte over refuses) and `deploy_lock_probe.sh` holds each deployer's lock and asserts exit 75.
    Both were verified by re-introducing the defect in a scratch copy and confirming the probe fails —
    a test that cannot fail is not coverage.

Known limits, recorded rather than fixed here: the locks are per-invoking-host, so a local
`deploy_secondary.sh` can still recreate containers on the MiniPC while a promotion runs there (the
remote `.promoted` sentinel is the only interlock); `LOCK_FILE` lives in `${TMPDIR:-/tmp}` with a
predictable name, which a local user could pre-create; and the rebind lock's 300 s wait is not
exercised by any probe, because blocking for five minutes per run costs more than the assertion is
worth — `test_rebind_contention_uses_the_same_exit_code` pins the code path instead.

## Decisions requested before implementation

1. Lag threshold default 32 MB with `PROMOTE_MAX_LAG_MB` override — acceptable, or a different
   default? (32 MB is half a 64 MB WAL segment; WAL segments are what is at stake if a standby is
   behind.)
2. Lock behaviour: fail fast (`flock -n`) as specified, or wait 300 s like the rebind helper?
3. `--force-lag` as the only bypass — acceptable, or should promotion with lag be impossible?
4. `--check-only` as the sanctioned drill — fine to add to the script's interface?
