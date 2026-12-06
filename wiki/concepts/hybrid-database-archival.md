---
tags: [concept, database, archival, postgres, supabase]
category: concept
---

# Hybrid Database Archival & Self-Hosted PostgREST Stack

The platform operates on a unified self-hosted PostgreSQL database with pgvector, fronted by PostgREST and an Nginx reverse proxy exposed through a Cloudflare Zero Trust Tunnel. Originally designed as a cold analytical archive alongside cloud-hosted Supabase, the stack now serves as the primary database backend for local engines, GitHub Actions CI/CD workflows, and production website server-side rendering (`https://www.benchify.dev`), completely eliminating cloud database storage and egress quotas.

## Architecture Overview

```
                      +---------------------------------------+
                      |  Public Internet / Cloud CI / Web SSR |
                      |    - GitHub Actions Workflows         |
                      |    - Netlify SSR (benchify.dev)       |
                      |    - Remote Engine CLI                |
                      +-------------------+-------------------+
                                          |
                                          | HTTPS (TLS)
                                          v
                      +---------------------------------------+
                      |   Cloudflare Edge Ingress             |
                      |   https://benchify-archive-db.clvg.uk |
                      |   - Cloudflare Tunnel (cloudflared)   |
                      +-------------------+-------------------+
                                          |
                                          | Local Ingress (Port 3001)
                                          v
                      +---------------------------------------+
                      |   Nginx REST Reverse Proxy            |
                      |   (docker/archive/nginx.conf)         |
                      |   - Rewrites /rest/v1/* -> /*         |
                      |   - Strips Supabase prefix            |
                      |   - Preserves CORS, Auth & Range hdrs |
                      +-------------------+-------------------+
                                          |
                                          | HTTP (Port 3000)
                                          v
                      +---------------------------------------+
                      |   PostgREST API Engine                |
                      |   (postgrest/postgrest:latest)        |
                      |   - Validates HS256 JWT signatures    |
                      |   - Maps claims to Postgres roles     |
                      |   - Generates dynamic REST endpoints  |
                      +-------------------+-------------------+
                                          |
                                          | PostgreSQL (Port 5432)
                                          v
                      +---------------------------------------+
                      |   PostgreSQL 15.4 with pgvector       |
                      |   (ankane/pgvector:latest, port 5433) |
                      |   - Full schema parity (94 migrations)|
                      |   - Row-Level Security (RLS) on tables|
                      |   - Native vector similarity RPCs     |
                      +---------------------------------------+
```

### Components

1. **PostgreSQL 15.4 with pgvector (`archive-db`)**:
   - Container: `ankane/pgvector:latest`
   - Host Port: `5433` (container port 5432), bound to `${BIND_ADDRESS:-0.0.0.0}` so the secondary MiniPC can stream WAL over Tailscale
   - Database: `market_bench_archive`
   - Extensions: `vector`, `uuid-ossp`, `pgcrypto` installed in `extensions` and `public` search paths.
   - Migrations: 100% schema parity with Supabase through `supabase/migrations/*.sql`.

2. **PostgREST Engine (`archive-postgrest`)**:
   - Container: `postgrest/postgrest:latest`
   - Internal Port: `3000` (bridged on Docker network `archive-net`)
   - JWT Secret: Shared HMAC-SHA256 secret (`PGRST_JWT_SECRET`) matching keys issued for client access.
   - Schema: Exposes `public` schema tables and RPC functions.

3. **Nginx Reverse Proxy (`archive-proxy`)**:
   - Container: `nginx:alpine`
   - Host Port: `3001` (bound to `${BIND_ADDRESS:-0.0.0.0}`)
   - Configuration: `docker/archive/nginx.conf`
   - Crucial Path Translation: Supabase client SDKs (`@supabase/supabase-js`, `supabase-py`) automatically prepend `/rest/v1/` to all API endpoints. Nginx strips `/rest/v1/` and routes requests to the PostgREST root (`/*`) while forwarding all query parameters and authentication headers (`apikey`, `Authorization`, `Prefer`, `Range`).

4. **Cloudflare Tunnel (`cloudflared`)**:
   - Hostname: `benchify-archive-db.clvg.uk`
   - Target: `http://localhost:3001`
   - Provides TLS termination and global ingress without opening router ports or exposing IP addresses.

### Proxy Header Buffers

Every archive proxy config (`docker/archive/nginx.conf`, `docker/archive/nginx.secondary.conf`, and `docker/archive/nginx.web.conf`) carries the same enlarged header-buffer block in `http {}`:

```nginx
proxy_buffer_size 128k;
proxy_buffers 4 256k;
proxy_busy_buffers_size 256k;
large_client_header_buffers 4 32k;
```

PostgREST responses carrying JWT/`Prefer`/`Range` headers, and SSR pages carrying Supabase auth cookies, exceed nginx's 4k/8k defaults. Without the block the failure is asymmetric and easy to misdiagnose: anonymous requests return 200 while authenticated requests return **502**, and the proxy error log shows `upstream sent too big header while reading response header from upstream`. Because the config reaches the container as a single-file bind mount, an existing container that predates the block keeps serving the old bytes until it is recreated — which is exactly what `docker/archive/ensure_proxy_config.sh` enforces (see [[entities/self-hosted-web-deployment]]).

## Auth Decoupling (Supabase Cloud + Local Data)

The archive stack serves the **Data API only** — it does not run an Auth (GoTrue) service. Authentication remains on Supabase Cloud. The web app therefore uses two separate client families (see [[concepts/auth-db-client-separation]]):

- **Auth client** (`apps/web/src/lib/auth.ts`, `apps/web/src/lib/auth-client.ts`) → Supabase Cloud (`SUPABASE_AUTH_URL` / `VITE_SUPABASE_AUTH_URL`).
- **DB client** (`apps/web/src/lib/db.ts`) → the archive PostgREST endpoint (`ARCHIVE_DB_URL` / `VITE_ARCHIVE_DB_URL`, default `https://benchify-archive-db.clvg.uk`).

`assertValidAuthUrl` rejects any Auth URL containing `benchify-archive-db`, preventing `PGRST125` auth misrouting. Because Auth lives in the cloud while `chat_memories` lives in the archive DB, the `chat_memories.user_id` foreign key to the local `auth.users` stub was dropped (migration `20261030150000_decouple_chat_memories_auth_fk.sql`); cloud-authenticated user UUIDs are stored directly and RLS still enforces `auth.uid() = user_id`.

## Secondary MiniPC Edge Replica

A second node (`cv-minipc@minipc`) runs a streaming read-replica and edge gateway so read traffic and public ingress survive primary-workstation reboots and heavy autoresearch workloads. Full topology and operational runbooks live in [[entities/secondary-minipc-edge]].

- **`docker/archive/docker-compose.secondary.yml`** — `archive-db-replica` (standby attached to physical slot `minipc_standby_slot`), `archive-postgrest` (local read API), `archive-proxy` (port 3001), and `free-llm-proxy` (port 8086).
- **`docker/archive/nginx.secondary.conf`** — method-based routing: `GET`/`HEAD`/`OPTIONS` go to the local replica PostgREST; `POST`/`PUT`/`PATCH`/`DELETE` are proxied over Tailscale to the primary. If the primary is unreachable, mutations return a structured HTTP 503 JSON payload while all reads keep serving.
- **Lifecycle scripts** — `setup_primary_replication.sh` (replicator role, slot, `pg_hba.conf`), `bootstrap_replica.sh` (`pg_basebackup -R`), `promote_to_primary.sh` (`pg_ctl promote` + Nginx switch to local writes), and `deploy_secondary.sh` (rsync/SSH deployment).
- **Dual-connector Cloudflare Tunnel** — both machines run `cloudflared` against the same tunnel, so Anycast routes to the healthy connector with zero DNS propagation delay.
- **Replication credentials** — `REPLICATION_USER`, `REPLICATION_PASSWORD`, and `REPLICATION_SLOT` are generated by [[entities/rotate-secrets]] and injected via env interpolation (see [[concepts/env-based-secrets]]).

## Security & Row-Level Security (RLS)

- **Cryptographic JWT Authentication**: All PostgREST endpoints require valid HS256 JWT tokens with role claims. Unauthorized or unauthenticated requests are rejected with `HTTP 401 Unauthorized` (`PGRST301`).
- **Anon Role (`anon`)**: Used by frontend applications (`apps/web` and Netlify). Strictly constrained by PostgreSQL RLS to `SELECT` operations on public benchmark views and tables. Write operations (`INSERT`, `UPDATE`, `DELETE`) fail with permission error `42501`.
- **Service Role (`service_role`)**: Possesses `BYPASSRLS` privileges for automated pipelines, data ingestion, backfilling, and GitHub Actions CI tasks.
- **Replication Role (`replicator`)**: `REPLICATION LOGIN` only — can stream WAL but cannot read or mutate application tables directly.
- **WAF Best Practices**: Because serverless and CI runners (Netlify AWS instances, GitHub Actions runners) execute server-side API requests, Cloudflare Free "Bot Fight Mode" should be disabled for the domain `clvg.uk` to avoid blocking legitimate server-to-server TLS calls. Standard Cloudflare Rate Limiting rules can be applied if request throttling is required.

## Operational Verification

Verify the entire stack end-to-end using standard CLI tools:

```bash
# 1. Test local proxy health
curl -s -o /dev/null -w "%{http_code}\n" http://localhost:3001/rest/v1/

# 2. Test public Cloudflare tunnel endpoint with anon JWT
curl -s -H "apikey: $SUPABASE_ANON_KEY" \
     -H "Authorization: Bearer $SUPABASE_ANON_KEY" \
     "https://benchify-archive-db.clvg.uk/rest/v1/decisions?limit=1"

# 3. Test RPC execution (pgvector match_memories)
curl -s -X POST \
     -H "apikey: $SUPABASE_SERVICE_ROLE_KEY" \
     -H "Authorization: Bearer $SUPABASE_SERVICE_ROLE_KEY" \
     -H "Content-Type: application/json" \
     -d '{"query_embedding": [0.01, 0.02, 0.03], "match_threshold": 0.0, "match_count": 1}' \
     "https://benchify-archive-db.clvg.uk/rest/v1/rpc/match_memories"

# 4. Verify the MiniPC replica is in recovery (standby) mode
ssh cv-minipc@minipc \
  'docker exec market-bench-archive-db-replica psql -U postgres -d market_bench_archive -c "SELECT pg_is_in_recovery();"'
```

### Validate-First Deployment

Both deployers parse a changed proxy config inside the live container *before* anything is recreated, via `docker/archive/ensure_proxy_config.sh --validate-only <compose-file> <service> <container> <config>`. `deploy_secondary.sh` and `deploy_web.sh` call it as a pre-flight immediately before `docker compose up -d --build`, so a spec/image drift that makes compose recreate the proxy can never be the first thing to consume an unvalidated `nginx.conf`. The same helper then performs the real rebind (md5 compare → in-container `nginx -t` → `--no-deps --force-recreate` → md5 plus `running/restart-count 0` assertion) and refuses to recreate a container that exists but is not running, since a crash loop is a diagnosable failure rather than something to overwrite. Full semantics: [[entities/self-hosted-web-deployment]].

`deploy_secondary.sh` also fails closed on failover state: if the `.promoted` sentinel probe returns any status other than 0 (present) or 1 (absent) — ssh 255, DNS or Tailscale blip — it aborts instead of syncing standby routing blind, and its final read-health probe exits non-zero so a replica that is up but not answering is never reported as a completed deploy.

## Schema Parity & `search_path`

Migrations are applied manually to the primary; the standby receives DDL through WAL. Two failure modes recur because pgvector was relocated to the `extensions` schema:

- **PgBouncer-style signature drift (PGRST202)**: a stale `match_memories` definition without `filter_memory_types` makes every 4-argument engine call fail with `Could not find the function public.match_memories(...) in the schema cache`. Re-apply the function section of the migration rather than restarting PostgREST.
- **Missing `search_path` (42883)**: `CREATE OR REPLACE FUNCTION` without `SET search_path = public, extensions` leaves the `<=>` operator unresolvable at runtime (`operator does not exist: extensions.vector <=> extensions.vector`). Qualify the argument as `extensions.vector` and pin the search path on every `match_*` function.

After applying DDL, run `NOTIFY pgrst, 'reload schema';` on the primary. Because PostgreSQL physical streaming replication does not forward transactional `NOTIFY` events across standby instances (`PGRST_DB_CHANNEL_ENABLED: false`), the MiniPC PostgREST replica must be restarted to reload its schema cache. Deploy and restart via `./docker/archive/deploy_secondary.sh cv-minipc@minipc` (which executes `docker compose restart archive-postgrest` and verifies local read health). Verify with the 4-argument RPC probe above plus a `retrieve_for_decision()` call, which labels `ACADEMIC_PAPER` rows as `[ACADEMIC PRINCIPLE]`.

## Related

- [[entities/database]] — Schema definitions, table roles, and migration history
- [[entities/secondary-minipc-edge]] — MiniPC streaming replica, method-based routing, and failover runbooks
- [[entities/self-hosted-web-deployment]] — proxy rebind guard, header-buffer staleness, and the self-hosted web stack
- [[entities/rotate-secrets]] — secret generation including replication credentials
- [[concepts/env-based-secrets]] — env-var injection rules for the archive stack
- [[concepts/auth-db-client-separation]] — Auth (cloud) vs DB (archive) client split
- [[entities/tool-audit]] — Tool execution audit logging
- [[entities/daily-market-predictor]] — Market prediction pipeline consuming database storage
