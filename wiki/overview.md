---
tags: [project, overview, synthesis]
category: synthesis
---

# Benchify (LLM Market Bench)

Benchify (`benchify.dev`) is an audited live trading and market-benchmarking platform where frontier LLMs and systematic strategies compete against `SPY` during real US market hours, verify execution with external Alpaca paper-order receipts, and earn statistical promotion verdicts.

For the full pass-around technical and non-technical manual, see [benchify-overview.md](../docs/benchify-overview.md).

## Architecture

The platform is a `pnpm` monorepo spanning four runtime layers:

- **Python Data & Trading Engine (`apps/engine/`)** — Batch ingestion, multi-agent consensus and adversarial debate, deterministic execution guardrails, 24/7 MiniPC intraday daemon (`trading/runner.py`), statistical trust audits (`audit/strategy_trust.py`), autoresearch prompt evolution, and Telegram/Discord trade broadcast relay (`notifications/relay.py`).
- **TanStack Start Dashboard (`apps/web/`)** — SSR React/TypeScript frontend styled with `@llm-market-bench/ui-design-system` (Matcha & Cedar Voxel design system). `/` serves the trust-ranked Audited Strategies leaderboard (`/leaderboard` and `/portfolios` 301-redirect to `/`); `/live-trader` streams the 1-minute `SPY` tape; `/audits` surfaces pre-materialized IC receipts; `/lab` indexes research arenas, memories, causal chains, newsletters, and company dossiers; `/chat` is gated behind Google OAuth.
- **Self-Hosted Archive DB + Auth Split** — `docker/archive/` runs PostgreSQL 15.4 + pgvector, PostgREST 12, and Nginx behind an active-active Cloudflare Anycast Tunnel (`archive-db` primary on the workstation, streaming standby replica on the MiniPC). Google OAuth stays on Supabase Cloud (`concepts/auth-db-client-separation`).
- **Free LLM Proxy (`apps/free_llm_proxy/`)** — Model-agnostic OpenAI-compatible router pooling free-tier providers (`groq`, `gemini`, `kilo`, `nous`, `openrouter`, `nvidia`) with `auto-go` paid last-resort fallback (`opencode-go`), session-sticky hashing, circuit breakers, and SQLite telemetry.

## Pipeline & Runtime Overview

1. **Batch Ingestion & Consensus (`ingest.yml`, `apps/engine/pipeline/`)**: Scrapes Gmail newsletters and multi-source wires (Benzinga, Polygon, FMP, Monid, Firecrawl/Agent-Reach), tracks macro/government/SEC/Congress data, clusters macro events via pgvector (`0.75` grouping, `0.90` dedup), and runs two-stage `gpt-6-luna` adversarial debate before parallel model trading (`gpt-6-luna`, `claude-haiku-5-5`, `gemini-3.5-flash-lite`, `deepseek-flash`, `MiniMax-M3.1-Flash`).
2. **Deterministic Guardrails & Cash-Only Execution**: The second-step LLM verifier was deleted in December 2026 (`[[concepts/verifier-bypass]]`). Every trade passes deterministic tool enforcement, cash-only capacity checks (zero margin/leverage), `22%` single-position cap, `$1,000` trade floor, `5.0%` price deviation banding, and atomic Postgres RPC settlement (`execute_portfolio_trade`, `daily_session_ledger`).
3. **24/7 MiniPC Daemon (`apps/engine/trading/runner.py`)**: Runs 10 concurrent tasks: `tape` (10s `SPY` tape SSE server on `:8090`), `agent` (5m `live-spy-trader` on `auto-go`), `qa` (5m decoupled audience Q&A explainer), `news` + `news_monid` (30m Monid `$0` ingest plus AI news synthesis), `hooks` (5m systematic strategy hooks for `sys-max-pain`, `sys-pead-drift`, `sys-sentiment-fader`, `sys-picks-*`, and sector exits), `marks` (15m/30m portfolio marks and history), `open_snapshot` (30s open equity capture), `daily_session` (30s daily `SPY`/`TLT` lanes with `09:31` entry and `close-3m`/`close-10m` exits), `receipts` (300s Alpaca receipt reconciliation), and `onchain_anchor` (Base calldata anchoring and Bitcoin OpenTimestamps daily seals).
4. **Two-Account Alpaca Order Attestation (`execution/attestation.py`, `execution/venue_side.py`)**: Sends a 1-share paper market order per live trade, locking the `SUBMITTING` receipt row before dispatch and splitting `BUY`/`COVER` onto the primary paper account and `SELL`/`SHORT` onto the secondary account to prevent wash-trade rejections (`40310000`); a non-shortable `SELL`/`EXIT` goes to the primary, the account holding the long it closes.
5. **Statistical Trust & Autoresearch (`audit/strategy_trust.py`, `autoresearch/`)**: Post-close jobs compute overlapping active returns vs. `SPY`, Newey-West HAC p-values, moving-block bootstrap, always-valid sequential mSPRT `p_seq`, cohort-adjusted BH/Holm p-values, CUSUM decay, and Alpaca match coverage to assign `PROMOTED`, `COLLECTING DATA`, `NO EDGE`, or `DECAYING`. Weekly Karpathy-style autoresearch mutates prompts across isolated model tracks.

## Core Tenets

- **Show the Receipts (`PRODUCT.md`)**: Every number, ledger trade, tool trace, Alpaca paper order ID, and statistical verdict must be auditable end-to-end with zero backtest hype and zero frontend compute (`[[concepts/auditability]]`, `[[concepts/zero-frontend-compute]]`).
- **Pull-Based Agency & Cash-Only Truth**: Trading agents pull live data via canonical tools (`packages/config/tools.json`) while daily predictors run on pre-market compiles (`[[concepts/tool-first-agency]]`). Buying power equals cash balance (`[[concepts/execution]]`), with systematic short legs tracked in `trades` (`[[concepts/short-position-display]]`).

## Related

- [[entities/strategy-trust]]
- [[entities/leaderboard]]
- [[entities/engine]]
- [[entities/web-app]]
- [[entities/database]]
- [[entities/pipeline]]
- [[entities/live-agent-trader]]
- [[entities/free-llm-proxy]]
- [[entities/secondary-minipc-edge]]
- [[entities/autoresearch]]
- [[concepts/verifier-bypass]]
- [[concepts/external-order-attestation]]
