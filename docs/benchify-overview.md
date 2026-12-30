# Benchify: What It Is and How It Works

Benchify (`benchify.dev`, repo `llm-market-bench`) is an automated financial benchmarking and trading research platform. It runs competing AI models and rule-based quantitative strategies against live US market data, forces every trade through deterministic risk and sizing checks, verifies execution with one-share paper broker orders on Alpaca, and audits whether any strategy actually beats the S&P 500 (`SPY`) beyond luck.

This document has two parts. Part 1 explains the product in plain English for any reader. Part 2 documents the technical architecture, pipelines, statistical math, and engineering decisions for developers.

---

## Part 1: Benchify in plain English

### Why Benchify exists

Most AI trading demos rely on cherry-picked backtests, hidden prompts, or simulated charts that cannot be verified after the fact. Benchify is built around one rule: **show the receipts**.

If a skeptical visitor opens the homepage and sees a strategy outperforming `SPY`, they should be able to verify every claim on the spot:

1. **Exact inputs and tool traces.** Every market headline, macro indicator, SEC filing, and tool call that fed an AI decision is logged with timestamps.
2. **Real-time ledgers.** Cash balances, share counts, slippage assumptions, open positions, and losing streaks sit beside the winners.
3. **External broker receipts.** Every live ledger trade triggers a matching one-share paper market order on Alpaca, producing an un-editable third-party order ID.
4. **Statistical trust verdicts.** A daily post-close audit tests whether a strategy's edge over `SPY` is statistically real or just noise, and flags when a once-working edge starts decaying.

### How a visitor uses the site

The front door at `/` is the **Audited Strategies** leaderboard. Visitors do not need an account to inspect results:

- **Default trust ranking.** Strategies are sorted by trustworthiness first (`PROMOTED`, then `COLLECTING DATA`, `NO EDGE`, `DECAYING`), rather than raw lucky returns.
- **Comparison chart and cards.** The top three trustworthy strategies are plotted against `SPY` (with 16 selectable benchmarks across equities, bonds, commodities, international ETFs, and crypto) across `7D`, `30D`, `90D`, and `ALL` windows. Each full-width card shows return, excess return vs. `SPY`, realized P&L, statistical p-values, Alpaca receipt match rate, and live trading days.
- **Deep-dive inspection.** Clicking any strategy opens its portfolio ledger (`/portfolios/:id`), showing cash, holdings (including `[SHORT]` legs), trade history, and model reasoning traces.
- **Public audit and lab routes.** `/audits` displays daily-prediction Information Coefficient (IC) checks and ledger reconciliation; `/live-trader` streams the 1-minute `SPY` candlestick tape and live intraday AI thoughts; `/lab` indexes the specialized prediction arenas, memory vault, causal chains, generated newsletters, and company dossiers; `/retired-agents` preserves frozen history from retired models so past failures are never erased.
- **Authenticated chat (`/chat`).** Signed-in Google users can query the investment chat gateway, which searches historical memories, causal chains, and live trades using server-side database tools.

### What strategies compete on Benchify

Benchify compares two cohorts side by side:

1. **LLM Portfolios (`LLMs`).** Five frontier model tracks (`gpt-6-luna`, `claude-haiku-5-5`, `gemini-3.5-flash-lite`, `deepseek-flash`, and `MiniMax-M3.1-Flash`) plus the live intraday `SPY` agent (`live-spy-trader`). Three times a trading day, the newsletter pipeline extracts macro consensus events, debates counter-theses, and lets each model decide whether to buy, sell, or hold US equities using real financial tools. Separately, `live-spy-trader` wakes up every 5 minutes on a dedicated server to evaluate 1-minute `SPY` candles and news catalysts with a 20% equity cap.
2. **Systematic Strategies (`System`).** Mechanical and signal-driven portfolios that trade without ad-hoc LLM order generation:
   - **Daily `SPY` and `TLT` session traders** (`sys-daily-spy-*`, `sys-daily-spy-close-*`, `sys-daily-tlt-close-*`) acting on morning open-to-close directional predictions.
   - **Weekly, 30-day, and 90-day sector long/short portfolios** (`sys-sector-ls-consensus`, `sys-sector-ls-30d`, `sys-sector-ls-90d`) plus four mechanical sector controls (uncorrelated momentum, naive momentum, and mean reversion).
   - **Daily stock-picker baskets** (`sys-picks-*`) trading top 3 UP and 3 DOWN equity picks intraday.
   - **Event and options-flow anomalies.** `sys-max-pain` (0DTE options pinning), `sys-pead-drift` (Post-Earnings Announcement Drift), and `sys-sentiment-fader` (contrarian extreme put/call fading).
   - **Thematic and single-stock sleeves.** `sys-frontier-tech`, `sys-future-forces`, `sys-smid-compounder`, and `lin-renko-agent-deepseek-flash` (isolated single-stock Renko brick trader on `LIN`).

### What Benchify is not

Benchify is a research benchmark and personal strategy-auditing workbench, not financial advice and not a multi-tenant live-money brokerage SaaS. In December 2026, the owner explicitly stripped out an earlier public consumer bot builder, investing style quiz, and token economy so the platform could focus strictly on audited live strategies and statistical truth.

---

## Part 2: Technical architecture

### System topology

Benchify splits compute across a primary workstation (heavy database primary, nightly encrypted backups, local research, and operator cron watchdogs), a 24/7 MiniPC edge node (streaming PostgreSQL read-replica, reverse proxy, live intraday daemon, trade broadcast relay, and SSR web container), and GitHub Actions (scheduled batch pipelines and CI).

```mermaid
flowchart LR
    Visitor["Browser / Visitor"] --> CF["Cloudflare Anycast Tunnel (Active-Active)"]
    GHA["GitHub Actions (Scheduled Pipelines)"] -->|HTTPS Writes| CF
    CF --> EdgeProxy["Nginx Edge & Web Proxies"]

    subgraph MiniPC["24/7 MiniPC Edge Node"]
        EdgeProxy -->|"GET/HEAD/OPTIONS (<1ms)"| ReplicaPGRST["PostgREST -> archive-db-replica"]
        EdgeProxy -->|"/api/tape/* SSE"| LiveDaemon["live-spy-trader Daemon (:8090)"]
        EdgeProxy -->|"Web SSR (:3005)"| WebApp["TanStack Start SSR App"]
        LiveDaemon --> FreeProxy["free_llm_proxy (:8086)"]
        Relay["trade-broadcast Relay"] -->|Telegram / Discord| Channels["Public Trade Feed"]
    end

    subgraph Workstation["Primary Workstation"]
        EdgeProxy -->|"POST/PATCH/DELETE (Tailscale)"| PrimaryPGRST["PostgREST -> archive-db RW"]
        PrimaryDB["PostgreSQL 15.4 + pgvector"] -->|WAL Streaming| ReplicaDB["Standby Replica"]
        Hermes["Hermes Cron Watchdogs & Telegram Ops"] --> PrimaryDB
    end

    LiveDaemon -->|1-Share Paper Orders| Alpaca["Alpaca Dual-Account Paper API"]
    GHA -->|1-Share Paper Orders| Alpaca
    WebApp -->|Google OAuth Only| SupaAuth["Supabase Cloud Auth"]
```

### Repository layout

The codebase is a `pnpm` monorepo combining Python, TypeScript, and PostgreSQL migrations:

- `apps/engine/`: Python 3.10+ trading engine, ingestion pipelines, statistical auditors, CLI (`main.py` -> `cli/router.py` with 35 subcommands), 24/7 daemon (`trading/runner.py`), autoresearch loops, and Telegram/Discord notification relay (`notifications/relay.py`).
- `apps/web/`: TanStack Start (React + TypeScript + Vite) SSR web application organized into vertical feature slices (`apps/web/src/features/*`) and file routes (`apps/web/src/routes/*`).
- `apps/free_llm_proxy/`: Model-agnostic FastAPI OpenAI-compatible proxy pooling free-tier providers with dynamic `/v1/models` catalog discovery, circuit breakers, SQLite call telemetry, and opt-in `auto-go` paid fallback.
- `packages/config/`: Canonical cross-language configuration: `models.json` (active model versions, version-free portfolio slot map `PORTFOLIO_MODELS`, autoresearch tracks, archived portfolio IDs), `tools.json` (agent tool schemas), and `prompt-catalog.json`.
- `packages/database/`: Generated TypeScript types verified against SQL migrations in CI.
- `packages/ui-design-system/`: Shared Matcha & Cedar Voxel design system (`SceneStage`, `PageLayout`, `Card`, `Button`, `Table`, `Badge`, `Skeleton`).
- `db/migrations/`: PostgreSQL schema, pgvector functions, atomic trade RPCs, Row-Level Security (RLS) policies, and PostgREST role grants.
- `docker/archive/`: Docker Compose stacks, Nginx configs, replication/failover scripts (`setup_primary_replication.sh`, `bootstrap_replica.sh`, `promote_to_primary.sh`), deployers (`deploy_secondary.sh`, `deploy_web.sh`), encrypted backup/restore drills, and proxy rebind guards (`ensure_proxy_config.sh`).
- `specs/`, `wiki/`, `git-history/`, `knowledge-db/`: Specs (48 spec directories with 46 `SPEC.md` files plus `RESEARCH.md` notes), QMD-indexed project wiki (324 pages), exported git changelogs, and 1,318 external software engineering articles synced from a separate knowledge database (`sync_knowledge_db.py`).

### Active models and LLM routing

Canonical model IDs live once in `packages/config/models.json` and are imported by both Python (`core/config.py`) and TypeScript:

| Slot | Model ID | Primary Role |
| :--- | :--- | :--- |
| `OPENAI_MODEL` | `gpt-6-luna` | Portfolio trading, adversarial debate, TLT predictor, postmortem/gainers audits |
| `ANTHROPIC_MODEL` | `claude-haiku-5-5` | Portfolio trading with adaptive thinking & prompt caching (`track_claude`) |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Portfolio trading (`track_default`), newsletter de-advertisement |
| `DEEPSEEK_MODEL` / `DEEPSEEK_FLASH_MODEL` | `deepseek-flash` | Portfolio trading, daily SPY & TLT predictors, stock picker, autoresearch evaluator |
| `MINIMAX_MODEL` | `MiniMax-M3.1-Flash` | Portfolio trading, daily SPY predictor, market feeling analysis, `track_openai` evaluator |
| `JEV_MODEL` | `~typesafe/jev-latest` | System One classifier (OpenRouter Decisions API) for SPY/TLT predictors & intraday news sieve |
| `GEMINI_EMBEDDING_MODEL` | `gemini-embedding-001` | Vector embeddings for pgvector semantic clustering and memory deduplication |

All utility and 24/7 intraday daemon LLM calls route through `apps/free_llm_proxy` (`https://llm.clvg.uk/v1`, port `8086`), which exposes virtual aliases:
- **Free-only aliases (`free-auto`, `free-fast`, `free-reasoning`)**: Tier 1 providers (`groq`, `gemini`, `kilo`, `nous`) followed by Tier 2 (`openrouter`, `nvidia`). Paid providers are excluded at the router level via `billing: "paid"` and `auto_aliases`.
- **`auto-go`**: Free Tier 1 and Tier 2 pools first (120s whole-pass deadline, 45s per-attempt cap), falling back to Tier 3 (`opencode-go`, trying plan-included `*free*` models before a single metered `deepseek-v4.1-flash` model under a 45s budget) only when all free candidates fail or exhaust cooldowns.
- **Session-sticky hashing & circuit breaking**: Multi-turn sessions use session-sticky hashing to preserve upstream prompt caches, while HTTP 429s, deterministic 4xxs, repeated 5xxs, and two-strike truncated SSE streams trip per-provider cooldowns. Streaming responses normalize `[DONE]` and inject a synthetic `length` finish chunk if upstream dies mid-stream so strict OpenAI clients never crash on bare EOF.

*(Note: Local `strata` on port 8080 is deprecated and no longer exposed by any virtual alias; the default is `auto-go`. Direct `strata/<model>` targeting remains only while the provider is enabled.)*

### Daily ingestion, analysis, and execution pipeline

The core multi-agent newsletter pipeline runs on scheduled GitHub Actions triggers (`.github/workflows/ingest.yml`) and CLI invocations (`python main.py ingest`):

```mermaid
flowchart TD
    A["Phase 1: Ingestion & Normalization"] --> B["Phase 2: Pre-Analysis Setup"]
    B --> C["Phase 3: Macro Consensus & Debate"]
    C --> D["Phase 4: Parallel LLM Portfolio Analysis"]
    D --> E["Phase 5: Deterministic Guardrails & Tool Audit"]
    E --> F["Phase 6: Atomic Ledger & Dual-Account Alpaca Attestation"]
    F --> G["Phase 7: Marks, Broadcast Outbox & Post-Close Audits"]
```

1. **Ingestion (`ingest/`)**: Pulls newsletters via Gmail IMAP SSL (or OAuth fallback), filters ads/sponsor blocks, syncs intraday wire news (`intraday_market_news` across Alpaca Benzinga, Polygon, FMP, Monid `$0` endpoints, and self-hosted Firecrawl/Agent-Reach), and ingests government fiscal liquidity (`gov_macro_liquidity`), US/CA federal contracts (`gov_contracts`), SEC 13D/13G/13F whale holdings (`institutional_whale_stakes`), Form 4 insider trades (`insider_trades`), STOCK Act disclosures (`congress_trades`), and FRED macro series.
2. **Pre-analysis (`pipeline/stages.py`)**: Checks US market calendar (`MarketCalendar`), liquidates dust positions (`< 10%` equity), quotes 24 global macro assets (`core/macro_tracker.py`), and injects top trending concepts and active memories.
3. **Consensus & adversarial debate (`analysis/consensus.py`)**: Chunks newsletters, clusters macro events via pgvector cosine similarity (`0.75` grouping threshold, `0.90` temporal memory deduplication threshold), promotes events passing weighted voting (`MODEL_WEIGHTS`, threshold `2.0`), and runs a two-stage `gpt-6-luna` Red-Team Challenger + Arbiter debate that extracts structured `HistoricalParallelDetail` precedents.
4. **Parallel LLM trading (`analysis/analyze.py`, `core/llm/`)**: Each model receives semantically identical instructions (`PromptFactory`) plus its own portfolio summary, 48h trades, and model-scoped RAG memories. Rather than stuffing giant tables into prompts, agents pull data on demand using market/research tools registered in `packages/config/tools.json` (quotes, volatility/RVOL, FMP fundamentals, Triple Barrier probabilities, options skew, Treasury yield curve, calendar scenarios, SEC filings, Congress/insider trades) and position-sizing tools defined in `apps/engine/core/llm/tools.py` (`TOOL_REGISTRY`) and `apps/engine/core/llm/handlers/base.py` (`calculate_buy_quantity`, `calculate_sell_quantity`). Every tool call is timed and logged asynchronously to `tool_execution_logs`. Portfolios are **version-free**: `portfolios.owner_id` is the family slot from `PORTFOLIO_MODELS` (`claude-haiku`, `gpt-luna`, `gemini-flash-lite`, `deepseek-flash`, `minimax-flash`, plus their `sys-*` books), so a model bump keeps the same book (UUID, equity, history) and the version that took each trade is recorded in `trades.model_version` / `portfolio_model_epochs` (`main.py model-epoch --slot <slot>` closes/opens epochs).
5. **Deterministic guardrails (`execution/validation.py`, `execution/reg_t_validation.py`)**: The former second-step LLM verifier (`core/llm/verification.py`) was permanently deleted in commit `b5517fc3` (Dec 2026) after being bypassed in production. Every proposed trade now goes directly through deterministic checks:
   - **Hard tool enforcement**: Verifies native tool-calling execution of quantity calculation tools in the conversation trace (applying a 50% confidence penalty or rejection when omitted).
   - **Cash-only capacity**: Buying power equals `max(0.0, cash_balance)` with zero margin borrowing or leverage.
   - **Sizing & sanity bounds**: Minimum trade value `$1,000` (waived when closing via sell tool), maximum single-position weight `22%` of total equity (`MAX_POSITION_WEIGHT_PCT`), `5.0%` price deviation band against live market quotes, ownership pre-validation on sells, and 24h semantic overlap deduplication.
6. **Atomic settlement & two-account Alpaca attestation (`execution/portfolio.py`, `execution/attestation.py`, `execution/venue_side.py`)**:
   - Ledger writes commit first via atomic PostgreSQL RPCs (`execute_portfolio_trade` with `idempotency_key`) or single-transaction daily session RPCs (`daily_session_ledger.py`).
   - Because `portfolio_positions` enforces `quantity >= 0`, systematic `SHORT` positions are stored as open `signal = 'SHORT'` rows in `trades` with `realized_pnl IS NULL` and closed symmetrically with `COVER` rows (`execution/system_shorts.py`).
   - **One-share venue receipts**: Every live ledger trade submits a 1-share market order (`ATTEST_QTY = 1`) to Alpaca paper trading with a deterministic `client_order_id` (`{lane}__{TICKER}__{SIGNAL}__{trade_id}`). A claim row (`SUBMITTING`) is locked in `order_attestations` *before* calling the broker so parallel sweeps cannot double-submit.
   - **Wash-trade account split**: `execution/venue_side.py` routes `BUY` and `COVER` orders to the **primary** Alpaca paper account and `SELL` and `SHORT` orders to the **secondary** paper account (`ALPACA_API_KEY_ACC0002`), preventing Alpaca error `40310000` (opposite-side open order wash-trade rejection). Between `[close - 150s, close)`, `flatten_receipts` flattens non-zero 1-share venue positions per account, skipping a symbol with an open order or an unsettled receipt of today's session (it never cancels a lane's order) so neither paper account drifts overnight.

### The 24/7 MiniPC daemon (`apps/engine/trading/runner.py`)

GitHub Actions handles batch ingestion, newsletters, research dossiers, and weekly autoresearch, while a long-lived `live-spy-trader` container on the MiniPC owns all real-time and minute-sensitive loops via 7 concurrent `asyncio` tasks sharing a `TapeBroadcaster` health registry (`/api/tape/health`, `/api/tape/stream`):

| Task Loop | Cadence | Responsibility |
| :--- | :--- | :--- |
| `run_tape_poller_loop` | 10s (market hours) | Polls Alpaca IEX 1m `SPY` bars, publishes SSE `bar` deltas on port 8090, persists trailing bars to `market_feeling` |
| `run_daily_spy_session_loop` | 30s | Executes `SPY_LANE` and `TLT_LANE` (`daily_session_orders.py`): entries in `[open+1m, open+6m)`, exits at `close - 10m` (`-close-` / `TLT`) or `close - 3m` (`sys-daily-spy-*`) |
| `_run_agent_loop` | 5m (24/7) | Runs `live-spy-trader` on `auto-go` with 120m tape technicals (VWAP, RSI-14, EMA-20), Jev-vetted news, and 20% `SPY` equity cap (orders gated strictly to regular session) |
| `run_qa_worker_loop` | 5m | Decoupled `conversational_explainer.py` answering `agent_chat_queue` visitor questions with zero injection path into the trading agent |
| `run_news_synthesis_worker_loop` | 30m | Runs Monid news ingestion + summarizes latest `MARKET_MOVING` headlines into `market_feeling.news_summary` |
| `run_systematic_hooks_loop` | 5m (session + 5m tail) | Single owner of `sys-max-pain`, `sys-pead-drift`, `sys-sentiment-fader`, `sys-picks-*` (`09:31-10:00` entry / `15:57-16:00` close), and Friday/horizon sector exits |
| `run_market_data_loop` | 15m marks / 30m history | Re-quotes all active portfolios, marks open shorts, writes `portfolio_performance` snapshots, refreshes 90d benchmark/macro history |

A separate `trade-broadcast` container (`notifications.relay --loop`) polls the PostgreSQL `trade_broadcasts` outbox (populated by triggers on `trades`) every 2 seconds and paces messages to Telegram and Discord via a shared `trade_broadcast_pacer` table.

### Statistical trust and decay engine (`apps/engine/audit/strategy_trust.py`)

Every US trading day after market close (`.github/workflows/post-analysis.yml`), `python main.py audit-trust` evaluates every active LLM and System portfolio (excluding 0-trade dummy rows and archived portfolios in `ARCHIVED_PORTFOLIO_OWNER_IDS`) on forward-only live daily returns $d_t = r_{p,t} - r_{\text{SPY},t}$:

1. **Performance & power**: Cumulative overlapping return vs. `SPY`, annualized Information Ratio ($\text{IR}$), estimated days needed for 80% power at $\alpha = 0.05$, and unmasked peak-to-trough max drawdown.
2. **Factor & HAC testing**: CAPM $\alpha$ and $\beta$ with Newey-West heteroskedasticity- and autocorrelation-consistent (HAC) standard errors (`p_hac`), plus a 2,000-draw moving-block bootstrap (`p_boot`).
3. **Peeking-safe sequential testing**: Mixture Sequential Probability Ratio Test (mSPRT) producing an always-valid p-value $p_{\text{seq}}$ using an expanding-window volatility estimate (so checking the leaderboard daily never inflates false positives above $\alpha$).
4. **Multiple-testing correction**: Cohort-wide Benjamini-Hochberg ($q_{\text{bh}}$) and Holm-Bonferroni ($p_{\text{holm}}$) adjustments across all active traded portfolios.
5. **CUSUM regime decay**: Tracks cumulative active return $S_t$ drawdown from peak $M_t$, $D_t = (M_t - S_t) / (\hat{\sigma}_d \sqrt{\max(20, t - t_{\text{peak}})})$. Flags `is_decaying = true` when $D_t \ge 2.0$ and rolling 60-day excess return turns negative. Also splits mean active return across `SPY` up days vs. down days (`up_day_excess_bps`, `down_day_excess_bps`).

Each portfolio receives one mutually exclusive verdict persisted to `portfolio_trust_audits`:
- **`DECAYING`**: Prior excess peak $\ge 1\%$ and CUSUM decay breached.
- **`COLLECTING DATA`**: Fewer than `60` live days or fewer than `10` total trades.
- **`PROMOTED`**: Not stale (traded within 30 calendar days), positive excess return, positive CAPM $\alpha$, $p_{\text{seq}} < 0.05$, $q_{\text{bh}} < 0.05$, `alpaca_match_pct >= 95.0%`, and latest `portfolio_auditor` check passed.
- **`NO EDGE`**: Sufficient sample size, not decaying, but fails the promotion gates.

### Autoresearch and prompt evolution

Benchify runs Karpathy-style weekly prompt mutation loops (Sunday 22:00 UTC) across isolated model tracks:
- **Portfolio trading (`apps/engine/autoresearch/`)**: Scores 7-day portfolio performance using a volatility-normalized Risk-Adjusted Z-Score (0.4 vs. `SPY`, 0.4 vs. Do-Nothing baseline, 0.2 vs. Bond, minus `0.3 * max_drawdown`, divided by $\max(\sigma_p, \sigma_m, 10\%) / \sqrt{52}$), with 1-in-6 stochastic cold-start resets and a monthly meta-autoresearcher (`meta_autoresearch.py`) that ranks prompt blocks with Bayesian shrinkage.
- **Prediction arenas (`apps/engine/tasks/daily_autoresearch.py`, `bond_autoresearch.py`, `predictor_autoresearch.py`, `stock_picker_autoresearch.py`)**: Score variants on directional accuracy, intraday target hit rate, magnitude capture, and proper logarithmic conviction points (`core/conviction_scoring.py`), guarded by minimum sample counts and shrinkage baselines.
- **Offline multi-regime research (`apps/engine/local_autoresearch/`)**: Per `wiki/entities/local-autoresearch.md` and `wiki/concepts/daily-directional-predictability-limits.md`, a 300-iteration tournament across a 507-day zero-lookahead SQLite cache and 21-week held-out Locked Vault established that unconstrained daily open-to-close `SPY` prediction hits an empirical ceiling near ~52% due to random-walk noise.

### Web app, design system, and database separation

- **Zero frontend compute**: All leaderboard rankings, trust statistics, 4-hour comparison series, IC receipts, and market barometers are pre-computed in Postgres RPCs or Python post-close jobs.
- **Strict Auth/DB client split (`apps/web/src/lib/`)**:
  - **Auth** (`auth.ts` / `auth-client.ts`): Points exclusively to Supabase Cloud for Google OAuth (`auth.getUser()`), rejecting self-hosted DB URLs to prevent misrouting.
  - **Data** (`db.ts`): Points exclusively to the self-hosted PostgREST gateway (`benchify-archive-db.clvg.uk` externally, `http://archive-proxy:80` inside Docker) with `anon` JWTs in browser bundles and `service_role` strictly server-side.
- **Matcha & Cedar Voxel UI (`packages/ui-design-system/`)**: Sharp `rounded-none` 2px-beveled surfaces, `Space Grotesk` + `JetBrains Mono` typography, dynamic US Eastern market-phase atmospheres (`CedarRidgeBackdrop` on `SceneStage`), CSS-first fluent layouts with zero viewport breakpoints (`sm:`/`md:`/`lg:`), zero floating tooltips/popovers/modals (secondary telemetry renders in-flow inside recessed `.voxel-trough` slots), and memory-only PostHog analytics proxied through `/p/*`.

### Agentic development harness

The repository is operated hands-off across **Antigravity CLI**, **Pi** (Telegram remote control via `auto-go`), and **Hermes** (Telegram + scheduled cron watchdogs) under a shared 4-layer spine (`AGENTS.md`, symlinked by `GEMINI.md`):

1. **Learn**: Lean `< 5 KB` root `AGENTS.md` + scoped `apps/*/AGENTS.md` + QMD semantic/lexical search across `wiki/` (324 pages), `specs/` (48 spec directories), `git-history/` (13 changelogs), and `knowledge-db/` (1,318 external engineering articles).
2. **Guard**: Pre-Plan Alignment before edits, isolated `.worktrees/<slug>` branches, deterministic `PreToolUse` gates (`agent_pre_tool_gate.py`, `.pi/extensions/bench-gate.ts`) blocking blanket `git add`, `--no-verify`, force pushes, raw `.env` dumps, and inline `python3 -c`, plus `sql_state_scan.py` / `state_audit.py` for implicit state machines and `wiki_lint.py` / `secret_scanner.py`.
3. **Review**: `/verify` (`verify.sh` running Ruff, pytest with >=70% coverage, Biome, `tsc`, Vitest with >=40% coverage, `build:web`, `wiki_lint.py`, and prod/test diff footprinting), `/qa` (360px mobile & 1280px desktop screenshots), and diff-scoped cold subagent reviewers before `READY_TO_SHIP`.
4. **Score**: `agent_trace_eval.py` scores Antigravity, Pi, and Hermes transcripts across 7 behavioral workflow checks.

### How Benchify evolved (key pivots from commits and chats)

- **Early 2026 -> Mid 2026 ("AI Wall Street / LLM Market Bench")**: Started as a newsletter-driven paper trading arena comparing major LLMs, adding pgvector memories, adversarial debate, systematic sector/options/earnings sleeves, and self-hosted PostgreSQL (`archive-db`) + MiniPC read-replica failover.
- **November 2026 (Consumer Bot Builder experiment)**: Added a public conversational recipe compiler (`/build`), 16-question investing personality quiz (`/personality`), token economy, and recipe backtest queue (`apps/engine/recipes/`) so visitors could build and backtest their own bots.
- **December 2026 (Refocus on Audited Strategies & Statistical Truth)**: Across commits `b5517fc3`, `54d75ee2`, `f2700179`, `427f5ca4`, and `47084a1a` (and owner alignment threads in Antigravity/Hermes/Pi), the project pivoted decisively back to personal conviction and hard proof:
  - Deleted the second-step LLM verifier (which was already bypassed in live trading) so deterministic guardrails stand unadorned.
  - Split Alpaca attestation across two accounts and enforced pre-order receipt locking and honest flatten verification.
  - Stripped the consumer bot builder, quiz, token economy, and `recipe-worker`, replacing `/` with the **Audited Strategies** leaderboard.
  - Built the live `SPY` statistical significance and CUSUM decay engine so only strategies that beat `SPY` past luck and prove 95%+ Alpaca receipt parity earn `PROMOTED`.
