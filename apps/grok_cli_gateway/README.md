# Grok CLI gateway

An OpenAI-compatible HTTP face over the `grok` CLI (Grok Build, formerly the
Cursor CLI), so the free-llm proxy can route to a Grok **Plus** seat's included
weekly pool instead of a metered API.

It exists because two facts do not fit together:

- `api.x.ai` keys are billed per token from a separate Console ledger. A Plus
  subscription never refills that ledger, so an API key is not "free" in any
  sense.
- The plan's included usage is only reachable through account-authenticated
  surfaces — Grok, Grok Bot, and Grok Build. The CLI is the only one that can be
  driven from a server.

## Shape

```
client → free-llm-proxy (:8086) → this gateway (:8788) → grok -p → Grok Build
```

The proxy speaks OpenAI HTTP, so the gateway is just another provider row. All
the awkwardness (subprocess, login state, 300MB RSS, sandboxing) stays here.

## Endpoints

| Method | Path | Notes |
| --- | --- | --- |
| `POST` | `/v1/chat/completions` | JSON or SSE (`"stream": true`) |
| `GET` | `/v1/models` | Parsed live from `grok models`, filtered to the allowlist |
| `GET` | `/health` | Unauthenticated liveness |

Every route except `/health` requires `Authorization: Bearer $GROK_GATEWAY_TOKEN`.

## Rules the code enforces

- **No metered auth path.** `XAI_API_KEY`, `CURSOR_API_KEY` and friends are
  stripped from the child environment, so the CLI can only use the cached plan
  login in `~/.grok/auth.json`.
- **Sandboxed, non-writing runs.** Each request gets its own directory under
  `GROK_GATEWAY_SANDBOX`, passed as `--cwd`; `--permission-mode plan` and
  `--disallowed-tools` remove terminal, write, patch, delete and subagent tools.
  `--disable-web-search` keeps a chat turn from browsing.
- **Prompt off argv.** The prompt is written to a `0600` file and passed with
  `--prompt-file`, so it never shows up in `ps`.
- **Honest usage.** Token counts come from the CLI's own `usage` event, and the
  reasoning count is passed through as `completion_tokens_details`.
- **Fail closed.** Unknown models, tools, `n > 1` and image parts are rejected
  with 400 rather than silently degraded. Quota/rate-limit stderr maps to 429 so
  the proxy cools the provider down; other CLI failures are 502; the deadline is
  504. Nothing is retried here.
- **Sampling knobs are advisory.** `temperature`, `top_p`, `stop`,
  `max_tokens`/`max_completion_tokens` are accepted for compatibility and
  ignored: a plan seat exposes no such controls, and the CLI has no flag for
  them. `max_output_tokens` in `providers.json` still clamps what the proxy
  *sends*, but the gateway cannot enforce it — treat it as documentation.
- **One run at a time** by default (`GROK_GATEWAY_MAX_CONCURRENT=1`): each
  process peaks near 300MB and spends plan usage.

## Configuration

| Variable | Default | Meaning |
| --- | --- | --- |
| `GROK_GATEWAY_TOKEN` | — (required) | Bearer token the proxy presents |
| `GROK_BIN` | `grok` | Absolute path recommended under systemd |
| `GROK_GATEWAY_HOST` | `127.0.0.1` | Use the docker bridge address (`172.17.0.1`) so the proxy container can reach it — `providers.json` points at `host.docker.internal`, which the proxy's compose maps to that same address |
| `GROK_GATEWAY_PORT` | `8788` | Listen port |
| `GROK_GATEWAY_SANDBOX` | `~/.local/share/grok-cli-gateway/sandbox` | Per-run working directories |
| `GROK_GATEWAY_TIMEOUT_SECONDS` | `40` | Whole-run deadline; must stay under the proxy's 45s paid-attempt budget |
| `GROK_GATEWAY_QUEUE_TIMEOUT_SECONDS` | `5` | How long a request waits for the single slot before 429 |
| `GROK_GATEWAY_MAX_CONCURRENT` | `1` | Parallel CLI processes |
| `GROK_GATEWAY_MODELS` | `grok-4.7,grok-4.6,grok-4.5,composer-2.5` | Allowlist |
| `GROK_GATEWAY_DEFAULT_MODEL` | first of the allowlist | Model for `auto`/empty |
| `GROK_GATEWAY_MODELS_TTL_SECONDS` | `600` | `/v1/models` cache |

## Install

```bash
cd ~/Documents/Code/llm-market-bench/apps/grok_cli_gateway
# 3.14: pydantic-core has no cp315 wheels, so a 3.15 interpreter builds from
# source and needs a Rust toolchain for no reason.
uv venv --python 3.14 .venv && uv pip install --python .venv/bin/python -r requirements.txt

mkdir -p ~/.config/grok-cli-gateway
printf 'GROK_GATEWAY_TOKEN=%s\n' "$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')" \
  > ~/.config/grok-cli-gateway/env
chmod 600 ~/.config/grok-cli-gateway/env
printf 'GROK_GATEWAY_HOST=172.17.0.1\nGROK_BIN=%s/.local/bin/grok\n' "$HOME" \
  >> ~/.config/grok-cli-gateway/env

mkdir -p ~/.config/systemd/user
cp deploy/grok-cli-gateway.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now grok-cli-gateway
```

The CLI itself must be installed and signed in on the same host:

```bash
curl -fsSL https://x.ai/cli/unified/install.sh | bash
grok login --device-auth   # choose "Sign in with Grok"
grok about                 # Subscription Tier should read Plus
```

## Verify

```bash
set -a; . ~/.config/grok-cli-gateway/env; set +a
curl -s localhost:8788/health
curl -s localhost:8788/v1/models -H "Authorization: Bearer $GROK_GATEWAY_TOKEN" | jq -r '.data[].id'
curl -s localhost:8788/v1/chat/completions -H "Authorization: Bearer $GROK_GATEWAY_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"model":"grok-4.7","messages":[{"role":"user","content":"Say pong"}]}' | jq
```

Then through the proxy: `model: "grok-plan/grok-4.7"`, or `model: "auto-go"` once
the cheaper paid providers have failed.

## Cost and latency, measured

On the workstation, a three-word answer took **5.8s wall** (2.4s of it API time)
and **~300MB RSS**, with **~7.2k prompt tokens** of harness overhead even for
"pong". That overhead is plan usage, not card spend — but it is why this is tier
4 in `auto-go` and never a free alias. Running out of pool is a 429 here, which
the proxy treats as a cooldown.
