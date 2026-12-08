---
tags: [conventions, config, secrets, environment, deployment]
category: concept
---

# Environment Variables Are For Secrets Only

A repository-wide convention: an environment variable exists to carry a **secret** (an API key, a token, a password) or a genuine **deployment difference** (a hostname that differs between the workstation and the edge). Everything else — search windows, quotas, retry counts, retention periods, feature gates — is a named constant in code, next to the code that reads it.

## Why

A tuning knob in `.env` costs more than a constant:

- **It is invisible at review time.** A constant appears in the diff beside its reader; an `.env` line appears in a file nobody reviews.
- **It fails silently.** A missing or mistyped variable falls back to a default, and the default is usually the safe-looking one — the feature stays off and nothing reports it. A constant cannot be mistyped at runtime.
- **It drifts per host.** `apps/engine/.env` is rsynced from the workstation to the MiniPC by `docker/archive/deploy_secondary.sh`, and container environment is fixed at create time — so a knob changed on the host is either overwritten by the next deploy or ignored until the container is recreated. Neither failure is loud.
- **It is hard to test.** Tests patch module attributes; a variable parsed inside a function needs a new test for every default it might take.

## The Monid case (worked example)

The Monid free-tier news lane (`apps/engine/ingest/monid_news.py`) shipped with four environment names and kept one:

- `MONID_API_KEY` — **kept**. A secret, and the only value that differs between a workstation and the edge.
- `MONID_NEWS_RECENCY_MINUTES` — removed, became `DEFAULT_RECENCY_MINUTES = 720` beside its `MAX_RECENCY_MINUTES = 1200` bound. It also had a duplicate constant in `core/config.py` that the reader never imported, so the file advertised a knob that did nothing.
- `MONID_API_BASE_URL` — removed, became `MONID_API_BASE`. No deployment needs to point the lane at another host.
- `MONID_INGEST_ENABLED` — removed. Its default was "off", and its only real effect was to make "not deployed" and "silently disabled" indistinguishable. Presence of the key is the switch; the runtime stop is a row in `monid_lane_state`, changed with SQL and no deploy.

## How to apply it

- Ask "is this a secret, or does it differ between hosts?" If neither, it is a constant.
- Give a constant a test that pins the behaviour, not the number.
- When a runtime switch is genuinely needed, prefer state that changes without a deploy (a database row) over a variable read only at container create.
- If an existing variable is a tuning knob, fix the one reader instead of adding a second.

## Related

- [[entities/intraday-news]]
- [[entities/secondary-minipc-edge]]
- [[concepts/agents]]
