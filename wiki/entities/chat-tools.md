---
tags: [chat, tools, investment-chat-gateway]
category: entity
---

# Chat Tools

Server-side tool definitions and handlers for the Investment Chat Gateway. These tools enable the conversational agent to query memories, theses, causal chains, and the live database schema.

## Exposed Tools (6 tools in `EXPOSED_CHAT_READ_TOOLS`)

Defined in `apps/web/src/features/chat/chat-tool-defs.ts`:

1. `search_memories_and_theses`: Searches `memories` (including `metadata.historical_parallel` promoted to top level) and `cause_and_effect` by ticker or keyword.
2. `get_stock_context_and_trades`: Fetches recent `trades` and `decisions` for a ticker.
3. `get_market_sentiment_and_newsletter`: Returns the latest `market_feeling` row (`news_summary`, `market_direction`) and `generated_newsletters` briefing.
4. `get_recent_market_news`: Returns `MARKET_MOVING` wire headlines from `intraday_market_news` (last 24h default, `limit` 1-20, `hours` 1-72) plus `market_feeling.news_summary`.
5. `get_my_saved_theses`: Returns signed-in user theses from `chat_memories` (RLS-isolated).
6. `query_database_table`: Bounded read-only PostgREST select against the static 21-table allowlist `ALLOWED_READ_TABLES`.

### executeDatabaseQueryTool (`apps/web/src/features/chat/chat-table-query.ts`)

Executes a bounded, read-only PostgREST select against `ALLOWED_READ_TABLES` (21 tables: `portfolios`, `portfolio_positions`, `portfolio_performance`, `trades`, `decisions`, `daily_stock_picks`, `memories`, `cause_and_effect`, `market_feeling`, `intraday_market_news`, `sector_predictions`, `daily_predictions`, `prompt_experiments`, `generated_newsletters`, `gov_macro_liquidity`, `gov_contracts`, `congress_trades`, `insider_trades`, `institutional_whale_stakes`, `fred_series_cache`, `concept_metrics`).

**Parameters:** `table_name` (required), `select_columns`, `filter_column`, `filter_value`, `order_by`, `ascending`, `limit`.

**Behavior:**
- **Table-aware default ordering** (`DEFAULT_ORDER_BY_COLUMN`):

  | Table | Default `order_by` |
  | :--- | :--- |
  | `fred_series_cache` | `fetched_at` |
  | `portfolios` | `last_updated_at` |
  | `portfolio_positions` | `last_updated_at` |
  | `portfolio_performance` | `date` |
  | `trades` | `executed_at` |
  | `sector_predictions` | `prediction_date` |
  | `gov_macro_liquidity` | `record_date` |
  | `gov_contracts` | `award_date` |
  | `institutional_whale_stakes` | `filing_date` |
  | `congress_trades` | `disclosure_date` |
  | `insider_trades` | `filing_date` |
  | `intraday_market_news` | `event_timestamp` |
  | `daily_stock_picks` | `target_date` (landing on `fix/web-chat-and-arena-p0s`) |
  | *(any other table)* | `created_at` |

- **Vector egress stripping** (`VECTOR_COLUMNS = new Set(['embedding', 'concept_vector'])`): `stripVectorFields(rows)` deletes both `embedding` and `concept_vector` keys from returned rows before serialization (see [[concepts/vector-egress-stripping]]).
- **Bounded limits**: `limit` is clamped to `1..50`.

### getDatabaseSchemaSummary

Returns the static catalog built directly from `ALLOWED_READ_TABLES` (21 tables with explicit scalar column allowlists, excluding vector columns) instead of sampling live rows. Cached in-process for 7 days (`CACHE_TTL_MS`).

## Related

- [[entities/investment-chat-gateway]]
- [[concepts/memory-feedback]]
- [[concepts/vector-egress-stripping]]
- [[entities/government-ingestion]]
- [[entities/database]]
- [[entities/web-app]]
