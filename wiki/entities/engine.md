---
tags: [engine, python, pipeline, analysis, execution]
category: entity
---

# Engine

The Python data and trading engine in `apps/engine/` powering ingestion, multi-model consensus, deterministic trade validation, two-account Alpaca attestation, 24/7 intraday execution, statistical trust audits, and autoresearch.

## Architecture

`apps/engine/main.py` delegates to vertical slices under `apps/engine/`:

- **`cli/`**: `argparse` schema (`cli/parser.py`) and 35-command dispatch map (`cli/router.py`, including `audit-trust` and `model-epoch`; 36 commands with `daily-recap`, landing on `feat/agent-harness-unification`).
- **`core/`**: Config (`core/config.py` loading `packages/config/models.json`), DB client (`core/db.py`), Pydantic models (`core/models.py`), conviction scoring, and LLM provider/tool handlers (`core/llm/`).
- **`ingest/`**: Gmail newsletter scraper, cleaners, FMP/FRED/calendar fetchers, SEC 13F/13D/13G/Form 4, STOCK Act Congress trades, Monid `$0` news lane, Firecrawl, and Agent-Reach.
- **`analysis/`**: Macro consensus (`consensus.py`), parallel LLM trading (`analyze.py`), two-stage adversarial debate (`HistoricalParallelDetail`), calendar scenario analysis, market feeling, intraday news vetting, post-mortems, gainers audit, and company research dossiers.
- **`analytics/`**: Quantitative tools (`barrier_probabilities.py` Triple Barrier Method, `trend_profile.py`, `frontier_tech.py`, earnings alpha/PEAD/SUE).
- **`execution/`**: Cash-only validation (`reg_t_validation.py`, `validation.py`), `Portfolio` settlement (`portfolio.py`), `system_shorts.py`, two-account 1-share Alpaca attestation (`attestation.py`, `venue_side.py`, `receipt_book.py`), daily SPY/TLT session lanes (`daily_session_orders.py`), sector trading, Max Pain, PEAD, sentiment fader, stock picks, and `MarketDataManager` (`market_data.py`).
- **`trading/`**: 24/7 MiniPC intraday daemon (`runner.py`), live SPY trader (`live_intraday_agent.py`), SSE tape server (`tape_stream.py`), decoupled audience Q&A worker (`conversational_explainer.py`), and authoritative `MarketCalendar` (`market_calendar.py`).
- **`audit/`**: Statistical trust and CUSUM decay engine (`strategy_trust.py`), portfolio health auditor (`portfolio_auditor.py`), Alpaca reconciliation (`attestation_reconciler.py`, `alpaca_audit.py`), and Max Pain auditor.
- **`autoresearch/` & `local_autoresearch/`**: Weekly Karpathy-style prompt mutation loops (`runner.py`, `meta_autoresearch.py`) and offline 507-day zero-lookahead evaluation (`local_autoresearch/`).
- **`notifications/`**: Outbox relay (`relay.py`) pacing live trade alerts to Telegram and Discord.
- **`tasks/` & `scripts/`**: Scheduled arena runners (`daily_predictor.py`, `bond_predictor.py`, `sector_predictor.py`, `stock_picker.py`, `earnings_predictor.py`, `lin_renko_task.py`, `newsletter_generator.py`) and operational utilities (`update_prices.py`, `publish_ledger_receipts.py`).

## Key Mechanisms

- **Market Data Manager & Volume Context (`execution/market_data.py`)**: Two-tier cache (`market_data_cache` 300s TTL for live quotes; `price_history` for EOD bars with `volume BIGINT` feeding `compute_volume_context` RVOL signals).
- **Cash-Only Enforcement (`execution/reg_t_validation.py`)**: Buying power strictly equals `max(0.0, cash_balance)` with zero margin borrowing or leverage, paired with `system_shorts.py` tracking systematic short legs in `trades`.
- **Two-Account Venue Receipts (`execution/attestation.py`, `execution/venue_side.py`)**: Routes `BUY`/`COVER` receipts to primary Alpaca paper and `SELL`/`SHORT` receipts to secondary paper (`ALPACA_API_KEY_ACC0002`), except a non-shortable `SELL`/`EXIT` which goes to the primary (the account holding the long; `execution/shortability.py`), claiming `order_attestations` rows before dispatch to eliminate wash-trade and duplicate-fill races. The close flatten keeps one receipt share per open long leg in a non-shortable ticker (`execution/flatten.py::keep_targets`) and tops up a missing one.

## Related

- [[entities/pipeline]]
- [[entities/cli]]
- [[entities/strategy-trust]]
- [[entities/live-agent-trader]]
- [[entities/autoresearch]]
- [[entities/frontier-tech-portfolio]]
- [[concepts/consensus]]
- [[concepts/memory-feedback]]
- [[concepts/calendar-scenario-analysis]]
- [[concepts/triple-barrier-probabilities]]
- [[concepts/rag-strategy]]
