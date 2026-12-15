# Web Deploy Recovery

Depth for the self-hosted web auto-deploy watcher: state files, a corrupt Docker
buildx cache, and a successful manual recovery.

## Watcher mechanics and state files

- `~/.config/benchify/last-attempted-web-sha` holds the last remote SHA the
  watcher tried. The 60 s timer only deploys when `origin/main` differs from this
  file, so the same failing commit is not retried again and again.
- `~/.config/benchify/last-web-deploy` is `<sha> <status> <timestamp>`.
  The watcher writes `<sha> failed <ts>` at the START of an attempt, and flips to
  `<sha> ok <ts>` only after the primary container reports the matching
  `APP_COMMIT`. A `failed` line while the build log is still moving is normal.
- To force a retry of the current commit after fixing the build cause, write the
  PREVIOUS SHA into `last-attempted-web-sha`; the next timer tick sees a diff and
  runs again.
- A manual `deploy_web.sh` run does not call the watcher's status helper. After
  verifying both hosts, write `<full sha> ok <ISO-8601 local timestamp>` to
  `last-web-deploy` yourself; otherwise the state still says `failed`.

## Buildx cache corruption — symptom and recovery

Symptom: the build log shows the builder stage completing (`pnpm build` and
`tsc` DONE), then the runtime stage's `COPY --from=builder` fails with
`failed to calculate checksum of ref <ref>: not found` (and missing
`/app/apps/web/...` paths). The source tree is fine; BuildKit's cached snapshot
for the builder stage is corrupt. A watcher retry hits the same cache entry and
fails identically.

Do not try `docker builder prune -af` as an in-session rescue: with a large
cache it can block for many minutes while deleting thousands of records.

Recovery from the watcher's deploy checkout (`~/.local/share/benchify-deploy-repo`):

1. Temporarily change `docker/archive/deploy_web.sh`. `docker compose up` has no
   `--no-cache` flag, so split build and up on BOTH compose files:
   - primary: `docker compose -f docker-compose.yml up -d --build web-app web-proxy`
     becomes `docker compose -f docker-compose.yml build --no-cache web-app && docker compose -f docker-compose.yml up -d web-app web-proxy`
   - secondary: the same replacement for `docker-compose.secondary.yml`
   (inside the ssh command).
2. From that checkout run `bash docker/archive/deploy_web.sh --skip-tests`.
   Add `WEB_ENV_FILE` / `ARCHIVE_ENV_FILE` pointing at
   `~/.config/benchify/*.env` only if the script asks for them (the watcher
   passes them explicitly). Expect the fresh build to take several minutes on
   the primary and again on the MiniPC secondary.
3. Require `RC=0` and a passed post-deploy smoke check. Revert the temporary edit:
   `git checkout -- docker/archive/deploy_web.sh`.
4. Verify both hosts explicitly:
   - primary: `docker inspect market-bench-web-app --format '{{range .Config.Env}}{{println .}}{{end}}' | grep APP_COMMIT`
   - secondary: `ssh cv-minipc@minipc "docker inspect market-bench-web-app-secondary --format '{{range .Config.Env}}{{println .}}{{end}}' | grep APP_COMMIT"`
   Both must equal the pushed SHA and both containers must be healthy; probe
   `https://benchify.dev/health` and the key public route.
5. Write the `ok` status line to `~/.config/benchify/last-web-deploy` and leave
   `last-attempted-web-sha` at the deployed SHA so the timer does not re-run.

The no-cache build gets this commit live; it does not prove the corrupt cache
record was repaired. If the next ordinary watcher deploy fails the same way,
repeat the no-cache run or clear the builder cache when there is a quiet window.
