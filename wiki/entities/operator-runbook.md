---
tags: [operations, runbook, recovery, backup, failover, credentials, infrastructure]
category: entity
---

# Operator Runbook

How this system is rebuilt, failed over and restored by one person. Written so that someone with the
repository and no prior context can put it back together — including the operator six months
from now, who will have forgotten all of it.

**Redaction rule:** this page describes *how*, never *what*. No addresses, UUIDs, account names, key
IDs, tokens or home paths appear here; those live in the env files on the workstation. Nothing is
escrowed anywhere else — see *What is not covered*. A test enforces
this (`apps/engine/tests/test_operator_docs.py`), and the wiki secret scanner runs over it on every lint.
Placeholders: `<minipc-host>`, `<tunnel-uuid>`, `<gpg-key-id>`, `<operator-email>`, `<secret-path>`.

## Hosts and roles

| Host | Role | Notes |
|---|---|---|
| Workstation (`fedora`) | PostgreSQL primary, Docker host, Hermes gateway and cron, nightly backup runner | Always on; holds `/mnt/docker-data` on the external drive |
| MiniPC (`cv-minipc@<minipc-host>`) | Streaming standby, public edge, 24/7 workers | Ubuntu; reached over Tailscale; no passwordless sudo |

The MiniPC is the public edge: it terminates the edge proxy and routes writes back to the primary over
the tailnet. That means a workstation reboot does not take the site down, and a MiniPC failure does not
lose the database.

## Container and port map

Workstation (`docker/archive/docker-compose.yml`, plus the proxy stack):

| Service | Published | Purpose |
|---|---|---|
| `archive-db` | 5433 → 5432 | PostgreSQL 15.4 + pgvector primary |
| `archive-postgrest` | internal 3000 | REST layer over the primary |
| `archive-proxy` | 3001 → 80 | Nginx: routes writes to PostgREST, `/api/tape/*` to the trader |
| `web-app` | internal 3000 | TanStack Start SSR app |
| `web-proxy` | 3005 → 80 | Nginx in front of the SSR app |
| `free-llm-proxy` | 8086 | OpenAI-compatible model proxy |
| `proxy-probe` | 8087 | Hand-run probe container, not in any compose file (see *Known gaps*) |

MiniPC (`docker/archive/docker-compose.secondary.yml`):

| Service | Purpose |
|---|---|
| `archive-db-replica` | Streaming standby of the primary |
| `archive-postgrest` | REST over the replica (reads) |
| `archive-proxy` | Edge front door; writes forwarded to the primary |
| `free-llm-proxy` | Secondary model proxy instance |
| `proxy-db-maintenance` | Trim and compact the proxy audit database |
| `live-spy-trader` | Trader console with SSE tape, daily SPY/TLT session lanes, and systematic hooks |
| `trade-broadcast` | Drains the trade feed to Telegram and Discord |
| `mtm-loop` | 5-minute mark-to-market quote refresh for held portfolio tickers |
| `workflow-dispatcher` | Fallback GitHub Actions workflow dispatcher (dispatches inside `[slot+2m, slot+12m)` if Fedora primary missed a slot) |
| `web-app` | SSR app instance |
| `web-proxy` | Edge proxy for the SSR app |

## Deploy and verify

```bash
docker/archive/deploy_secondary.sh     # rsync main checkout to the MiniPC; refuses a dirty synced path; fast-forward main first
docker/archive/deploy_web.sh           # web image + compose up; normally run by the deploy timer
docker/archive/watch_web_deploy.sh     # watches origin/main and calls deploy_web.sh
```

`deploy_web.sh` reads environments from `<secret-path>` rather than the working tree, and runs from a
clean clone (the "deploy repo") so a dirty checkout cannot leak into production. Verify a deploy by
comparing the running image's commit with `origin/main`, not by trusting the timer.

## Failover: promote the replica

1. Stop the primary's database container (or confirm it is gone).
2. On the MiniPC: `docker/archive/promote_to_primary.sh` — unfreezes the standby and repoints the edge
   proxy's write route at the local database.
3. Verify: a write through the edge proxy reaches the promoted node, and `/api/tape/*` still answers.
4. **Do not** restart the old primary as a primary. It must be rebuilt as a standby with
   `docker/archive/bootstrap_replica.sh` or it will fork the timeline and cause split-brain.

## Restore from backup

```bash
DUMP=/mnt/docker-data/backups/market_bench_archive/market_bench_archive-<stamp>.dump.zst.gpg
gpg --decrypt "$DUMP" | zstd -d | docker exec -i market-bench-archive-db pg_restore -U postgres -d market_bench_archive
```

`market-bench-archive-db` is the **container** name; `archive-db` is only the compose service. `docker
exec` takes a container, so a service name there fails with "no such container" — the one moment you
cannot afford it.

Rules that matter:

- Restore into an **empty** database. A restore over a populated one produces a partial mix that looks
  plausible and is not.
- Create the roles `anon`, `authenticated` and `service_role` **before** restoring, or every grant and
  policy in the dump is skipped and the restored database comes up unprotected while every row arrives.
- Verify with `scripts/verify_restore.py` against `docker/archive/backup/expected_objects.json`: object
  counts and data recency, not row counts.
- `scripts/restore_drill.sh --latest` does exactly this in a throwaway cluster every Sunday and is the
  proof that the newest dump is usable.

## Credential inventory

Paths only; the values are in the files themselves.

| Path | Holds |
|---|---|
| `<secret-path>` (repo root `.env`) | Shared service keys |
| `<secret-path>` (apps/engine/.env) | Broker keys, Telegram bot token and chat id, model provider keys |
| `<secret-path>` (apps/web/.env) | Public runtime config, analytics key, Turnstile |
| `<secret-path>` (apps/free_llm_proxy/.env) | Upstream provider keys for the proxy |
| `<secret-path>` (apps/ibkr-proxy/.env) | Broker bridge credentials |
| `<secret-path>` (docker/archive/.env) | Postgres superuser, PostgREST role, tunnel token |
| `<secret-path>` (`~/.config/benchify/archive.env`) | Production env the web deployer prefers |
| `<secret-path>` (`~/.hermes/.env`) | Hermes provider keys |
| `<secret-path>` (`~/.config/benchify/ops.env`) | `TELEGRAM_OPS_*` — the bot and chat the backup jobs alert to (never the trade feed) |
| `<secret-path>` (`~/.config/rclone/rclone.conf`) | Personal Drive remote (not used by the backup) |

Rotation: every one of these can be reissued by its provider. None is needed to *read* the backups —
that needs the gpg key `<gpg-key-id>`, whose secret half lives only in `~/.gnupg` on this workstation.
**There is no copy of it anywhere else.**

## External accounts and recovery

| Account | Holds | Recovery |
|---|---|---|
| Cloudflare | Both domains, DNS, the tunnel `<tunnel-uuid>`, **and** the registrar | `<operator-email>` + 2FA; codes on the paper card |
| GitHub | The repo and its Actions secrets | `<operator-email>` + 2FA |
| Supabase | Cloud auth project (users, sessions) | `<operator-email>` |
| Alpaca | Two paper accounts (primary, secondary) | `<operator-email>` |
| Telegram | Two bots: the public trade feed, and the dedicated ops bot that DMs backup alerts | BotFather, from the operator account |
| Discord | Trade-feed webhook | Server admin |
| PostHog | Analytics project | `<operator-email>` |
| Tailscale | The tailnet joining both hosts | `<operator-email>` |

One concentration worth naming: the same Cloudflare account holds both domains, the DNS, the tunnel and
the registrar. Losing that account loses ingress and both domains at once.

## Scheduled work

| Where | What | When |
|---|---|---|
| Workstation, Hermes | 10 cron jobs (8 enabled): research slots, trade-feed digest, session-close checks | Market hours, plus a 01:48 digest |
| Workstation, systemd | `backup-dump.timer` | 00:00 daily |
| Workstation, systemd | `backup-watch.timer` | 09:00 daily |
| Workstation, systemd | `backup-drill.timer` | Sunday 04:00 |
| Workstation, systemd | `benchify-web-deploy.timer` | every minute (deploys on new `origin/main`) |
| Workstation, systemd | `llm-bench-proxy-db.timer` | 00:24 daily |
| Workstation, systemd | `llm-bench-qmd-garden.timer`, `llm-bench-janitor.timer` | hourly-ish housekeeping |

Hermes runs **only** on the workstation: losing it stops all cron jobs and the alerting with them.

## Checklist: the workstation is gone

1. Buy or borrow hardware; install Fedora; create the operator user with sudo.
2. Install Docker Engine + compose plugin; `usermod -aG docker`; `loginctl enable-linger`.
3. Install Tailscale, `tailscale up`, authorise the node from the admin console; confirm the MiniPC is
   reachable.
4. Clone the repository and check out the commit the newest backup was taken against.
5. Reissue every credential in the inventory above from its provider, write the `.env` files, reinstall
   Hermes with `~/.hermes/.env`. With no kit to copy from this is the slow step: budget an hour.
6. Re-attach the external drive; `sudo mkdir -p /mnt/docker-data/backups/market_bench_archive`; chown to
   the operator; `sudo setfacl -m u:<operator>:x /mnt/docker-data` (the mount root is `0710 root:root`,
   so creating the directory is not enough).
7. Restore the newest dump into a fresh database; run `scripts/verify_restore.py`.
8. Bring up `docker/archive/docker-compose.yml`; promote or re-seed the replica; verify a write and a
   read through the edge.
9. Re-enable the timers and the Hermes cron jobs; rewrite `deliver: origin` jobs to a durable channel.

## Checklist: the MiniPC is gone

1. Reinstall Ubuntu; Docker; Tailscale; cloudflared.
2. Run `docker/archive/bootstrap_replica.sh` to re-seed the standby from the primary.
3. `docker/archive/deploy_secondary.sh` to restore the edge stack; confirm the tunnel reconnects.
4. Confirm the edge proxy forwards writes to the primary and serves reads locally.

## Checklist: both hosts are gone

This is the case the design does not cover: the dumps survive on the drive, the key that opens them
survives nowhere. Read *Known gaps* before spending an hour here.

1. Attach the drive. The `market_bench_archive-*.dump.zst.gpg` files are intact; the repository, the env
   files, the gpg private key and all Hermes state are gone with the hosts.
2. Work the two checklists above in order: workstation first, because the database is the thing that
   cannot be recreated.
3. Reissue every credential from its provider — including the bot token and the trade-feed webhook — so
   the alerts and the feed come back.
4. Point DNS back at the new origin; verify `benchify.dev` returns 200.

Step 5 of the workstation checklist ends in front of an unreadable file. Nothing on the drive can be
decrypted without a copy of the private key that exists outside both hosts, and today none does.

## Recovery time objective

t0 = first human aware of the loss. t1 = `benchify.dev` returns 200 and the ten largest tables match the
recorded counts. Hardware, ISP and Supabase-unpause are inside the window; shipping hardware is not.
Target **≤ 4 hours**, measured once on clean hardware and recorded here.

Measured: _not yet performed_.

## Known gaps

- **No key escrow.** The gpg private key exists only in `~/.gnupg` on the workstation. Lose that host and
  every dump on the drive becomes 173 MB of noise. This is the cost of shipping no recovery kit.
- `proxy-probe` is a hand-run container whose config bind-mounts a gitignored file; it cannot be
  recreated from the repository.
- Hermes has no standby host, so the cron fleet dies with the workstation.
- The nightly dump lives on the same physical drive as the database. It protects against logical damage,
  not against the drive failing.
- No successor is named. If the operator is unavailable, nobody knows this page exists.

## Related

- [[entities/secondary-minipc-edge]] — the replica and edge this runbook fails over to
- [[concepts/hybrid-database-archival]] — the database and replication design
- [[entities/self-hosted-web-deployment]] — the web deploy pipeline
- [[entities/free-llm-proxy]] — the model proxy that both hosts run
