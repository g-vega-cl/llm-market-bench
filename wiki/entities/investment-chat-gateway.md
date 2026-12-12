---
tags: [entity, chat, gateway, LLM, UI]
category: entity
---

# Investment Chat Gateway

Gated "Should I invest in this stock?" chat interface connecting users with LLM agents, PostgreSQL database tables, memory theses, and market briefings. The gateway provides a conversational research terminal for interrogating previous agent decisions, market memories, causal chains (cause_and_effect), and portfolio performance.

## Architecture

### UI Architecture
- **Dedicated `/chat` terminal** (`ChatPage.tsx`): Full-page responsive research terminal — no hero banner and no visible page title ([[entities/design-system]] action-surface rule, `.agents/rules/design-spec.md` §4a). It renders a `PageLayout maxWidth="xl"` (`flex flex-col gap-6`) holding only an `sr-only` `<h1>` carrying "Investment Chat Gateway" followed directly by the chat stream. The former "Interactive Research Terminal" section heading, its description line, and the AI-gradient hero were removed with the rest of the title block, so the primary input sits at the top of the surface per §4b ([[concepts/page-surface-conventions]]). This is the primary entry point for the chat gateway.
- **Route metadata** (`apps/web/src/routes/chat.tsx`): the route declares a `head()` built from the shared `seo()` helper (`~/lib/seo`), emitting the document title `Investment Chat Gateway | Benchify` and the description "Interrogate autonomous trading agents, query memories and causal chains, and evaluate investment theses against live trade history." The visible page carries no title block, so the document title and the `sr-only` `<h1>` are the only names the surface exposes.
- **Floating drawer widget** (`ChatWidget.tsx`): Previously rendered globally, now unused in the root layout. The widget component still exists but is not currently rendered on any page.
- **Client-only terminal with a frame skeleton** (`ChatFrame.tsx`): the message list is seeded from `localStorage`, which the server cannot read, so rendering `ChatInterface` during SSR produced React error `#418` (`args[]=HTML` / `args[]=text`) on every reload that carried saved history — roughly a quarter of recorded `/chat` pageviews. `ChatPage` therefore wraps the terminal in `<ClientOnly fallback={<ChatFrameSkeleton isFullPage />}>` from `@tanstack/react-router` (the prop carries the frame size), and SSR ships only the skeleton. The skeleton is a static twin: it uses the shared `CHAT_FRAME_BASE` / `chatFrameClass(isFullPage)` outer box and the shared `<ChatHeader>` block (same "Benchify AI Gateway" copy), with `Skeleton` bars standing in for the message bubbles and transparent, non-tabbable copies of the composer's chip labels, placeholder and Send control (the Send copy also matches the live control's dimmed empty-input state), so the twin takes the hydrated height at any viewport and the post-hydration swap inside the fixed-height frame costs no layout shift. It announces itself through a single `sr-only` `role="status"` / `aria-live="polite"` span reading "Loading conversation" — not `aria-busy` on the frame, which is removed wholesale at hydration and would defer its announcement forever — and the decorative bars are `aria-hidden`. See [[concepts/hydration-symmetry]] rule 5.

### Chat Components
- **ChatInterface**: Core component providing message stream, input, tool trace accordion, and suggested prompt chips. Handles authorization gating, localStorage persistence (`benchify_chat_messages_v2`), and auto-scrolling; it only ever runs client-side, so its lazy `useState` storage read is safe. Promotion is offered on every assistant message **except** the restored greeting, matched by role+content via `isInitialGreeting()` rather than object identity.
- **ChatPage**: Wraps the terminal in a `PageLayout maxWidth="xl"` (`flex flex-col gap-6`) with only an `sr-only` page heading, then in `<ClientOnly>` with the frame skeleton as fallback; the former section heading, description, and AI-gradient hero were removed with the rest of the title block.

### Tool Suite (5 specialized tools)
The chat agent (DeepSeek Flash) uses these tools against Supabase:

1. **search_memories_and_theses**. Searches `memories` and `cause_and_effect` tables by ticker or keyword. Returns memory cards, causal links, and importance scores.
2. **get_stock_context_and_trades**. Retrieves recent trades, execution prices, buy/sell theses, and model decisions from the `trades` and `decisions` tables.
3. **get_market_sentiment_and_newsletter**. Fetches the latest `market_feeling` entry and `generated_newsletters` entry.
4. **query_database_table**. Generic safe read-only SQL query against permitted tables.
5. **get_my_saved_theses**. Retrieves user-saved private theses and notes from `chat_memories` by ticker or keyword. Only accessible when authenticated.

### Private memory promotion workflow
Users can promote assistant answers into structured private theses instead of saving full chat logs or running unbounded self-critique loops:
- **Review modal.** Clicking "Promote to Memory" calls `distillChatMemoryFn` on the server. The function distills the exchange into ticker, core thesis, tags, and an importance score between 1 and 10. The modal supports manual edits and an optional prompt to re-distill.
- **Strict storage isolation.** Saved theses live in `chat_memories` with `user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE`. Row-level security restricts read, write, update, and delete actions to `auth.uid() = user_id`.
- **Agent boundary.** Automated engine agents and the daily predictor query public benchmark `memories` where `user_id IS NULL`. They never read `chat_memories`. This keeps user notes private and blocks prompt injections from entering automated trading pipelines.

### Deep Links & Context Sharing
- **Daily Market Briefings**: Briefing pages have a "Discuss in AI Chat" button pre-populating the query with the newsletter title and summary.
- **Memory Cards**: Memory cards have "Discuss in Chat" links that carry the memory content and ticker into `/chat`.
- **Asset Theses**: Asset modal views feature "Ask AI Gateway ($TICKER)" deep-links.

### Authorization
- Only the email `g.vega.cl@gmail.com` is whitelisted via `ALLOWED_CHAT_EMAILS`.
- Unauthorized users see a gated banner with a sign-in button listing available capabilities.

### Conversation History & Next Best Questions
- Messages are persisted to `localStorage` under key `benchify_chat_messages_v2`.
- Greeting message is prepended on fresh conversation with static suggested inquiries.
- **Contextual Follow-up Questions**: On each turn, the assistant generates 2-3 tailored follow-up queries enclosed in `<suggested_questions>` tags. The server sanitizes the text, extracts the questions array, and the UI renders interactive prompt chips below the latest assistant message.
- A "Clear" button resets history.

## Tool Execution Flow

1. **System prompt** instructs the LLM to use tools, format responses with Markdown, and end responses with structured `<suggested_questions>` blocks.
2. **executeSingleStep**: Sends messages to DeepSeek API with tool definitions.
3. **processToolCalls**: For each tool call, executes the appropriate backend function, accumulates a `ToolTrace` with tool name and summary.
4. **MAX_TOOL_STEPS = 4**: Up to 4 back-and-forth rounds of tool calls allowed.
5. **ToolTraces and Suggested Questions** are extracted and returned with the final assistant message for interactive UI display.

## Related

- [[entities/web-app]] — Parent web application
- [[entities/database]] — Supabase tables and schemas
- [[entities/generated-newsletters]] — Newsletter pages with deep links
- [[concepts/memory-feedback]] — Long-term memory reflection system
- [[concepts/rag-strategy]] — Retrieval augmented generation patterns
- [[concepts/page-surface-conventions]] — action-surface title and primary-action ordering rules
