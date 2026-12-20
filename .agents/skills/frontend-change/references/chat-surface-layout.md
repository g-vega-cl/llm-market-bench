# Chat and agent surface layout

Applies to `/chat`, copilot panels, drawers and any surface whose primary job is a
conversation. The composer is the product; everything else is scaffolding around it.

## Composer first (always-on)

- A fresh conversation starts with **zero messages** (`ChatMessage[]` empty). No greeting
  bubble, no welcome paragraph, no reserved transcript box above the input. The transcript
  renders only while `visibleMessages.length > 0`.
- The welcome copy lives in the textarea `placeholder` plus one muted caption under the form
  ("Reads trades, memories, briefings, and execution logs. Ctrl + Enter sends."). A paragraph
  card above the composer is the anti-pattern: on a phone it pushes the input below the fold
  and the surface reads as a press release instead of a tool.
- Users judge "where do I type" in one glance. If the first control on the page is not the
  input, the layout is wrong regardless of how good the copy is.

## Selection loads, never sends

- Suggestion cards, follow-up questions and context chips **load the composer and focus it**.
  Sending is always explicit (Send button, or Ctrl/Cmd+Enter from the textarea).
- Auto-send on card click removes the chance to edit and turns the grid into a link farm.
- Context chips append their prompt text into the box so the user sees exactly what will be
  sent. Do not rewrite the outgoing payload with context the user cannot see — explicit over
  implicit is a standing preference on this app.

## Two states, two boxes

- **Empty** — status row, then the composer card at auto height. Nothing else claims space.
- **Conversation** — the same card gains an internally scrolling transcript *above* the
  composer, bounded so the input stays put instead of drifting down the page.
- The pre-hydration skeleton must mirror the **empty** state, *every page block included*:
  status row, composer card and the suggested-inquiry grid. Skeleton message bubbles reserve a
  region that does not exist yet, so the swap shifts the page; a twin that stops after the chip
  row leaves the whole grid to pop in one frame after hydration (document height 640 -> 848 at
  360px) — the same defect with the sign flipped. Put a `data-chat-card` attribute on the live
  card too, so parity tests can compare the twin and the terminal by selector.

## Frame height

Never derive the frame height as `h-[calc(100vh-140px)]`. The offset has to cover the sticky
navbar, the page's own vertical padding, the status row and the gap between blocks; at 140px
the Send control lands below the fold at 390x844 (measured: `y=863` against `vh=844`).

Use a **`max-height` alone** — `max-h-[calc(100vh-260px)]` — on the conversation state and let
the `flex-1 min-h-0 overflow-y-auto` transcript absorb the shrink. Never pair it with a
`min-height`: CSS resolves `min-height` over `max-height`, so under ~680px of viewport the
smaller cap is inert and the taller floor wins (measured at 360x640: computed max 380, rendered
420, composer dragged 94px down with no compensating scroll).

Keep the input reachable instead of enlarging the offset: on message growth call
`inputRef.current?.scrollIntoView({ block: 'nearest' })` — it scrolls nothing when the composer
is already visible — and gate it on a ref initialised to the mount-time message count, or a
restored history scrolls the page on first paint.

Scroll the transcript with its **own** scroll position, never with `scrollIntoView` on an end
sentinel. `scrollIntoView` walks every scrollable ancestor, the document included, so a sentinel
both scrolls the list and drags the page (measured: `scrollY` 0 -> 77 at 360x640 on a restored
history, 0 -> 35 at 390x844 — the whole page slides to its maximum on load). Put the ref on the
`role="log"` element and assign `transcript.scrollTop = transcript.scrollHeight` (or
`transcript.scrollTo({ top, behavior: 'smooth' })`) in the effect.

Verify by measuring the Send `bottom` against the viewport at 360x640, 390x844 and 1280.

## Status row geometry

- Two rows beat one wrapped row: identity row (mark + name + Clear) and a second line with the
  meta copy. At 342px of usable width a single row wraps the meta to three lines and the block
  grows to ~134px; two rows measure ~86px and put the textarea ~50px higher.
- One meta line carries model, tool count and connection state — derive the count from the tool
  inventory rather than typing a number that drifts.
- Clear is disabled until there is history or text, resets messages to `[]`, removes the
  storage key, and returns focus to the composer.

## Persistence

- Persist to `localStorage` only from a client-only subtree; an empty message list removes the
  key instead of writing `[]`.
- Strip any legacy greeting message on load so histories written by an older build cannot
  resurrect the paragraph the redesign removed — but match by **shape**, not by today's string:
  `role === 'assistant' && /welcome/i.test(content) && /chat gateway/i.test(content)`, index 0
  only. Exact-string equality against the current constant misses every earlier wording (the
  first build opened with a wave emoji and the same sentence); the page then opens in
  conversation mode with the greeting still on screen, no inquiry grid, and a Promote button
  attached to the greeting. Before choosing the shape, `git log -p --all -- <file>` the constant
  and confirm every shipped variant is caught.
- Give each message a client-assigned `id` and key the list on it. `noArrayIndexKey` fails the
  build for `key={idx}`, and content-derived keys collide exactly when a user re-sends the same
  prompt — ordinary once the cards load instead of send. Restored histories get positional ids
  (`stored-0`, ...), which are stable because a history is append-only.

## Failure path: roll the optimistic turn back

- Appending the user turn before the request is fine, but the `catch` must undo it
  (`setMessages(previousMessages)`), not only restore the draft. Restoring the draft alone leaves
  the unanswered turn in state, the persist effect writes it, and the retry sends the same
  question twice in one payload (observed: storage reads `[user]` after one failed send and
  `[user, user, assistant]` after the retry).
- Assert the store, not just the UI: after a rejection, the storage key is absent, the textarea
  holds the question, `role="alert"` carries the message, and the retried call's `messages` holds
  exactly one user turn.
- Announce all three async states: the transcript is `role="log" aria-live="polite"
  aria-relevant="additions"`, the error banner is `role="alert"`. Without a live region the
  loading row, every answer and every failure are silent — the only announcement a screen reader
  gets is the skeleton's "Loading conversation" span, which hydration destroys.

## Class budgets the design tests enforce

`apps/web/src/test/design-variant-budget.test.tsx` scans **string literals** per file: it takes
only the first `text-*` size and first `font-*` weight in each literal, so a file may use at most
two (size, weight) combos and two border treatments (1px and 2px, or 1px and dashed).

- Body copy: `text-xs font-normal`. Controls and headings: `text-sm font-bold`. Borders: 1px only.
- `text-[15px]`, `text-base`, `font-medium` and friends fail the scan; `rounded-md` fails §5.
- No `md:`/`sm:` breakpoints — `flex-wrap` plus a grid template is the mechanism.
- Trailing action groups take `ml-auto` so they hug the right edge when the row wraps; without
  it a wrapped Send looks stranded mid-row.

## Assertions the suite needs

- Never prove class parity by iterating the constant under test
  (`for (const t of CHAT_INPUT_BOX_CLASS.split(' ')) expect(el.className).toContain(t)`):
  deleting a token from the constant deletes it from the expectation too, so the test cannot
  fail. Name the tokens that carry meaning literally; keep the loop only as a drift guard.
- Cover the live empty state, not just its skeleton: `queryByRole('log')` must be null while
  `messages` is empty, or removing the transcript guard breaks the page with every test green.
- Cover the other half of the same invariant: the conversation card keeps its cap (compare
  `className` to `chatFrameClass(true, true)` and assert it contains no `min-h-`).
- Cover keyboard submit, focus after a card selection, whitespace-only refusal, and a rejected
  send (draft restored, `role="alert"` visible, storage left clean). A suite that only asserts
  "card fills the box" and "answer appears" misses all four.

## Chat gateway tool layer (adding or changing a `/chat` tool)

The `/chat` tools live in server modules (`apps/web/src/features/chat/chat-tools.ts`, `chat-tool-defs.ts`, `chat-table-query.ts`, `chat-server.ts`) and are mirrored in several places; wiring only the definition leaves a red suite or an unfetchable column:

- Add the definition plus an `EXPOSED_CHAT_READ_TOOLS` entry in `chat-tool-defs.ts`; add an `ALLOWED_READ_TABLES` row for any newly reachable table — its column string is also the permitted filter/order column set enforced by `query_database_table`.
- Register the executor in `TOOL_EXECUTORS` (`chat-tools.ts`) and add the bullet in the system prompt built by `buildSystemPrompt()` (`chat-server.ts`) — the model only calls a tool it is told about.
- Bump the UI mirror: `CHAT_TOOL_COUNT` in `ChatFrame.tsx` and the `/N database tools/i` assertion in `ChatPage.test.tsx` both hard-code the count (the client cannot import the server-only inventory).
- `dbClient` is cast to `{ from(table).select(cols): DbGenericQuery }`. `DbGenericQuery` in `chat-table-query.ts` declares every chained method the executors may call (`eq`, `gte`, `ilike`, `contains`, `order`, `limit`); calling a method that is not on that interface (a window filter via `.gte`, say) is a type-lie until it is added there and to the test mocks.
- Biome's `noExcessiveCognitiveComplexity` cap (15) applies to exported tool executors as well as components: extract argument clamping (`parseXArgs()`) and any secondary/fallback read into module-level helpers — a single executor mixing clamping, a query, a nested try/fallback and error returns reaches 18.
- A tool that reads a table through the public client needs the table's `GRANT SELECT ... TO anon, authenticated` and a public-read RLS policy (the `intraday_market_news` migration is the model); the service-role key never reaches the browser.
- Colocate unit tests in `chat-tools.test.ts` with a chainable in-memory mock that records the calls (`eq`, `gte`, `order`, `limit`) and returns `{ data, error }`; assert the clamped limit, the window cutoff timestamp, the table/column allowlist, and that a DB error string comes back in `result.error`.
- **When the assistant says it has "no news" / cannot explain a move, audit the tool surface before proposing a pipeline change.** Compare what each tool selects and allowlists with what the writers store: a field can be fresh in the database (`market_feeling.news_summary` rewritten by the 30-minute synthesis, rows in `intraday_market_news`) while the tool's `.select(...)` omits it or the table is absent from `ALLOWED_READ_TABLES`. The fix is usually a select-list/allowlist/new-tool change, not a faster ingest cadence.
- **Prove a server-only tool change from the running container, not the public page.** `/chat` is auth-gated (anonymous fetch answers 307 to `/login?redirect=%2Fchat`) and a chat tool executes in the server bundle. After the web watcher flips `~/.config/benchify/last-web-deploy` to `<sha> ok`, confirm `APP_COMMIT` on the container, grep inside it (`docker exec market-bench-web-app sh -c 'grep -rl "<tool name>" dist/server; grep -rl "database tools" dist/client/assets'`), fetch the client chunk from `https://www.benchify.dev/assets/<file>.js` to read the bumped count, and exercise the tool's query live: read `ARCHIVE_DB_ANON_KEY` inside Python from `apps/web/.env` (never shell-dump the file — the secret gate blocks it) and GET `<url>/rest/v1/intraday_market_news?jev_choice=eq.MARKET_MOVING&event_timestamp=gte.<iso>&order=event_timestamp.desc&limit=3` plus `market_feeling?select=news_summary,created_at&order=created_at.desc&limit=1`.
- **House error formatting and integer limits.** Supabase returns error objects — pass them through the file's `formatDbErrorMessage` helper; `String(err)` / `String(res.error)` renders `[object Object]` and makes the assertion meaningless. Clamp numeric tool args as integers (`Math.round`) before `.limit()` — PostgREST rejects a fractional limit.
- **A newest-row read of `market_feeling.news_summary` can be legitimately null.** The live daemon stamps every 5-minute row from an in-process cache; rows inserted after a restart or a failed synthesis carry no `news_summary` while an older row still holds the last good text. Scan the newest ~3 rows for the first non-empty summary (the engine explainer's precedent) instead of trusting row 1, and report null with an unavailable flag only when all are empty.
- **Wire rows are attacker-influenced text.** `headline` / `summary` come from scraped Polygon/Benzinga/FMP feeds; the engine's `core/prompt_safety.py` flattens lines, strips control/zero-width chars and `#`/backtick markers, and caps field length before they become prompt bullets, while the web tool returns them as raw JSON. Before exposing more scraped text to the chat model, apply the same flatten + per-field cap web-side (JSON encoding only bounds newlines).

## Measuring

- Photograph and measure at **360x640**, 390x844 and 1280. 360x640 is the size that exposes
  viewport-arithmetic bugs: a `min`/`max` height pair, a cap that assumes desktop chrome, or a
  composer pushed under the fold all measure clean at 390x844 and fail at 640 tall.
- Quote the textarea top, the Send `bottom`, the suggestion-card `w x h`,
  `document.scrollingElement.scrollHeight` vs viewport height, and whether
  `scrollWidth > clientWidth`.
- An auth-gated route cannot be screenshotted live — render the component to static markup and
  link the built stylesheet (`references/previewing-a-component.md`). Rebuild the CSS after any
  class you added, or the screenshot shows stale styling.
