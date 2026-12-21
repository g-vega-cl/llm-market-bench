---
tags: [entity, chat, gateway, LLM, UI]
category: entity
---

# Investment Chat Gateway

Gated "Should I invest in this stock?" chat interface connecting users with LLM agents, PostgreSQL database tables, memory theses, and market briefings. The gateway provides a conversational research terminal for interrogating previous agent decisions, market memories, causal chains (cause_and_effect), and portfolio performance.

## Architecture

### UI Architecture
- **Dedicated `/chat` terminal** (`ChatPage.tsx`): Full-page research terminal — no hero banner and no visible page title ([[entities/design-system]] action-surface rule, `.agents/rules/design-spec.md` §4a). It renders a `PageLayout maxWidth="md"` (64rem — a reading column, not a 1440px canvas) holding only an `sr-only` `<h1>` carrying "Investment Chat Gateway" followed directly by the terminal. The surface is three blocks: a status row (mark, name, `DeepSeek Flash · 6 database tools · Live DB connected`, Clear), the chat surface (composer, plus the transcript once a conversation exists), and the suggested-inquiry grid. A fresh conversation starts with **zero messages**, so only the compact status row precedes the input: no greeting paragraph and no reserved message area sit above it (§4b.1 allows exactly one compact status indicator before the primary control). This is the primary entry point for the chat gateway.
- **Route metadata** (`apps/web/src/routes/chat.tsx`): the route declares a `head()` built from the shared `seo()` helper (`~/lib/seo`), emitting the document title `Investment Chat Gateway | Benchify` and the description "Interrogate autonomous trading agents, query memories and causal chains, and evaluate investment theses against live trade history." The visible page carries no title block, so the document title and the `sr-only` `<h1>` are the only names the surface exposes.
- **Floating drawer widget** (`ChatWidget.tsx`): Previously rendered globally, now unused in the root layout. The widget component still exists but is not currently rendered on any page.
- **Client-only terminal with an empty-state skeleton** (`ChatFrame.tsx`): the message list is seeded from `localStorage`, which the server cannot read, so rendering `ChatInterface` during SSR produced React error `#418` (`args[]=HTML` / `args[]=text`) on every reload that carried saved history — roughly a quarter of recorded `/chat` pageviews. `ChatPage` therefore wraps the terminal in `<ClientOnly fallback={<ChatFrameSkeleton isFullPage />}>` from `@tanstack/react-router`, and SSR ships only the skeleton. The skeleton is a static twin of the **empty state**, all three blocks included: it emits `CHAT_SHELL_CLASS`, the shared `<ChatStatusRow>` (same name and meta copy, and a Clear whose label is transparent rather than the live control's disabled styling), `chatFrameClass(isFullPage, false)` — the auto-height composer card with no transcript region — and the suggested-inquiry grid, all with transparent, non-tabbable copies of the live copy. Reserving no message area is deliberate: a fresh conversation has no messages, so an empty transcript box would push the composer below the fold on a phone. It announces itself through a single `sr-only` `role="status"` / `aria-live="polite"` span reading "Loading conversation" — not `aria-busy` on the frame, which is removed wholesale at hydration and would defer its announcement forever. See [[concepts/hydration-symmetry]] rule 5.

### Chat Components
- **ChatInterface**: Core component providing message stream, composer, tool trace accordion, and prompt chips. Handles localStorage persistence (`benchify_chat_messages_v2`) and auto-scrolling; it only ever runs client-side, so its lazy `useState` storage read is safe. Selecting a suggested card or a follow-up question **loads the composer and focuses it** — sending is always an explicit click on Send (or Ctrl/Cmd+Enter) — and the context chips append their prompt text to the composer rather than injecting invisible context. "Promote to Memory" is offered on live assistant answers; the legacy greeting message is stripped on load and never promoted.
- **ChatPage**: Wraps the terminal in a `PageLayout maxWidth="md"` with only an `sr-only` page heading, then in `<ClientOnly>` with the empty-state skeleton as fallback.

### Tool Suite (6 specialized tools)
The chat agent (DeepSeek Flash) uses these tools against Supabase:

1. **search_memories_and_theses**. Searches `memories` and `cause_and_effect` tables by ticker or keyword. Returns memory cards, causal links, and importance scores.
2. **get_stock_context_and_trades**. Retrieves recent trades, execution prices, buy/sell theses, and model decisions from the `trades` and `decisions` tables.
3. **get_market_sentiment_and_newsletter**. Fetches the latest `market_feeling` entry (including the rolling `news_summary` AI synthesis and `market_direction`) and the latest `generated_newsletters` entry.
4. **get_recent_market_news**. Returns breaking wire headlines from `intraday_market_news` (`jev_choice = MARKET_MOVING`, windowed by `event_timestamp` with `gte`, default last 24h, `limit` clamped 1–20, `hours` clamped 1–72) plus the latest `market_feeling.news_summary` (with its `created_at` and a `news_summary_unavailable` flag when the synthesis read fails). Added so pre-market and overnight "why is the market moving" questions have a deterministic news source.
5. **query_database_table**. Generic safe read-only SQL query against permitted tables, including `intraday_market_news` (default order `event_timestamp`) and `market_feeling.news_summary`.
6. **get_my_saved_theses**. Retrieves user-saved private theses and notes from `chat_memories` by ticker or keyword. Only accessible when authenticated.

### Private memory promotion workflow
Users can promote assistant answers into structured private theses instead of saving full chat logs or running unbounded self-critique loops:
- **Review panel (in-flow).** Clicking "Promote to Memory" opens the in-flow `PromoteMemoryPanel.tsx` (no modal) and calls `distillChatMemoryFn` on the server. The function distills the exchange into ticker, core thesis, tags, and an importance score between 1 and 10, with manual edits and an optional prompt to re-distill.
- **Strict storage isolation.** Saved theses live in `chat_memories` with `user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE`. Row-level security restricts read, write, update, and delete actions to `auth.uid() = user_id`.
- **Agent boundary.** Automated engine agents and the daily predictor query public benchmark `memories` where `user_id IS NULL`. They never read `chat_memories`. This keeps user notes private and blocks prompt injections from entering automated trading pipelines.

### Deep Links & Context Sharing
- **Daily Market Briefings**: Briefing pages have a "Discuss in AI Chat" button pre-populating the query with the newsletter title and summary.
- **Memory Cards**: Memory cards have "Discuss in Chat" links that carry the memory content and ticker into `/chat`.
- **Asset Theses**: Asset modal views feature "Ask AI Gateway ($TICKER)" deep-links.

### Authorization
- `/chat` is gated at the route (`beforeLoad` redirects an unauthenticated visitor to `/login` with the return path); inside the terminal there is no per-email allowlist and no in-page beta gate.
- Server functions enforce `requireSignedInCaller` (`apps/web/src/features/chat/chat-server.ts`) so guests fail closed with an error rather than falling through to a free tier. Signed-in callers route through Free LLM Proxy `auto-go` ([[entities/free-llm-proxy]]), and off-topic strikes are tracked per `ownerKey` ([[entities/chat-tools]]).

### Conversation History & Next Best Questions
- Messages are persisted to `localStorage` under key `benchify_chat_messages_v2`; an empty list removes the key.
- A fresh conversation starts empty. The old welcome greeting (including the original waved variant) is no longer rendered, and a stored history that opens with **any** greeting-shaped assistant message (`isLegacyGreeting()`: "welcome" plus "chat gateway", index 0 only) has it stripped on load, so the composer is the first control on a restored page too.
- **Contextual Follow-up Questions**: On each turn, the assistant generates 2-3 tailored follow-up queries enclosed in `<suggested_questions>` tags. The server sanitizes the text, extracts the questions array, and the UI renders them below the latest assistant message; selecting one loads the composer.
- A "Clear" button (disabled until there is history or text) resets the conversation to the empty state and removes the stored key.

## Tool Execution Flow

1. **System prompt** instructs the LLM to use tools, format responses with Markdown, and end responses with structured `<suggested_questions>` blocks.
2. **executeSingleStep**: Sends messages to the Free LLM Proxy `auto-go` endpoint (not direct DeepSeek) with tool definitions.
3. **processToolCalls**: For each tool call, executes the appropriate backend function, accumulates a `ToolTrace` with tool name and summary.
4. **MAX_TOOL_STEPS = 4**: Up to 4 back-and-forth rounds of tool calls allowed.
5. **ToolTraces and Suggested Questions** are extracted and returned with the final assistant message for interactive UI display.

### Dropped connections, turn deduplication, and the LLM timeout

A chat turn is one long POST (2–4 sequential `auto-go` completions, 15–30 s) and mobile browsers can sever the connection mid-flight (nginx logs 499, cloudflared `context canceled`). The turn is therefore idempotent:

- **`requestId` per turn**: `ChatInterface` generates `turn-<base36 time>-<n>-<random>` and sends it with `messages`. `sendChatTurnOnce` keys an in-memory registry by `ownerKey:requestId` (ids are capped at 128 chars), so a retry with the same id attaches to the job already running — or collects an answer that finished after the socket died — without paying for a second tool loop. Settled turns stay recoverable for 5 minutes; rejected turns are dropped so the next attempt starts fresh.
- **Client retry**: a `TypeError` matching `Failed to fetch` / `NetworkError` / `Load failed` is retried after 700 ms, 1.5 s and 3 s while the status row reads "Connection dropped — reconnecting to Benchify AI...". After the budget is spent the alert shows `CHAT_NETWORK_LOST_MESSAGE` (never the raw browser string), the question returns to the composer, and the next manual Send reuses that turn's `requestId`.
- **60 s per-call ceiling**: `callProxy` passes `AbortSignal.timeout(LLM_CALL_TIMEOUT_MS)` on every gateway fetch; a `TimeoutError` becomes "The model gateway took longer than 60 seconds to respond. Please try again." (not retried). The registry is process-local, so a web-app restart or failover forgets in-flight turns; the next Send then starts a new run.

## Related

- [[entities/web-app]] — Parent web application
- [[entities/database]] — Supabase tables and schemas
- [[entities/generated-newsletters]] — Newsletter pages with deep links
- [[concepts/memory-feedback]] — Long-term memory reflection system
- [[concepts/rag-strategy]] — Retrieval augmented generation patterns
- [[concepts/page-surface-conventions]] — action-surface title and primary-action ordering rules
