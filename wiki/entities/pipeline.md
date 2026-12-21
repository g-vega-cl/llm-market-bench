---
tags: [pipeline, entity, engine, analysis]
category: entity
---

# Pipeline

Full daily pipeline from ingestion to post-close audits (`apps/engine/pipeline/runner.py`). Scheduled via `.github/workflows/ingest.yml` during US market hours, while real-time intraday loops and minute-sensitive daily session entries/exits run on the MiniPC `live-spy-trader` daemon (`apps/engine/trading/runner.py`).

## Phase 1: Ingestion & Normalization
* **Icon**: 📰
* **Badge**: Tripled Trigger: Multiple Daily Runs
* **Tags**: [Gmail, Gemini, Alpaca News]

Ingest, clean and enrich the day's news before any decision is made.

- **Newsletter Ingestion**: Scrapes financial newsletters from Gmail via SSL IMAP (or OAuth 2.0 fallback), falling back to recent `archive-db` newsletter snapshots in `--dry-run` mode.
- **De-Advertisement**: Gemini Flash strips sponsor blocks and ad copy (`ingest/cleaner.py`).
- **Multi-Source Wire & Alternative Data**: Syncs `intraday_market_news` (Alpaca Benzinga, Polygon, FMP, Monid `$0` endpoints, Firecrawl/Agent-Reach) alongside scheduled government fiscal liquidity, federal contracts, SEC 13D/13G/13F, Form 4 insider trades, and STOCK Act Congress disclosures.

## Phase 2: Pre-Analysis Setup
* **Icon**: ⚙️
* **Badge**: Market Hours Gate
* **Tags**: [Market Calendar, Macro Tracker]

Prepare market context, cash and portfolios before analysis.

- **Market Calendar Check**: Validates regular US market session via `MarketCalendar` (`is_market_open_with_logging`), bypassed only with `--dry-run` or `--force`.
- **Dust Cleanup**: Liquidates dust holdings (`< 10%` equity) before model analysis, writing audit-trailed `trades` entries (skipped in `--dry-run`).
- **Global Macro & Light Context**: Quotes 24 global macro assets (`core/macro_tracker.py`) and injects top trending concepts and active memories.

## Phase 3: Macro Event Extraction & Consensus
* **Icon**: 🧠
* **Badge**: Weighted Consensus
* **Tags**: [pgvector, Gemini, GPT]

Turn the corpus into debated events and consensus scenarios.

- **Asynchronous Chunk Batching**: Splits newsletter content into parallel batches.
- **Semantic Grouping & Weighted Voting**: Embeds (`gemini-embedding-001`) and clusters events via pgvector cosine similarity (`0.75` grouping threshold), promoting groups reaching cumulative weight `2.0` (`MODEL_WEIGHTS` in `core/config.py`) under `asyncio.Semaphore(3)`.
- **Temporal Deduplication (`0.90`)**: Uses `MEMORY_DEDUP_THRESHOLD = 0.90` (decoupled from grouping `0.75`) and checks duplicates before launching `DiscoveryAgent`.
- **Two-Stage Adversarial Debate (`gpt-6-luna`)**: Red-Team Challenger stress-tests events against counter-theses; Arbiter synthesizes scenarios, actionable trading plans, and structured `HistoricalParallelDetail` precedents.

## Phase 4: Parallel LLM Trading Decisions
* **Icon**: 🤖
* **Badge**: Parallel Model Debate
* **Tags**: [LLM Router, RAG, Tools]

Run every model in parallel over the same audited context.

- **Parallel Model Execution**: `gpt-6-luna`, `claude-haiku-5-5`, `gemini-3.5-flash-lite`, `deepseek-flash`, and `MiniMax-M3.1-Flash` analyze context via semantically identical `PromptFactory` instructions plus model-scoped RAG memories (`retrieve_for_decision`).
- **Pull-Based Tools & Audit**: Agents invoke tools from `packages/config/tools.json` (`run_stock_screener`, fundamentals, options skew, Triple Barrier probabilities, calendar scenarios, `calculate_buy_quantity`, `calculate_sell_quantity`), with wall-clock timing logged non-blockingly to `tool_execution_logs`.

## Phase 5: Deterministic Audit & Enforcement
* **Icon**: 🛡️
* **Badge**: Deterministic Gates
* **Tags**: [Validation, Reg-T, Audit]

Gate each decision through deterministic, auditable checks.

The former second-step LLM verifier (`core/llm/verification.py`) was deleted in December 2026 (`[[concepts/verifier-bypass]]`). Every decision passes directly through deterministic gates (`execution/validation.py`, `execution/reg_t_validation.py`):
- **Hard Tool Enforcement**: Verifies native tool-calling execution of quantity calculation tools in the model conversation trace.
- **Ownership & Semantic Overlap**: Rejects `SELL` signals on unheld tickers and deduplicates overlapping 24h theses.
- **Sizing & Price Banding**: Enforces `5.0%` price deviation banding against live quotes, `$1,000` minimum trade floor (waived on sell-tool closes), and `22%` maximum single-position equity weight (`MAX_POSITION_WEIGHT_PCT`).

## Phase 6: Atomic Cash-Only Settlement & Two-Account Attestation
* **Icon**: 💼
* **Badge**: Two-Account Attestation
* **Tags**: [Alpaca, Receipts, Flatten]

Settle cash atomically and attest every leg at the venue.

- **Cash-Only Capacity**: Buying power strictly equals `max(0.0, cash_balance)` with zero margin borrowing or leverage (`execution/reg_t_validation.py`).
- **Atomic Settlement**: Commits ledger updates, `trades`, and `portfolio_positions` in one PostgreSQL transaction via `execute_portfolio_trade` (`idempotency_key` protected).
- **Two-Account Alpaca Receipts**: Submits 1-share paper market orders (`ATTEST_QTY = 1`) via `execution/attestation.py` and `execution/venue_side.py`, locking `SUBMITTING` in `order_attestations` before broker submission and splitting `BUY`/`COVER` (primary) from `SELL`/`SHORT` (secondary) to avoid wash-trade errors; a non-shortable `SELL`/`EXIT` is sent to the primary, where the long it closes is held; the close flatten keeps one receipt share per open long leg in such a ticker so that exit can fill.

## Phase 7: Post-Analysis, Trust Audits & Autoresearch
* **Icon**: 📊
* **Badge**: Trust & Autoresearch
* **Tags**: [Trust Audits, Autoresearch, Leaderboard]

Score, audit and learn from the finished session.

*(Note: Contrarian Agent was removed and is enforced absent by `tests/test_contrarian_removal.py`.)*

- **Post-Close Audits (`.github/workflows/post-analysis.yml`)**: Two independent jobs: 5/14/30-day trade post-mortems (`post-analysis`) and the trust audit — systematic portfolio health reconciliation (`audit-portfolios`) plus daily statistical trust + CUSUM decay scoring (`audit-trust`, `[[entities/strategy-trust]]`).
- **Weekly & Periodic Tasks**: Missed gainers post-mortem (`gainers-postmortem`), cause-and-effect impact audits, `generate-newsletter` + `research-company` dossiers, isolated `lin-renko-agent-deepseek-flash` execution, and Sunday evening autoresearch on local systemd timers (`Sun 19:00/19:30/20:00 ET`, `scripts/install-predictor-lane-units.sh`; see [[entities/local-predictor-lane]] and [[entities/autoresearch]]).

## Related

- [[entities/strategy-trust]]
- [[entities/gainers-postmortem]]
- [[concepts/consensus]]
- [[concepts/ingestion]]
- [[concepts/catalyst-radar]]
- [[concepts/verifier-bypass]]
- [[concepts/external-order-attestation]]
- [[entities/engine]]
- [[entities/autoresearch]]
- [[entities/daily-market-predictor]]
- [[entities/lin-renko-agent]]
