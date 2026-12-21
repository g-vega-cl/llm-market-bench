---
tags: [operations, infrastructure, deploy, cloudflare, failover, credentials]
category: entity
---

# Open operations follow-ups

The infrastructure work that is **not** automatable by an agent: steps that need a password, a
console, or an owner decision. Everything here is pending; completed items are deleted, not struck
through (see [[SCHEMA]]). The self-hosted front door itself is described in
[[entities/self-hosted-web-deployment]]; the replica topology in
[[entities/secondary-minipc-edge]].

## Blocked on credentials or console

### 1. The second value from the leaked note still needs replacing

Two values from one note were written in plain text into a chat log: its `sudo` line, and a
human-chosen login password written above it. The sudo half is closed — reset on the console on
2026-12-03, `passwd -S cv-minipc` confirms it, and the operator confirmed the new value is not the
leaked one. `passwd cv-minipc` also retired the other line on the MiniPC itself.

What is left is the nature of that second value: it is a person-chosen password, not a service
credential, so there is no key to revoke and no host to rotate it on. The exposure is reuse — every
other account where that same password is still the login has to be changed individually, and the
replacement belongs in a password manager rather than another plaintext note.

Access model worth remembering: `cv-minipc` is in the `sudo`, `docker` and `lxd` groups, and `docker`
membership is root-equivalent, so the sudo password was never the boundary — the SSH key and the
docker socket are. That also means root is reachable without a console, which is how the password was
reset in the first place:

```bash
ssh -t cv-minipc@minipc 'docker run --rm -it -v /:/host alpine chroot /host passwd cv-minipc'
```

Prefer key-based access so the sudo password is only needed for `visudo`-level changes.

## Owner decisions

### 2. `/strata/` returns 502 on the archive proxy

`docker/archive/nginx.conf` routes `location /strata/` to `http://172.17.0.1:8080/`, and nothing
listens on that port, so the route answers 502. It is unrelated to the proxy-rebind work, but it
masks genuine upstream errors. Decide: restore the Strata service behind that port, or delete the
location block so a missing upstream is visible as a 404 rather than a fake gateway error.

### 3. Failover is incomplete for Strata

Two gaps make a MiniPC promotion partially non-functional:

- `docker/archive/nginx.secondary.conf` has **no** `/strata/` location, so after a promotion
  `/strata/*` falls into `location /` (PostgREST) and 404s.
- `docker/archive/docker-compose.secondary.yml` hardcodes
  `STRATA_BASE_URL=http://primary-workstation:3001/strata/v1` for `free-llm-proxy` and
  `live-spy-trader`, so those services keep calling the dead workstation. (The former recipe-worker service was removed in December 2026.)

Decide between running Strata locally on the MiniPC and documenting `/strata` as unavailable during
failover.

## Housekeeping

- `wiki/concepts/code-hotspots.md` is regenerated only when `verify.sh` runs with `--hotspots` (not on default `--fast` or plain verification runs); excluding accidental regenerations from feature commits keeps diffs clean.
- `cloudflared` is pinned to 2026.11.2 on both Fedora and the MiniPC, while upstream latest is
  2026.12.0. Bump both connectors together rather than letting one host drift ahead, and fetch a
  versioned release URL instead of `releases/latest` so the pin stays explicit.

## Related

- [[entities/self-hosted-web-deployment]] — the proxy, deployer, and rebind guard these items touch
- [[entities/secondary-minipc-edge]] — replica topology, promotion and demotion procedure
- [[concepts/hybrid-database-archival]] — primary/archive database split
