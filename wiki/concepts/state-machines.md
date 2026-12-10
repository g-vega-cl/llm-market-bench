---
tags: [state-machines, architecture, fsm, verification, type-safety, state-minimization]
category: concept
---

# State Machines & State Space Minimization

This page serves as the canonical registry of explicit and implicit finite state machines (FSMs) across the backend engine, database, proxy services, and web frontend. It defines the valid discrete states, allowed transitions, transition guards, and catalogs implicit multi-boolean/nullable combinations targeted for systematic collapse into explicit types.

---

## 1. Core Principles of State Space Minimization

Systems with unconstrained state suffer from combinatorial explosion ($2^N$ states for $N$ boolean flags) and implicit edge states that evade unit tests. When designing or refactoring systems:

1. **Eliminate Boolean Flag Sprawl**: Never combine multiple boolean flags (`is_loading`, `is_error`, `is_ready`, `has_data`, `is_retrying`) to represent mutually exclusive lifecycle phases. Collapse them into a single discrete enum or tagged union (`State = 'idle' | 'loading' | 'success' | 'error'`).
2. **Make Illegal States Unrepresentable**: Constrain schemas and type models so invalid combinations (e.g. `data != null` combined with `error != null`, or `status == "closed"` with an active trade ID) cannot be expressed in code or stored in the database.
3. **Explicit Transition Matrices**: State mutations must flow through defined transition guards. If an event occurs in an invalid state, it must fail fast with a clear invariant error rather than silently corrupting state.
4. **Derive Rather Than Cache**: Never store duplicate mutable state across components or objects. Derive transient properties from the canonical source of truth on demand.

---

## 2. Canonical State Machine Registry

### 2.1 Trade Validation & Skeptical Verifier Pipeline

- **Source Files**: [`apps/engine/execution/validation.py`](file:///home/cv/Documents/Code/llm-market-bench/apps/engine/execution/validation.py), [`apps/engine/core/models.py`](file:///home/cv/Documents/Code/llm-market-bench/apps/engine/core/models.py), [`apps/engine/pipeline/decision_processor.py`](file:///home/cv/Documents/Code/llm-market-bench/apps/engine/pipeline/decision_processor.py)
- **Type Implementations**:
  - `ValidationStatus(Enum)` in `apps/engine/execution/validation.py`: `PASSED`, `REJECTED_HALLUCINATION`, `REJECTED_LIQUIDITY`, `REJECTED_REDUNDANCY`, `REJECTED_MARKET_CLOSED`, `REJECTED_STALE_QUOTE`, `ERROR_PROVIDER`
  - Downstream pipeline validation in `apps/engine/pipeline/decision_processor.py`: `REJECTED_MARGIN` (insufficient cash/buying power)
  - `VerificationResult.status: Literal["APPROVED", "REJECTED_VERIFICATION", "ADJUSTED_ALLOCATION"]` in `apps/engine/core/models.py`

```text
                        [Proposed Trade Signal]
                                   │
                                   ▼
                       [Deterministic Pre-Validation]
                                   │
                 ┌─────────────────┴─────────────────┐
                 ▼                                   ▼
        [ValidationStatus: PASSED]         [ValidationStatus: REJECTED_*]
                 │                         (HALLUCINATION | LIQUIDITY |
                 │                          REDUNDANCY | MARKET_CLOSED |
                 │                          STALE_QUOTE | ERROR_PROVIDER)
                 ▼                                   │
        [Pipeline Margin Check]                      ▼
                 │                            [Order Blocked]
        ┌────────┴──────────────────────────┐
        ▼                                   ▼
   [Margin OK]                    [REJECTED_MARGIN]
        │                                   │
        ▼                                   ▼
[Skeptical Verifier Agent]            [Order Blocked]
        │
   ┌────┴──────────────────────────────┐
   ▼                                   ▼
[Verification: APPROVED]       [Verification: REJECTED_VERIFICATION]
   │                                   │
   ▼                                   ▼
[Order Dispatched to Alpaca]     [Order Aborted & Logged]
```

- **Invariants**:
  - A trade can only reach Alpaca order generation if `validation_status == ValidationStatus.PASSED`, margin checks succeed, AND `verification_status == "APPROVED"` (or the model is explicitly listed in `SKIP_VERIFIER_OWNER_IDS` per `[[concepts/verifier-bypass]]`).
  - Allocation adjustments (`ADJUSTED_ALLOCATION`) must be clamped to `min_buy_threshold` before execution.

---

### 2.2 Alpaca Broker Order Lifecycle

- **Source Files**: [`apps/engine/scripts/sync_alpaca_orders.py`](file:///home/cv/Documents/Code/llm-market-bench/apps/engine/scripts/sync_alpaca_orders.py), [`apps/engine/execution/alpaca_broker.py`](file:///home/cv/Documents/Code/llm-market-bench/apps/engine/execution/alpaca_broker.py), [`apps/engine/execution/portfolio.py`](file:///home/cv/Documents/Code/llm-market-bench/apps/engine/execution/portfolio.py)
- **Database Column**: `trades.alpaca_status`
- **States**: `SUBMITTED`, `FILLED`, `CANCELED`, `EXPIRED`, `REJECTED`, `ERROR`, `BACKFILLED`, `SKIPPED_NO_POSITION`, `DISABLED`, `NO_MIRROR`

```text
                 ┌───────────────────[SUBMITTED]───────────────────┐
                 │          │               │                      │
                 ▼          ▼               ▼                      ▼
             [FILLED]   [CANCELED]      [EXPIRED]              [REJECTED]
                 ▲
                 │ (Reconstructed post-market)
           [BACKFILLED]

 [Submission Exception] ────▶ [ERROR]
 [Exit with zero pos]   ────▶ [SKIPPED_NO_POSITION]
 [No broker / no client]────▶ [DISABLED]         (mirror never attempted)
 [Non-mirrored lane]    ────▶ [NO_MIRROR]        (stamped at insert time & historical backfill)
```

- **Invariants**:
  - `SUBMITTED` is the initial state when an order is acknowledged by Alpaca API.
  - Terminal states (`FILLED`, `CANCELED`, `EXPIRED`, `REJECTED`, `BACKFILLED`, `SKIPPED_NO_POSITION`, `DISABLED`, `NO_MIRROR`) are immutable at both the PostgreSQL layer (`trg_enforce_trades_alpaca_status_transition` `BEFORE UPDATE OF alpaca_status` trigger on `public.trades`, escape hatch via `app.allow_alpaca_status_override = 'true'`) and application layer (CAS predicates `.is_("alpaca_status", "null")`, `.eq("alpaca_status", "ERROR")`, and `.eq("alpaca_status", "SUBMITTED")` in `apps/engine/scripts/sync_alpaca_orders.py`).
  - `ERROR` is reserved for 5xx/timeout/unexpected submission failures and is recoverable by `sync_alpaca_orders.py` repair (via deterministic `client_order_id`) into `SUBMITTED` or a terminal state; HTTP 4xx `APIError` rejections go straight to `REJECTED` with the reason recorded in `trades.alpaca_note`.
  - `trades_alpaca_status_check` (`db/migrations/20261126120000_add_alpaca_status_check.sql`) enforces the 10-state enum (`SUBMITTED`, `FILLED`, `CANCELED`, `EXPIRED`, `REJECTED`, `ERROR`, `BACKFILLED`, `SKIPPED_NO_POSITION`, `DISABLED`, `NO_MIRROR`, or `NULL`), and `trades_alpaca_columns_check` (`db/migrations/20261126140000_enforce_alpaca_state_machine_and_no_mirror.sql`) enforces cross-column invariants (`alpaca_order_id` + `alpaca_submitted_at` required on `SUBMITTED`/`FILLED`/`CANCELED`/`EXPIRED`; `alpaca_filled_at` required on `FILLED`; `alpaca_order_id IS NULL` on `NULL`/`ERROR`/`SKIPPED_NO_POSITION`/`DISABLED`/`BACKFILLED`/`NO_MIRROR`; `REJECTED` allows either).
  - `BACKFILLED` is reserved exclusively for post-market reconstructed fills (`[[concepts/backfilled-trades]]`).
  - `DISABLED` means *not attempted* (no broker wired, or no Alpaca client because keys are missing); `ERROR` means attempted and failed transiently/ambiguously; `REJECTED` means the broker explicitly refused the order. Do not collapse them.
  - `NO_MIRROR` marks structurally non-mirrored lanes at insert time (`daily_session_orders.py` `SHORT`/`COVER` for both lanes, `stock_picks_trading.py` `SHORT`/`SELL`/`COVER`, `sector_trading.py` `SHORT`/`COVER`, `system_portfolios.py`, `daily_trading.py` default, and `Portfolio.execute_trade(..., skip_alpaca_mirror=True)` via `execute_portfolio_trade(..., p_alpaca_status='NO_MIRROR')`) plus backfilled historical non-mirrored/silent-window trades so `sync_alpaca_orders.py` repair needs no `owner_id` prefix heuristics.
  - The ledger is authoritative: none of these values ever rolls back a ledger trade. See [[concepts/external-order-attestation]].

---

### 2.3 Daily SPY & TLT Intraday Prediction & Trading Lifecycle

- **Source Files**: [`apps/engine/tasks/daily_predictor.py`](file:///home/cv/Documents/Code/llm-market-bench/apps/engine/tasks/daily_predictor.py), [`apps/engine/tasks/bond_predictor.py`](file:///home/cv/Documents/Code/llm-market-bench/apps/engine/tasks/bond_predictor.py), [`apps/engine/analysis/daily_postmortem.py`](file:///home/cv/Documents/Code/llm-market-bench/apps/engine/analysis/daily_postmortem.py)
- **Nature**: Multi-phase temporal state machine tied to market hours (`America/New_York`).

```text
  09:15 ET                   09:31 ET                     15:57 ET                      16:15 ET
[PRE-MARKET PREDICTED] ────▶ [SESSION ENTERED]   ────▶ [POSITION LIQUIDATED] ────▶ [POSTMORTEM AUDITED]
 (prediction stored,         (quote-priced market       (close - 3 min; close - 10   (GPT-6 audit runs,
  no trade ID yet)            order, entry_trade_id      min for the close family)    root cause classified)
                              bound)
```

- **Invariants**:
  - `entry_trade_id` is assigned at 09:31 ET when the session lane writes the entry row and submits the one-share broker receipt (`[[concepts/daily-spy-live-trading]]`).
  - `exit_trade_id` is set strictly once, by the session exit at close - 3 min (15:57 ET; close - 10 min for the close family).
  - Prediction evaluation (`actual_change_pct`, `direction_hit`) requires the official 4:00 PM close bar; never evaluate using midday quotes.

---

### 2.4 Catalyst Radar 4-Stage Digestion

- **Source File**: [`apps/engine/analysis/catalyst_radar.py`](file:///home/cv/Documents/Code/llm-market-bench/apps/engine/analysis/catalyst_radar.py) (function `calculate_date_offset`)
- **Concept Page**: `[[concepts/catalyst-radar]]`
- **States**: `upcoming` $\to$ `active` $\to$ `digesting` $\to$ `expired`

```text
  [upcoming] ───────────────▶ [active] ───────────────▶ [digesting] ───────────────▶ [expired]
(delta_days > 0,              (delta_days == 0,         (-3 <= delta_days < 0,        (delta_days < -3,
 catalyst in future)           event today)              event occurred 1-3d ago)      catalyst historical)
```

- **Invariants**:
  - Monotonic chronological progression: calculated deterministically from the target event date relative to current evaluation date.
  - Vector similarity clustering occurs during `upcoming` and `active` to link incoming events to persistent macroeconomic narratives.

---

### 2.5 Free LLM Proxy Provider Cooldowns & Live Intraday Streaming

- **Source Files**: [`apps/free_llm_proxy/circuit_breaker.py`](file:///home/cv/Documents/Code/llm-market-bench/apps/free_llm_proxy/circuit_breaker.py), [`apps/free_llm_proxy/server.py`](file:///home/cv/Documents/Code/llm-market-bench/apps/free_llm_proxy/server.py), [`apps/free_llm_proxy/router.py`](file:///home/cv/Documents/Code/llm-market-bench/apps/free_llm_proxy/router.py), [`apps/engine/trading/runner.py`](file:///home/cv/Documents/Code/llm-market-bench/apps/engine/trading/runner.py), [`apps/engine/trading/tape_stream.py`](file:///home/cv/Documents/Code/llm-market-bench/apps/engine/trading/tape_stream.py)
- **Current Runtime Nature**:
  - `CircuitBreaker` in `apps/free_llm_proxy/circuit_breaker.py` tracks provider cooldown timestamps via `_cooldowns: dict[str, float]` and consecutive failure counts via `_failures: dict[str, int]`.
  - A provider is deemed healthy when `now >= cooldown_until`. On HTTP 429 or 2 consecutive 5xx errors, cooldown is set to `now + default_cooldown_seconds` (or parsed `retry-after`).
  - **Deterministic 4xx cooldown**: `_DETERMINISTIC_4XX = frozenset({400, 403, 408, 409, 413, 422})`. These client errors are not transient — they mean the provider cannot serve *this* request at any shape (e.g. Groq's 413 payload-too-large, or a 400 malformed request). They trip an immediate cooldown exactly like a 429, so the provider is skipped on the next attempt instead of being re-probed head-on on every request.
  - **Prompt-size pre-dispatch exclusion**: providers declare an optional `max_prompt_tokens` (Groq: `8000`) in `providers.json`. `Router.get_candidate_chain(requested_model, prompt_tokens=...)` estimates the request size with `estimate_prompt_tokens` (~4 chars/token over message `content` strings and text parts) and drops any provider whose documented ceiling is below the estimate before a round trip is ever attempted. A guaranteed 413 therefore never reaches the network.
  - Routing is cost-segmented: paid providers (`billing: "paid"`) are never placed ahead of a cooling free candidate for the `auto-go` alias. Paid eligibility is fail-closed through an `auto_aliases` allowlist, and a paid provider is skipped entirely when its live model catalog is unavailable.
  - The breaker is per provider, not per cost class: `opencode-go` participates in the same cooldown FSM as free providers, but its healthy state never pre-empts the free cooling segment.

```text
       [Provider Healthy: now >= cooldown_until]
                           │
   (HTTP 429 | 2 consecutive 5xx | deterministic 4xx:
    400, 403, 408, 409, 413, 422)
                           ▼
     [Tripped Cooldown: now < cooldown_until]
                           │
             (cooldown seconds elapse)
                           ▼
                  [Provider Healthy]
```

---

### 2.6 Frontend Query Settlement Gate

- **Source File**: [`apps/web/src/lib/query-client.tsx`](file:///home/cv/Documents/Code/llm-market-bench/apps/web/src/lib/query-client.tsx)
- **Concept**: `isQuerySettled(queries, isTransitionPending)`
- **Problem Solved**: Prevents UI flicker, layout shift, and volatile badge popping by collapsing multi-boolean TanStack Query and React states into a binary gate.

```text
┌────────────────────────────────────────────────────────┐
│ Input States:                                          │
│ - query.isPending                                      │
│ - query.isFetching                                     │
│ - query.isPlaceholderData                              │
│ - isTransitionPending (useTransition)                  │
└───────────────────────────┬────────────────────────────┘
                            │
                            ▼
              [isQuerySettled() Evaluation]
                            │
           ┌────────────────┴────────────────┐
           ▼                                 ▼
       [SETTLED]                        [UNSETTLED]
   (Render secondary actions,       (Render stable container,
    interactive badges, D3 charts)   lock secondary telemetry)
```

### 2.7 Daily Stock Picker Arena (`daily_stock_baskets` & `daily_stock_picks`)

- **Source Files**: [`apps/engine/tasks/stock_picker.py`](file:///home/cv/Documents/Code/llm-market-bench/apps/engine/tasks/stock_picker.py), [`apps/engine/tasks/evaluate_stock_picks.py`](file:///home/cv/Documents/Code/llm-market-bench/apps/engine/tasks/evaluate_stock_picks.py), [`db/migrations/20261112000000_create_daily_stock_picks.sql`](file:///home/cv/Documents/Code/llm-market-bench/db/migrations/20261112000000_create_daily_stock_picks.sql)
- **States**: `pending` $\to$ `evaluated` | `cancelled`

```text
  09:17 ET (stock-picker)              16:05+ ET (evaluate-stock-picks)
         [pending] ──────────────┬──────────────▶ [evaluated] (valid RTH open > 0 & close)
                                 └──────────────▶ [cancelled] (halt / missing / sub-cent open)
```

- **Invariants**:
  - `chk_pick_evaluation_invariants` enforces that `pending` picks keep `evaluated_at`, `is_hit`, and `close_price` null; `evaluated` picks require `open_price > 0` (checked after 2-decimal rounding) and non-null `close_price`, `stock_return_pct`, `position_return_pct`, `is_hit`, and `evaluated_at`; `cancelled` picks require `is_hit IS NULL`.
  - `session_skip_reason` in `apps/engine/tasks/stock_picker.py` refuses morning overwrites once any basket for `target_date` is `evaluated`, even with `--force`.
  - Evaluation batch upserts merge `{**orig, ...updates}` with `on_conflict="id"` so PostgreSQL `NOT NULL` checks during `INSERT ... ON CONFLICT DO UPDATE` never reject partial payloads, and `cancelled` baskets explicitly clear all six performance metrics.

### 2.8 Dynamic Chunk Error Recovery (`ChunkRecoveryPhase`)

- **Source Files**: [`apps/web/src/utils/chunk-reload.ts`](file:///home/cv/Documents/Code/llm-market-bench/apps/web/src/utils/chunk-reload.ts), [`apps/web/src/components/ui/DefaultCatchBoundary.tsx`](file:///home/cv/Documents/Code/llm-market-bench/apps/web/src/components/ui/DefaultCatchBoundary.tsx)
- **States**: `checking` (pre-commit render) $\to$ `reloading` $\to$ `dispatched` | `circuit_open`
- **Invariants**:
  - `claimChunkReloadAttempt()` atomically validates `sessionStorage` retry state (`Number.isFinite` and non-negative) and fails closed (`circuit_open`) whenever storage is unavailable, throws `SecurityError`/`QuotaExceededError`, or holds corrupted `NaN` values, preventing infinite reload loops.
  - `DefaultCatchBoundary` claims the slot once per error identity, defers telemetry + dispatch by one macrotask so parent `PostHogProvider` `init()` completes on cold root-level errors, reports `auto_reloaded` truthfully to PostHog (`captureException`), transitions to `dispatched` inside the timer callback before calling `reloadAtTarget()`, and enforces same-origin `#hash`-safe reloading.

### 2.9 Investing Style Diagnostic Session (`QuizSession`)

- **Source Files**: [`apps/web/src/features/personality/quiz-session-helpers.ts`](file:///home/cv/Documents/Code/llm-market-bench/apps/web/src/features/personality/quiz-session-helpers.ts), [`apps/web/src/features/personality/PersonalityQuizPage.tsx`](file:///home/cv/Documents/Code/llm-market-bench/apps/web/src/features/personality/PersonalityQuizPage.tsx), [`apps/web/src/routes/personality.tsx`](file:///home/cv/Documents/Code/llm-market-bench/apps/web/src/routes/personality.tsx)
- **Entity Page**: [[entities/personality-quiz]]
- **States**: `answering` (`stepIndex`, `answers`, `checkpoint: number | null`) | `result` (`mode: 'quiz_match'`, `quizAnswers`) | `result` (`mode: 'inspect'`, `archetypeId`, `quizAnswers`)
- **Invariants**:
  - Illegal `{ phase: 'result', quizAnswers: null, inspectedArchetypeId: null }` states are unrepresentable; `mode: 'quiz_match'` always holds non-null `quizAnswers` and `mode: 'inspect'` always holds a concrete `archetypeId`.
  - Selecting your own matched archetype in `archetype-switcher` transitions back to `mode: 'quiz_match'` rather than showing `buildSharedArchetypeResult`'s reference `98%` fit.
  - `/personality` route passes `onArchetypeSearchChange` using TanStack Router `navigate({ replace: true })`; self-emitted search updates tracked via FIFO `pendingSelfSearchesRef` keep `quizAnswers` intact even across pipelined transitions, while external `?archetype=` transitions or bare `/personality` navigations cleanly re-seed `session`.
  - Async clipboard copy updates `copiedArchetype` inside a `useEffect`-maintained `activeResultArchetypeRef` guard without render-phase ref mutation.

### 2.10 Cedar Sanctuary Backdrop (`MotionState` & `EntranceState`)

- **Source Files**: [`apps/web/src/features/home/backdrop/GardenBackdrop.tsx`](file:///home/cv/Documents/Code/llm-market-bench/apps/web/src/features/home/backdrop/GardenBackdrop.tsx), [`apps/web/src/features/home/backdrop/garden-scene.ts`](file:///home/cv/Documents/Code/llm-market-bench/apps/web/src/features/home/backdrop/garden-scene.ts)
- **Entity Page**: [[concepts/living-scene-backdrops]]
- **States**:
  - `MotionState = 'running' | 'idle' | 'paused'` (eliminates illegal simultaneous `{ running: true, reduced: true }` flags)
  - `EntranceState = { kind: 'animating'; elapsed: number } | { kind: 'settled' }`
- **Invariants**:
  - System `prefers-reduced-motion: reduce` and explicit pause transitions (`settleAndPause`) atomically cancel timeouts/`rAF` and advance `entrance` to `{ kind: 'settled' }`, preventing partially clipped mid-entrance frames.
  - A `0x0` deferred mount does not advance `EntranceState` offscreen; animation begins once `buildLayers()` initializes a non-empty `Scene`.
  - `buildLayers()` checks `(width, height, dpr, atmosphere, backingWidth, backingHeight)` before allocating or clearing offscreen canvases.

### 2.11 `/build` Bot Builder Conversation (`BuilderPhase`) & Run Status Poll

- **Source Files**: [`apps/web/src/features/recipes/builder/builder-phases.ts`](file:///home/cv/Documents/Code/llm-market-bench/apps/web/src/features/recipes/builder/builder-phases.ts), [`apps/web/src/features/recipes/builder/use-builder-chat.ts`](file:///home/cv/Documents/Code/llm-market-bench/apps/web/src/features/recipes/builder/use-builder-chat.ts), [`apps/web/src/features/recipes/builder/CompiledBotWorkspace.tsx`](file:///home/cv/Documents/Code/llm-market-bench/apps/web/src/features/recipes/builder/CompiledBotWorkspace.tsx), [`apps/web/src/features/recipes/builder/compiled-bot-status.tsx`](file:///home/cv/Documents/Code/llm-market-bench/apps/web/src/features/recipes/builder/compiled-bot-status.tsx), [`apps/web/src/features/recipes/utils/use-latest-recipe-run.ts`](file:///home/cv/Documents/Code/llm-market-bench/apps/web/src/features/recipes/utils/use-latest-recipe-run.ts)
- **Entity Page**: [[concepts/recipe-builder-compiler]]
- **States**:
  - `BuilderPhase = 'idle' | 'queued' | 'compiling' | 'align' | 'question' | 'declined' | 'ready' | 'error'` — one derived value from `(error, job status, reply, activeAlignment)`, rendered by `BuilderStatusStrip`; no boolean fan-out for "loading"/"failed". `signed-out` was removed with the sign-in gate: an anonymous visitor compiles under the signed `bfy_guest` identity, so there is no phase to park.
  - `WorkspaceStatus` (`compiled-bot-status.tsx`): discrete union (`prompt_needed` > `run_in_flight` > `fallback_template` > `live_recommended` > `saved` > `ready`) derived from `deriveWorkspaceStatus()`, preventing contradictory states (e.g. showing `"Enable Live (30m)"` warnings when the bot is already scheduled live — `live_recommended` is guarded by `!isCurrentlyScheduledLive` — or masking `CLOSEST WORKING TEMPLATE` behind `LIVE RECOMMENDED`).
  - `LiveStateView` (`BuilderBotLiveStatus.tsx`): the schedule axis rendered as the **first block** of the compiled workspace, rendered from a **tri-state** `isScheduledLive: boolean | null` (`resolveScheduledLive` in `compiled-bot-status.tsx`) — `SCHEDULE UNKNOWN` (`null`: neither the owned live snapshot nor the 20-row My Bots window answered) → `PAUSED` → `LIVE ON (30m)`; Turbo is signalled only in the next-run line (`Next run within 5m (Turbo) · <n>m left`), keeping the badge time-independent so it cannot disagree across hydration or re-announce. Next run is `getNextLiveSlotLabel(now)` while live, and `Next run unknown` / `Next run Paused` otherwise. A summary without a proven owner (`isOwner !== true`) is ignored, and a row mutated on this page outranks the loader snapshot. Separate from `WorkspaceStatus`, which no longer has a `live_active` member (both `live_recommended` and `fallback_template` are guarded by `isCurrentlyScheduledLive === false` instead), so a live bot falls through to `SAVED BOT` on the work axis and a live bot with an unsaved draft shows both facts at once. Last-turn axis: `completed | failed | running | queued | cancelled` plus the raw status for anything unknown, `No live turns yet` when the read succeeded, `Live history not loaded` when the snapshot is unknown.
  - Compile transport: `idle` $\to$ `queued` (row pending) $\to$ `compiling` (row processing) $\to$ `align` (or `question`, waits for the user) $\to$ `queued` … $\to$ `ready` | `declined` (non-trading security refusals only) | `error`.
  - Backtest run poll: `no run` $\to$ `pending` $\to$ `processing` $\to$ `completed` | `failed` | `cancelled`; only `pending`/`processing` is polled (`refetchInterval`), so a settled run costs one read.
- **Invariants**:
  - A reply is accepted only when `isCompilerReply()` validates it (an `ok` strategy must pass `validateStrategy`, `summary`/`warning` must be strings when present, and `declined` requires a non-empty `reason`); `sanitizeCompileResult()` promotes any trading `declined` reply (`!isNonTradingRefusal(parsed)`) server-side into a runnable fallback `ok` bot with a live-execution `warning`, and `useBuilderChat.finish()` enforces the same guard client-side. The transport resolves an envelope-less response to `undefined`, so the boundary asserts with `assertServerFnResult()` instead of dereferencing it.
  - `error` and `reply` are never both set: a failed compile clears the reply, so question buttons cannot stay clickable beside a failure message.
  - `inFlight` is a ref latch, not state — two clicks in one tick must not spend two metered compiles.
  - The conversation is **not** persisted: there is no parked-idea cookie or localStorage draft, so a reload starts from `STEP 1 · NOW` with an empty box. The only state that survives a reload is a compile that is already queued — `apps/web/src/features/recipes/builder/queued-compile.ts` writes `{ jobId, idea, enqueuedAt }` to `sessionStorage` after `enqueueCompileFn` returns, `useBuilderChat` adopts it on mount into the box only (`isRestoring`, with `messages` still empty so the SSR frame and the hydrated frame match), and every settle path — completed, failed, cancelled, abandoned, `reset()` — clears it. The strip counts from `enqueuedAt`, the abandon window counts from mount and skips a `processing` row, a `null` poll is a settle rather than a pending job, and the record expires after ten minutes (or if dated more than five seconds ahead). A reload mid-compile therefore reattaches to the row instead of spending a second token, and a job that already settled while the tab was away renders its result on the first poll.
  - The compile is a queued job (`mode='compile'`, `payload_json`, 60s worker timeout); the meter is spent in the worker immediately before the provider call. Enqueue itself is one Postgres transaction (`enqueue_builder_compile`): single-flight (cap 1), the burst window and the guest meter, with no signed-in daily check — an account overflow fails the job in the worker instead. See [[concepts/recipe-compile-queue]].
  - An unclaimed job cannot strand the user: the client cancels its own `pending` row at 5 minutes (`QUEUE_ABANDON_MS` → `FAILED` + Try again) and the daemon fails unclaimed rows at 10 minutes (`fail_stale_compile_jobs`), releasing the cap either way. A `pending` job costs no meter.
  - The strip's elapsed clock is `aria-hidden` and outside the polite live region, so a countdown does not queue one screen-reader announcement per second.
  - `BuilderBotLiveStatus` puts `role="status" aria-live="polite"` on the state badge only, matching `BuilderStatusStrip`: a state the user just caused (enable, pause, turbo) is announced once, while the minute-aligned next-run label stays outside the region and never announces. The loader hands the block a `RecipeLiveSummary` (`toLiveSummary()` strips trades, the equity curve and older runs), refreshed by `useRecipeLiveSummary` on window focus when older than a minute, and the money line prints `as of <read time>`. The ledger line renders only when `total_equity` is a finite number — an unknown ledger shows `Live history not loaded` and no money, never `$0` — and it prints cents with no return percentage, because no column stores the bot's starting balance. `CompiledBotWorkspace` derives the schedule through `resolveScheduledLive()` (`compiled-bot-status.tsx`), not from the 20-row My Bots window alone: an owned snapshot wins, an in-page mutation wins over the snapshot, an unsaved draft with no id is known-paused, and no source means unknown. The advisory branches (`run_in_flight`, `fallback_template`, `live_recommended`) only advise going live when the schedule is **known paused** (`isCurrentlyScheduledLive === false`) — an unknown schedule must never render "Enable Live".

---

### 2.12 `/recipes` Bot Card Open & Mutation Lock (`BotCardPendingDestination`)

- **Source Files**: [`apps/web/src/features/recipes/components/BotCard.tsx`](file:///home/cv/Documents/Code/llm-market-bench/apps/web/src/features/recipes/components/BotCard.tsx), [`apps/web/src/features/recipes/utils/pending-recipe-nav.ts`](file:///home/cv/Documents/Code/llm-market-bench/apps/web/src/features/recipes/utils/pending-recipe-nav.ts), [`apps/web/src/features/recipes/pages/RecipeDashboardPage.tsx`](file:///home/cv/Documents/Code/llm-market-bench/apps/web/src/features/recipes/pages/RecipeDashboardPage.tsx)
- **Entity Page**: [[entities/recipe-studio]]
- **States**:
  - `BotCardPendingDestination = 'workspace' | 'live' | null` — derived, never stored: `pendingRecipeTarget(router.state.status, router.state.location)` reads the in-flight location the router publishes at navigation start (`/recipes/<id>` or `/recipes/<id>/edit` or `/build?recipeId=<id>` redirect → `workspace`, `/recipes/live/<id>` → `live`, pathname checked before search so a stray query cannot reclassify a live-page navigation). A failed or aborted navigation clears it for free.
  - Card lock = `isLocked || isOpening`, where `isLocked` covers a live-toggle / removal mutation and `isOpening` the card's own navigation; both links lose their `href` and both buttons disable.
- **Invariants**:
  - No latch of our own: the duplicate-click guard reads `router.state.status` synchronously, because `navigate()` sets `status = 'pending'` inside the first click's call stack. A private ref latch strands on any click that never starts a navigation (ctrl/cmd-click, click on an already-inert link) and leaves the affordance silently dead until remount.
  - Modified/aux clicks (`metaKey`, `ctrlKey`, `shiftKey`, `altKey`, `button !== 0`) are never swallowed — they open a new tab/browser path and must reach the browser.
  - `aria-busy` sits on the actions row, never on an ancestor of the `role="status"` line, so AT cannot suppress the in-flight announcement; `role="status"` implies the polite region, so no duplicate `aria-live`.
  - A mutation in flight locks navigation for the same reason the Studio's `isBusy` locks execution: leaving the page discards the mutation's in-flow success/error message.

---

### 2.13 Auth Sign-In Card (`AuthPhase`)

- **Source Files**: [`apps/web/src/shared/auth/components/Auth.tsx`](file:///home/cv/Documents/Code/llm-market-bench/apps/web/src/shared/auth/components/Auth.tsx), [`apps/web/src/shared/auth/pending-auth.ts`](file:///home/cv/Documents/Code/llm-market-bench/apps/web/src/shared/auth/pending-auth.ts), [`apps/web/src/routes/auth_.callback.tsx`](file:///home/cv/Documents/Code/llm-market-bench/apps/web/src/routes/auth_.callback.tsx)
- **Entity Page**: [[concepts/google-only-auth]]
- **States**:
  - `AuthPhase = { kind: 'idle' } | { kind: 'redirecting' } | { kind: 'error'; message: string }` — collapses `isSubmitting`, `errorMessage`, and URL `errorCode` seeding into one mutually exclusive union.
- **Invariants**:
  - `handleGoogleLogin` rejects re-entry while `phase.kind === 'redirecting'` and wraps `markPendingGoogleAuth()`, `getAuthBrowserClient()`, and `signInWithOAuth()` inside `try/catch`, clearing the `sessionStorage` marker on any failure.
  - `pageshow` (`event.persisted`) resets `redirecting` to `idle` and clears `benchify_auth_started` without re-deriving a stale URL `errorCode`.
  - URL `?error=` parameters map strictly through bounded error codes (`access_denied`, `exchange_failed`, `oauth_failed`) rather than reflecting arbitrary query strings.

### 2.14 `/autoresearch` Live Actual Returns (`ActualsState`)

- **Source Files**: [`apps/web/src/features/autoresearch/components/daily-score/useActualReturns.ts`](file:///home/cv/Documents/Code/llm-market-bench/apps/web/src/features/autoresearch/components/daily-score/useActualReturns.ts), [`apps/web/src/features/autoresearch/components/DailyScoreDisplay.tsx`](file:///home/cv/Documents/Code/llm-market-bench/apps/web/src/features/autoresearch/components/DailyScoreDisplay.tsx), [`apps/web/src/features/autoresearch/components/daily-score/DailyAuditLedger.tsx`](file:///home/cv/Documents/Code/llm-market-bench/apps/web/src/features/autoresearch/components/daily-score/DailyAuditLedger.tsx)
- **Entity Page**: [[entities/autoresearch-arena]]
- **States**:
  - `ActualsState = { status: 'idle' } | { status: 'loading' } | { status: 'ready'; actualReturns: ActualReturns | null; actualSpyReturn: number | null } | { status: 'error'; error: string }`.
- **Invariants**:
  - Every week/experiment change or retry immediately resets `ActualsState` to `{ status: 'loading' }` (clearing any prior experiment's `actualReturns` and `actualSpyReturn`), and a missing week range resets to `{ status: 'idle' }`.
  - `data` and `error` cannot coexist; stale cross-experiment telemetry cannot leak onto an errored or pending experiment.
  - Monotonic `requestSeqRef` + `isMountedRef` ensures superseded responses never overwrite a newer selection.

### 2.15 Coding Agent Turn Finish Gate (`TurnState`)

- **Source Files**: `apps/engine/agent_finish_status.py`, `.pi/extensions/finish-gate.ts`
- **Concept Page**: `[[concepts/agentic-worktree-spine]]`
- **States**: `ALIGNING` | `PLAN_READY` | `CODING` | `VERIFYING` | `BLOCKED` | `READY_TO_SHIP` | `SHIPPED`
- **Invariants**:
  - Every planning, coding, review, or deploy reply ends with `State: <TurnState>` and a concrete `Next:` action; pure Q&A turns without edits may omit the footer.
  - `READY_TO_SHIP` (or `Ready to /ship: YES`) is vetoed whenever `git status --porcelain` is dirty, when operating directly on `main`/`master` inside a worktree-enforced repository, or in Pi when files were edited after the last passing `verify.sh` run.
  - Continuation nudges are capped at one per user turn (`attempt >= 1` in Hermes `hooks.pre_verify`, `nudgesThisTurn >= 1` in Pi `agent_before_settle`) and fail open outside git repositories so turn completion can never wedge.

---

## 3. Implicit State Debt & Refactoring Backlog

Audited via `apps/engine/state_audit.py` and `.agents/skills/state-audit/SKILL.md` (last sweep: `2026-12-10`). Every row below has a verified reachable illegal state or stuck transition. Collapse one item per worktree via `/implement` and promote completed machines into §2.

| Priority | Surface | Current Implicit Mechanism | Concrete Illegal State / Stuck Transition | Target Refactored State |
| :--- | :--- | :--- | :--- | :--- |
| **P0** | **Venue Order Attestations** | `order_attestations.status` (`db/migrations/20261202100000_order_attestations.sql`) has no `CHECK`/trigger and mixes venue outcomes with local states (`PENDING_OPEN`, `SUPERSEDED`, `ABANDONED`) across `apps/engine/execution/attestation.py` and `apps/engine/audit/attestation_reconciler.py`. | Reconciler `upsert_rows` overwrites `SUPERSEDED`/`ABANDONED` back to `EXPIRED`/`CANCELED`, re-triggering duplicate venue retries; `stamp_trades` omits `duplicate_of`, and `_suffix_attempts(base)` loops on already-stripped `trade_id IS NULL` recipe receipts. | Split immutable `venue_status` (`CHECK` enum) from local `disposition` (`active`, `superseded`, `abandoned`, `duplicate`) with a `BEFORE UPDATE` trigger blocking retired-row overwrites. |
| **P0** | **Daily Session Leg Lifecycle** | Leg phase reconstructed from `portfolio_positions`, `trades.realized_pnl IS NULL`, and cash markers in `trades.reasoning` across `apps/engine/execution/daily_session_orders.py`, `apps/engine/execution/daily_session_reads.py`, and `apps/engine/execution/daily_session_reconcile.py`. | Any `>$0.01` cash drift strands a leg in `"unknown"` blocking all entries/exits; `_complete_entry` can double-debit cash without CAS; `open_daily_session_leg` silently overwrites an open position via `ON CONFLICT DO UPDATE`. | Explicit `leg_status` (`OPEN` \| `CLOSED`) + `closed_by_trade_id` FK with partial unique index (`WHERE leg_status = 'OPEN'`) updated solely inside atomic open/close RPCs. |
| **P0** | **Future Forces Liquidation** | `future_forces.status` (`db/migrations/20260925100000_create_future_forces.sql`) has no `CHECK`/trigger; `apps/engine/execution/future_forces.py` and `apps/engine/tasks/future_forces_task.py` collapse invalidation and realization into `pending_liquidation`. | Next-open replay defaults `is_realized=False`, corrupting realized wins into `invalidated`; `execute_force_invalidation` submits live `SELL`s without checking current `status` and logs DB update failures at `DEBUG`, leaving forces `active` for rebalance re-buys. | `CHECK (status IN ('active','pending_invalidation','pending_realization','invalidated','realized'))` + `BEFORE UPDATE` terminal-state lock + fail-loud CAS update. |
| **P0** | **Decision Attribution & Execution** | `decisions.status` (`db/migrations/20260119000001_add_status_to_decisions.sql`) is unconstrained `TEXT` with 12+ string literals in `apps/engine/pipeline/decision_processor.py` and `apps/engine/attribution/service.py`. | Retried rejection `save_decision()` upserts can clobber an `EXECUTED` row back to `REJECTED_*` (`trade_id = NULL`), and `VALIDATED` is overloaded for terminal `HOLD` and transient pre-execution locks. | `DecisionStatus(StrEnum)` splitting `PENDING_EXECUTION` from `HOLD_VALIDATED`/`EXECUTED`/`REJECTED_*`, with DB `CHECK` (`EXECUTED => trade_id IS NOT NULL`) and terminal-lock trigger. |
| **P0** | **Recipe Execution Queue Failures** | `_record_job_failure()` in `apps/engine/recipes/worker.py` updates `recipe_execution_queue` (`db/migrations/20261112103000_create_recipe_studio_v2.sql`) by `id` only, with no `.eq("status", "processing")` CAS or DB transition trigger. | Slow/crashed worker can resurrect a `cancelled` archived bot `live_turn` back to `pending` (with stale `cancelled_at`) or overwrite a lease-reclaimed `completed` backtest to `failed` and refund its token. | Gate failure/retry writes with `.eq("status", "processing")` CAS (skip `settle_token` on 0-row updates), cross-column timestamp `CHECK`, and terminal `BEFORE UPDATE` trigger. |
| **P1** | **Trade Broadcast Outbox** | `trade_broadcasts.status = 'sending'` (`db/migrations/20261205120000_create_trade_broadcast_outbox.sql`, `db/migrations/20261205140000_trade_broadcast_send_intent.sql`) implicitly splits reclaimable vs in-flight via `send_started_at IS NULL`. | `mark_trade_broadcast_attempt` filters only `status NOT IN ('sent','canceled')`, letting a late 429/5xx resurrect a lease-expired `failed` (`delivery unknown`) row back to `pending` for duplicate delivery. | 6-state `CHECK (status IN ('pending','claimed','in_flight','sent','failed','canceled'))` + cross-column timestamp `CHECK` + `BEFORE UPDATE` terminal lock. |
| **P1** | **Monid Fetch Ledger & Lane Control** | `mark()` in `apps/engine/ingest/monid_news.py` updates `monid_fetch_ledger.state` (`db/migrations/20261207235716_create_monid_ingest_tables.sql`) without CAS; `monid_lane_state` splits active/paused/halted across `halted_at`, `paused_until`, `pause_streak`. | Slow worker past the 15m lease overwrites a concurrent `spent` row to `failed` (re-enabling paid re-fetches); `ingest_monid_news` checks `halted_at` only on `lane='news'`, ignoring halts on `reddit`/`papers`. | CAS `WHERE state = 'reserved'` + `BEFORE UPDATE` trigger on `monid_fetch_ledger`, and per-lane `lane_status CHECK IN ('active','paused','halted')` checked on every lane. |
| **P1** | **Research Ingest Run Receipts** | `research_runs.status` (`db/migrations/20261130200000_research_ingest.sql`) has no `CHECK`; `apps/engine/analysis/research_ingest.py` pre-inserts `status='ok'` with `finished_at` before writing rows. | Crashed ingest strands a `status='ok'` row with zero counts; `persist_raw_articles` partial upsert violates `NOT NULL` columns during `ON CONFLICT DO UPDATE`, leaving `raw_count = 0`. | `CHECK (status IN ('running','ok','partial','empty','failed'))` + cross-column `finished_at` `CHECK`; insert `running` first and finalize via `UPDATE`. |
| **P1** | **LLM Proxy Circuit Breaker** | `CircuitBreaker` (`apps/free_llm_proxy/circuit_breaker.py`) tracks `_cooldowns` and `_failures` in parallel dicts with no `HALF_OPEN` state. | On cooldown expiry, `is_healthy()` deletes `_cooldowns[provider]` without resetting `_failures`, admitting a thundering herd that immediately re-trips on the first 5xx. | Per-provider `ProviderCircuit` tagged union: `CLOSED(failures)` \| `OPEN(until)` \| `HALF_OPEN(probe_in_flight)` with single-canary probe gating. |
| **P1** | **Autoresearch Active Variant Exclusivity** | `prompt_experiments` (`db/migrations/20260510000000_create_prompt_experiments.sql`) lacks a partial unique index for `status='active'`; `apps/engine/autoresearch/prompt_store.py` runs 2–3 non-transactional writes during promote/revert. | Mid-sequence failure or overlap leaves 2 `active` rows (breaking `.maybe_single()` with `PGRST116` so `get_active_prompt()` returns `None`) or 0 `active` rows. | Partial unique index `WHERE status = 'active'` per `(prompt_name, track_id, is_backtest)` + single transactional RPC `activate_prompt_variant`. |
| **P1** | **Systematic Sector Horizons** | `apps/engine/execution/sector_horizon_trading.py` infers 30d/90d horizon state from `portfolio_positions` + `trades WHERE realized_pnl IS NULL` without filtering `signal IN ('BUY','SHORT')`. | A stale `portfolio_positions` row with no unstamped trades permanently wedges the portfolio (entries skip on active positions; exits skip on no open trades), and `sector_settlement.py` covers weekly owners only. | Explicit `PositionHorizonState = 'OPEN' \| 'MATURED_HOLD' \| 'EXIT_QUEUED' \| 'CLOSED'` persisted per horizon leg and reconciled uniformly across 7d/30d/90d. |
| **P1** | **Bot Header Action Lifecycle** | `apps/web/src/features/recipes/utils/use-bot-header-actions.ts` tracks 4 independent booleans and 4 error slots; `apps/web/src/features/recipes/components/BotStageHeader.tsx` omits `disabled={isBusy}` on `TurboButton`. | Clicking Turbo during a live pause or backtest spends the 1/day Turbo quota on a bot simultaneously being paused/navigated away from; missing ref latches allow same-tick double-enqueue/fork. | Single ref-latched `HeaderActionState` discriminated union wired to every header button and error banner. |
| **P1** | **Memory Promotion Modal** | `apps/web/src/features/chat/PromoteMemoryModal.tsx` uses 3 independent states (`isSaving`, `isRedistilling`, `error` — 8 representable vs 4 valid). | Save and Re-distill do not exclude each other (`{ isSaving: true, isRedistilling: true }`), persisting stale pre-distilled text and closing while distillation is still in flight. | Ref-latched `ModalPhase = 'idle' \| 'redistilling' \| 'saving' \| 'error'` locking all mutating controls while in flight. |
| **P2** | **Compiled Bot Backtest & Preview** | `apps/web/src/features/recipes/builder/CompiledBotWorkspace.tsx` lacks a ref latch and retry error reset on `handleBacktest`, and lacks a sequence guard on `handlePreviewLiveData`. | Same-tick double-clicks can enqueue two backtests; retries show stale `backtestError` while hiding `draft.saveError`; slow preview responses overwrite post-edit `template` state. | Shared ref-latched `BacktestExecutionState` union + monotonic `previewSeqRef` invalidated on stage edits. |
| **P2** | **Legacy Studio Page Lock** | Unmounted `apps/web/src/features/recipes/pages/RecipeStudioPage.tsx` and `apps/web/src/features/recipes/components/StudioActionBar.tsx` track separate action booleans that ignore each other and `liveControl.isBusy`. | Concurrent Backtest/Turbo/Live toggles or template resets during active mutations (contradicting the unified `ExecutionState` description in §3.1). | Retire unmounted `RecipeStudioPage` (updating §3.1) or unify actions behind one `ExecutionState` union + page-wide `isBusy` lock. |

*(Pruned resolved/obsolete rows on 2026-12-10: **Alpaca Trades Status** trigger landed in `db/migrations/20261126140000_enforce_alpaca_state_machine_and_no_mirror.sql`; **Live Trader WebSocket Session** obsolete — `apps/engine/trading/runner.py` polls REST and `apps/engine/trading/tape_stream.py` is stateless SSE; **Daily Predictions** `entry_trade_id`/`exit_trade_id` columns do not exist — trading leg debt is tracked under **Daily Session Leg Lifecycle** above.)*

### 3.1 Strategy Builder Studio, Incremental Backtest & Preview (`ExecutionState`, `RecipeJobStatus`, `PreviewState`, `RecipeSaveState`)

- **Source Files**:
  - [`apps/web/src/features/recipes/types.ts`](file:///home/cv/Documents/Code/llm-market-bench/apps/web/src/features/recipes/types.ts) ([`RecipeStudioPage.tsx`](file:///home/cv/Documents/Code/llm-market-bench/apps/web/src/features/recipes/pages/RecipeStudioPage.tsx), [`RecipeBacktestPage.tsx`](file:///home/cv/Documents/Code/llm-market-bench/apps/web/src/features/recipes/pages/RecipeBacktestPage.tsx))
  - [`apps/web/src/features/recipes/utils/use-recipe-draft.ts`](file:///home/cv/Documents/Code/llm-market-bench/apps/web/src/features/recipes/utils/use-recipe-draft.ts) (`RecipeSaveState`, `RecipeSaveError`)
  - [`apps/engine/recipes/worker.py`](file:///home/cv/Documents/Code/llm-market-bench/apps/engine/recipes/worker.py) ([`push_runner.py`](file:///home/cv/Documents/Code/llm-market-bench/apps/engine/recipes/push_runner.py))
- **States**:
  - `ExecutionState` (inline in Studio): `idle` $\to$ `running` (`live_turn` | `backtest`) $\to$ `live_done` | `error` (`kind: 'navigation'` requiring `backtestJobId`, `kind: 'quota'` optionally preserving `backtestJobId`, or `kind: 'execution'` with no `backtestJobId`). Enforces a mutual-exclusion `isBusy` lock across execution, live-schedule toggles, draft saves, and template switches; when `mode === 'backtest'`, enqueueing navigates to `/recipes/backtest/$jobId` (falling back to the top alert link if navigation rejects).
  - `RecipeSaveState` (`useRecipeDraft`): `idle` $\to$ `saving` $\to$ `saved` | `error`, with any edit returning it to `idle`. Guarded by two monotonic counters: `draftRev` (a response landing against a newer revision adopts the saved row `id` but never overwrites the local draft, and settles to `idle` rather than `saved`) and `generation` (a response from a draft that was replaced by a template is ignored entirely, so it cannot stamp the old row id onto a fresh template). `isSaving` is cleared only when the request settles — never by an edit — so `isBusy` stays true for the whole flight. A save requested at an advanced revision chains a second persist after the in-flight one, so a queued run always enqueues the edited graph. Explicit `Save Recipe` failures render inline in `RecipeNameField`, whereas save failures triggered by `Backtest` or `Enable Live` surface in `StudioAlertSlot` (with the duplicate inline `RecipeNameField` alert suppressed).
  - `RecipeJobStatus` (`recipe_execution_queue`): `pending` $\to$ `processing` (dual-lane dequeue via `pop_next_recipe_job(target_mode)`, streaming per-slot `progress_pct`, `heartbeat_at`, and `result_json.day_steps` from `BacktestAccumulator`) $\to$ `completed` | `failed` | `cancelled`. Two transitions enter `failed` without ever reaching `processing`: the server-side stale sweep (`fail_stale_compile_jobs`, `mode='compile'` rows whose `created_at` is older than `STALE_COMPILE_SECONDS`) and the client give-up path (`QUEUE_ABANDON_MS`). The sweep cannot see `heartbeat_at`/`started_at`, so a compile requeued by the pop RPC after a crash is stamped `The worker never picked this compile up` even though the job was picked up — a known misattribution, not a state invariant violation. See [[concepts/recipe-compile-queue]].
  - `PreviewState`: `template` $\to$ `loading` $\to$ `hydrated` | `error`
- **Cardinality invariant**: `PushStrategy.stages` is the one-element tuple `[StrategyStage]`, so the zero-stage and multi-stage states are unrepresentable in the type. The engine schema (`apps/engine/recipes/push_schema.py`) and the `strategy_recipes_single_stage_check` constraint enforce the same rule at runtime. `StrategyStage` carries only `id`, `blocks`, and `selected_tools` — the obsolete per-stage `title` was removed from the web type, the engine schema, the starter template, and stored `graph_json` (migration `20261116010000_strip_recipe_stage_title.sql`). See [[entities/recipe-studio]].

---

## 4. Verification & Audit Mandate

Whenever modifying any state machine or lifecycle:
1. Verify the change against this registry.
2. Ensure illegal states cannot be created or queried (diff-time cold review checks this via `.pi/agents/reviewer.md`, and `apps/engine/tests/test_migration_grants.py` blocks unconstrained new `*status TEXT` migration columns).
3. Update this page as part of **Tier 8 (Wiki Synchronization)** in [`.agents/skills/verify/SKILL.md`](file:///home/cv/Documents/Code/llm-market-bench/.agents/skills/verify/SKILL.md).
4. Periodically re-discover implicit state debt via `apps/engine/state_audit.py` and `.agents/skills/state-audit/SKILL.md`.
