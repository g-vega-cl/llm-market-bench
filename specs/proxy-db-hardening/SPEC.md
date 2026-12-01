# SPEC — proxy audit database hardening

## Problem

The free-llm-proxy writes its telemetry to `apps/free_llm_proxy/data/free_llm_proxy.db`,
inside the git working tree. Three consequences observed on 2026-12-01:

1. The only copy of five weeks of call telemetry lives in a gitignored path inside the
   checkout — one `git clean -xdf` deletes it.
2. The image has no `USER`, so the container writes `root:root 0644` files. The engine's
   host-side writer (uid 1000) can append to `-wal` but cannot checkpoint the main file:
   `SQLITE_READONLY` at checkpoint time, with the WAL growing.
3. `call_logs` grows without bound and holds `client_ip`, `user_agent` and
   `prompt_preview`. There is no backup: the file is a single bind mount on one disk, and
   copying a live WAL database is not a consistent snapshot.

## Acceptance criteria

- Host default path is `$XDG_DATA_HOME/llm-market-bench/free-llm-proxy/free_llm_proxy.db`
  (falling back to `~/.local/share`), resolved identically by `apps/free_llm_proxy/paths.py`
  and `apps/engine/core/llm/call_log.py`. A test asserts the default never resolves inside
  the repository.
- `SQLITE_DB_PATH` still overrides, and an explicit empty value falls through to the
  default instead of resolving to `""`.
- Every compose service that mounts the database sets `SQLITE_DB_PATH` explicitly, so no
  container depends on a host path default.
- The proxy image runs as uid/gid `1000`; a container write to a cv-owned bind mount
  produces `cv:cv` files and the host can checkpoint them.
- `db_maintenance.py` deletes rows past `--retention-days` (default 30), writes a
  `VACUUM INTO` snapshot to `--backup-dir`, rotates to the newest `--keep`, truncates the
  WAL, and reports JSON. `--dry-run` changes nothing.
- `install-fedora-agent-units.sh` installs `llm-bench-proxy-db.service` + `.timer` (daily).
- `.gitignore` and `.dockerignore` cover `*.db-shm`, `*.db-wal`, `*.db-journal`.
- Wiki and README describe the new path, retention window, and backup.

## Permitted paths

`apps/free_llm_proxy/{paths.py,db_maintenance.py,db.py,config.py,Dockerfile,docker-compose.yml,.dockerignore,.env.example,README.md,tests/test_db_{paths,maintenance}.py}`,
`apps/engine/core/llm/call_log.py`, `apps/engine/tests/test_llm_call_log.py`,
`apps/engine/.env.example`, `docker/archive/docker-compose.secondary.yml`,
`scripts/install-fedora-agent-units.sh`, `wiki/entities/free-llm-proxy.md`, `.gitignore`.

## Verification

```sh
./apps/engine/.venv/bin/python3 -m pytest apps/free_llm_proxy/tests -q
./apps/engine/.venv/bin/python3 -m pytest apps/engine/tests/test_llm_call_log.py -q
./apps/engine/.venv/bin/ruff check apps/free_llm_proxy apps/engine/core/llm/call_log.py
docker build -t probe apps/free_llm_proxy && docker run --rm probe id      # uid=1000(app)
python3 apps/free_llm_proxy/db_maintenance.py --db <copy>.db --dry-run
python3 apps/free_llm_proxy/db_maintenance.py --db <dest>.db --migrate-from <copy>.db
./apps/engine/.venv/bin/python3 apps/engine/wiki_lint.py
```

## Cutover runbook (not part of the branch)

```sh
# 0. stop every writer, host-side included — the engine and gate scripts move to the new
#    path the next time they start, so a host script running mid-cutover forks telemetry.
docker compose -f apps/free_llm_proxy/docker-compose.yml stop
pkill -f "apps/engine" || true
lsof apps/free_llm_proxy/data/free_llm_proxy.db || echo "no writer left on the old file"
#    existing .env files still carry the old relative SQLITE_DB_PATH; the proxy now refuses
#    a relative override, so drop the line (compose supplies the absolute path) or make it
#    absolute before any native run.
grep -n '^SQLITE_DB_PATH' apps/free_llm_proxy/.env apps/engine/.env 2>/dev/null || true

# 1. create the host directory with the container's uid (dockerd would otherwise make it
#    root:root, and a uid-1000 container cannot write into it)
install -d -m 0755 -o 1000 -g 1000 ~/.local/share/llm-market-bench/free-llm-proxy

# 2. move the audit DB out of the checkout. --replace moves a pre-existing target aside
#    instead of aborting, because gate scripts may already have written a stray file there.
apps/engine/.venv/bin/python3 apps/free_llm_proxy/db_maintenance.py \
    --migrate-from apps/free_llm_proxy/data/free_llm_proxy.db --replace

# 3. rebuild with the non-root image and the new bind source, then confirm it serves
docker compose -f apps/free_llm_proxy/docker-compose.yml up -d --build
curl -fsS http://127.0.0.1:8086/health

# 4. only after /v1/logs shows the migrated rows: delete the tree copy and its sidecars
```

MiniPC: `free_llm_proxy_data` predates this change and is root:root. `deploy_secondary.sh`
now builds, chowns the volume to `1000:1000`, and only then brings the stack up, so the
proxy, both engine containers and the `proxy-db-maintenance` sidecar all run as uid 1000 on
one owner. The same script fails the deploy if `free-llm-proxy` does not answer `/health`.

## Follow-ups

- Nothing outstanding from the review. Optional next steps: an off-volume backup target (the
  MiniPC snapshots live inside `free_llm_proxy_data`, so they share its disk), and moving the
  trader/recipe images off a full `chown -R /app` once their runtime write set is narrowed.
