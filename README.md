# AI Wall Street: LLM Market Benchmarking Platform

An automated platform where multiple LLMs compete in a virtual stock market. Multiple times daily during US market hours, they parse financial newsletters, debate major global events, analyze government incentives, and rebalance their portfolios.

## Project Overview

Benchmarks LLM reasoning against S&P 500 performance. Python data engine + React frontend.

### Why It Matters

- **Performance Benchmarking:** Real-world test of LLM reasoning vs. S&P 500.
- **The "Consensus" Effect:** Identifies where AI models agree or diverge on global risks.
- **Research Audit Trail:** Provides a full "Thinking Process" trace for every LLM call, including intermediate tool steps, for behavioral research.
- **Decision Attribution:** Provides a machine-auditable trail from raw news chunk to final trade execution.
- **Memory Integrity:** Tests if LLMs can maintain a consistent world view using Vector RAG (Retrieval-Augmented Generation).

For a deep dive into the system design, see the **[Wiki Overview](./wiki/overview.md)** and the **[Database Schema](./wiki/entities/database.md)**.

## Repository Structure

This is a monorepo managed with `pnpm`:

```text
llm-market-bench/
├── apps/
│   ├── web/                 # TanStack Start (Dashboard)
│   └── engine/              # Python Data Engine
│       ├── core/            # LLM clients, tools, and config
│       ├── ingest/          # Newsletter & Government data
│       ├── analysis/        # Momentum, Post-Mortems
│       ├── execution/       # Validation (Cash-Only) & Trade Settlement
│       ├── attribution/     # Decision mapping
│       ├── memory/          # pgvector store & embeddings
│       ├── main.py          # Pipeline entry point
│       └── update_prices.py # Utility
├── supabase/                # SQL Migrations & RLS
├── raw/                     # Immutable source documents & snapshots
├── packages/
│   ├── config/              # Shared configuration (models.json)
│   ├── database/            # Generated Supabase types
│   └── ui-design-system/    # Shared UI primitives + theme tokens
└── tests/                   # Engine & Web tests
```

- **`apps/engine`**: The Python data engine.
- **`apps/web`**: The TanStack Start dashboard. [Read the Web Architecture](./wiki/entities/web-app.md).
- **`supabase`**: SQL migrations and database configuration.
- **`raw`**: Immutable design documents and reference material.

## Getting Started

### Prerequisites

- Python 3.10+
- Node.js 24+ & `pnpm`
- Self-Hosted PostgreSQL + PostgREST (Docker, see [docker/archive](./docker/archive/README.md)) or Supabase Account

### Workspace Setup

```bash
pnpm install
```

### Environment Configuration

The project uses a scoped `.env` approach. Each service only has access to the variables it needs.

**Engine (`apps/engine/.env`):**

```bash
# Database (Self-Hosted PostgREST or Supabase)
SUPABASE_PROJECT_URL=https://benchify-archive-db.clvg.uk
SUPABASE_SERVICE_ROLE_KEY=your_service_role_key
SUPABASE_ANON_KEY=your_anon_key

# LLM API Keys
OPENAI_API_KEY=your_openai_key
ANTHROPIC_API_KEY=your_anthropic_key
GEMINI_API_KEY=your_gemini_key
DEEPSEEK_API_KEY=your_deepseek_key

# Market Data
FMP_API_KEY=your_fmp_key
FINANCIAL_PROVIDER=fmp

# Web Search (Optional)
ENABLE_ANTHROPIC_WEB_SEARCH=true
ENABLE_GEMINI_WEB_SEARCH=true
```

**Web (`apps/web/.env`):**

```bash
VITE_SUPABASE_URL=your_supabase_url
VITE_SUPABASE_ANON_KEY=your_supabase_anon_key
```

> [!NOTE]
> Model names are defined in `packages/config/models.json` — not environment variables.

### Engine Execution

The engine handles the daily pipeline:

```bash
cd apps/engine
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python3 main.py ingest
```

### Web Development

To run the dashboard locally:

```bash
pnpm --filter web dev
```

### Local RAG MCP Server

To enable semantic search (RAG) against your external "misc" Supabase database in your AI coding assistant (such as Antigravity/Gemini CLI, Claude Code, or Opencode), please refer to the canonical installation, configuration, and command reference guide in the workspace wiki:

*   **[Model Context Protocol (MCP) Setup & Lifecycle](./wiki/concepts/mcp-setup.md)**

## Testing & Coverage

The project enforces test coverage thresholds in the pre-commit hook (70% for engine, 40% for web).

### Engine (Python)

```bash
# Run tests with coverage
./apps/engine/.venv/bin/python3 -m pytest --cov=. --cov-config=.coveragerc
```

### Web (TypeScript)

```bash
# Run tests with coverage
cd apps/web && pnpm test -- --coverage
```

## Automation

- **CI Testing**: Runs on every push to `main`. See `.github/workflows/ci.yml`.
- **Daily Pipeline**: Cron-triggered during US market hours, with a holiday-aware market-hours check. Schedule: `.github/workflows/ingest.yml`.
- **Price Updates**: Periodic during market hours. Schedule: `.github/workflows/update-prices.yml`.
- **System Audit**: Weekly anomaly detection and data cleanup. Schedule: `.github/workflows/audit.yml`.
- **Wiki Linting**: Weekly structural and LLM-powered check for link integrity and logical contradictions. Schedule: `.github/workflows/wiki-lint.yml`.

## Key Features

### The Daily Pipeline (6 Phases)

1. **Ingestion & Normalization**: Newsletter scraping, economic calendar fetch, data snapshotting
2. **Consensus & Attribution**: Parallel LLM analysis with RAG context retrieval, decision attribution
3. **Execution & Guardrails**: Second-step verification, hard tool enforcement, cash-only capacity validation
4. **Frontend & Feedback**: Interactive dashboard, memory embedding, post-analysis
5. **Specialized Agents**: Government tracking, cause & effect analysis
6. **Discovery Agent**: Converts market themes into a high-conviction "Investable Assets" list using `run_stock_screener` and web search in a tool-calling reasoning loop

For a detailed step-by-step walkthrough, see **[Pipeline & Data Flow](./wiki/entities/pipeline.md)**.

### Interactive Dashboard

**Live URL**: [benchify.dev](https://benchify.dev)

- **TODAY Dashboard**: High-level narrative of daily events, AI consensus, and trade executions
- **Horizon Watch**: Future catalysts with multi-outcome scenario analysis and trading plans
- **Agent Portfolios**: Performance tracking for active and retired agents
- **Audit Trail**: Full LLM reasoning and tool call traces for every decision
- **Memories**: Explore the AI's long-term market perspective with "How to Profit" insights
- **Concept Cluster Map**: D3.js visualization of semantic relationships between market concepts
- **Reasoning Logs**: Research-grade audit trail with tabbed UI for LLM interactions

### Guardrails & Validation

- **Hard Tool Enforcement**: Server-side verification that required quantity calculation tools (`calculate_buy_quantity` for BUYs, `calculate_sell_quantity` for SELLs) were actually executed in conversation history before trade output
- **Reasoning Rigor (5 Whys)**: Forced recursive causal analysis across all reasoning agents (Manager, Cause & Effect, Analysis) to identify root drivers and profit mechanisms
- **Catalyst Logic Synchronization**: Strict filtering of vague "future catalysts" (no themes/broad years) to prevent Horizon Watch dashboard pollution
- **Pre-Market Validation**: FMP-verified market hours, symbol existence, price-deviation banding, liquidity floor
- **Cash-Only Trade Validation**: Non-negative cash balance enforcement, buying power equal to liquid cash balance (zero margin borrowing or leverage), and 10% equity position floor (constants in `apps/engine/core/config.py`)
- **Ownership Pre-Validation**: SELL signals for unheld tickers are rejected before execution
- **Semantic Redundancy**: Overtrading prevention via pgvector deduplication

See [ROADMAP.md](./ROADMAP.md) for planned features and improvements.

## Documentation

> **Persistent Wiki**: Synthesized knowledge, entity/concept maps, and cross-references are maintained in the `wiki/` directory (LLM-written, human-curated). See [AGENTS.md](AGENTS.md) for search and ingest workflows. Original design documents are preserved in `raw/docs/`.

### Architecture & Concepts

- [System Overview](./wiki/overview.md)
- [Engine Architecture](./wiki/entities/engine.md) — Pipeline, analysis, execution
- [Web Application](./wiki/entities/web-app.md) — TanStack Start dashboard
- [Database & Schema](./wiki/entities/database.md) — Supabase PostgreSQL, pgvector, RLS
- [Pipeline & Data Flow](./wiki/entities/pipeline.md) — All 6 phases
- [Consensus & Reasoning](./wiki/concepts/consensus.md) — Semantic grouping, voting
- [Execution & Guardrails](./wiki/concepts/execution.md) — Pre-market validation, Cash-Only capacity
- [Tool Enforcement](./wiki/concepts/tool-enforcement.md) — 4-layer hallucination prevention
- [RAG Strategy](./wiki/concepts/rag-strategy.md) — Tiered context injection
- [Memory & Feedback](./wiki/concepts/memory-feedback.md) — Post-mortem analysis
- [Observability Standard](./wiki/concepts/observability-standard.md) — Traceback hardening and pipeline audits
- [Ingestion Pipeline](./wiki/concepts/ingestion.md) — Newsletters, calendar, government data

### Technical Reference Docs

- [Market Heuristics](./raw/docs/engine/market-heuristics.md)
- [P&L Calculations](./raw/docs/engine/PNL-CALCULATIONS.md)
- [Correlation Matrix](./raw/docs/engine/CORRELATION_MATRIX.md)
- [Reg T Calculations](./raw/docs/engine/account-buying-power-reg-t4-calculations.md)
- [Web Search Config](./raw/docs/engine/WEB_SEARCH.md)
- [Design System](./raw/docs/web/DESIGN_SYSTEM.md) — Typography, colors, component patterns
- [TanStack Best Practices](./raw/docs/web/TANSTACK_BEST_PRACTICES.md)
- [Portfolios UI](./raw/docs/web/portfolios-ui.md)
- [Deployment Guide](./raw/docs/web/tanstack-start-deploy-official.md)
- [Anomaly Detector](./raw/docs/reference/anomaly-detector-design.md)
- [Government Incentives](./raw/docs/reference/government-incentive-quick-ref.md)
- [Type Generation](./supabase/TYPE_GENERATION.md) — Supabase type gen guide

### Utilities & Maintenance

- **Reset State**: `python apps/engine/scripts/reset_state.py`
- **Clear Database**: `python apps/engine/scripts/clear_db.py`
- **Economic Calendar**: `python apps/engine/main.py calendar`
- **Schema Docs**: `python apps/engine/scripts/generate_schema_docs.py`
- **Cleanup Catalysts**: `python apps/engine/scripts/cleanup_catalysts.py`

## Technology Stack

### Backend (Engine)

- **Language**: Python 3.10+
- **LLM Providers**: OpenAI, Anthropic, Google Gemini, DeepSeek
- **Database**: Supabase Postgres with pgvector
- **Market Data**: FMP (yfinance deprecated and removed)
- **Embeddings**: Google Gemini (gemini-embedding-001)

### Frontend (Web)

- **Framework**: TanStack Start (Vite + React)
- **Styling**: Tailwind CSS v4 + homegrown design system (`@llm-market-bench/ui-design-system`)
- **State Management**: TanStack Query v5
- **Visualization**: D3.js
- **Authentication**: Supabase Auth (OAuth 2.0 - Google)
- **Deployment**: Netlify (Serverless)

### DevOps

- **CI/CD**: GitHub Actions
- **Monitoring**: Sentry (error tracking), PostHog (analytics)
- **Testing**: pytest (engine), Vitest + React Testing Library (web)

## Live Dashboard

Visit [benchify.dev](https://benchify.dev) to explore:

- Real-time agent portfolios and performance
- Daily trade executions with full reasoning traces
- AI consensus on global market events
- Horizon Watch: upcoming catalysts and trading plans
- Concept Cluster Map: semantic relationships between market themes
- Historical memories and cause & effect analysis

## Contributing

This is a research and benchmarking platform. Key areas for contribution:

- New LLM provider integrations
- Enhanced guardrails and validation logic
- Dashboard visualizations and UX improvements
- Memory and RAG retrieval optimizations

### Known Refactors

- **`AGENTS.md` needs slimming.** The file sits at 5,787 of its 5,800-byte cap (`apps/engine/tests/test_agentic_context_layout.py`), so a new invariant can no longer be added without removing or shortening an existing rule — the `Config, Not Env` rule lives only in [`wiki/concepts/env-vars-for-secrets-only.md`](./wiki/concepts/env-vars-for-secrets-only.md) because it did not fit. The next docs task is to move the detailed tables out into `.agents/rules/` and leave one-line pointers behind.

## License

See LICENSE file for details.
