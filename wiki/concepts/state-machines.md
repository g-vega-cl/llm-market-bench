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

### 2.1 Trade Validation Pipeline

- **Source Files**: [`apps/engine/execution/validation.py`](file:///home/cv/Documents/Code/llm-market-bench/apps/engine/execution/validation.py), [`apps/engine/pipeline/decision_processor.py`](file:///home/cv/Documents/Code/llm-market-bench/apps/engine/pipeline/decision_processor.py)
- **Type Implementations**:
  - `ValidationStatus(Enum)` in `apps/engine/execution/validation.py`: `PASSED`, `REJECTED_HALLUCINATION`, `REJECTED_LIQUIDITY`, `REJECTED_REDUNDANCY`, `REJECTED_MARKET_CLOSED`, `REJECTED_STALE_QUOTE`, `ERROR_PROVIDER`
  - Downstream pipeline statuses in `apps/engine/pipeline/decision_processor.py`: `REJECTED_MARGIN` (insufficient cash/buying power), `REJECTED_POSITION_CAP`, `REJECTED_OWNERSHIP`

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
        [Semantic Overlap Gate]                      ▼
                 │                            [Order Blocked]
        [Quote Refresh + 2% Drift Guard]
                 │
        [Position Cap 22% + Sizing]
                 │
        [Pipeline Margin Check]
                 │
        ┌────────┴──────────────────────────┐
        ▼                                   ▼
   [Margin OK]                    [REJECTED_MARGIN]
        │                                   │
        ▼                                   ▼
[Order Dispatched to Alpaca]         [Order Blocked]
```

- **Invariants**:
  - A trade can only reach Alpaca order generation if `validation_status == ValidationStatus.PASSED`, the overlap/drift/sizing gates pass, and the JIT margin check succeeds. There is no LLM approval step; see [[concepts/verifier-bypass]] for why the second-step verifier was deleted rather than re-enabled.
  - The position cap (`MAX_POSITION_WEIGHT_PCT`, default 22%) binds every BUY quantity, including one supplied by the quantity tool.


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

### 2.9 Retired Surface State Machines (`QuizSession`, `/build` `BuilderPhase`, `/recipes` `BotCardPendingDestination`)

- **Status**: Retired on `2026-12-10` when the `/personality`, `/build`, and `/recipes` surfaces were removed from the web and engine codebases. Historical design notes remain in `[[entities/personality-quiz]]`, `[[concepts/recipe-builder-compiler]]`, `[[concepts/recipe-compile-queue]]`, and `[[entities/recipe-studio]]`.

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
  - `VERIFYING` is used only while a check is actively running. `READY_TO_SHIP` (or `Ready to /ship: YES`) is allowed when verification passed on a feature worktree even if edits are still uncommitted (no commits without explicit user approval), and is vetoed when edits are unverified or when operating directly on `main`/`master` inside a worktree-enforced repository.
  - Continuation nudges are capped at one per user turn (`attempt >= 1` in Hermes `hooks.pre_verify`, `nudgesThisTurn >= 1` in Pi `agent_before_settle`) and fail open outside git repositories so turn completion can never wedge.

---

## 3. Implicit State Debt & Refactoring Backlog

Audited via `apps/engine/state_audit.py` and `.agents/skills/state-audit/SKILL.md` (last sweep: `2026-12-10`). Every row below has a verified reachable illegal state or stuck transition. Collapse one item per worktree via `/implement` and promote completed machines into §2.

| Priority | Surface | Current Implicit Mechanism | Concrete Illegal State / Stuck Transition | Target Refactored State |
| :--- | :--- | :--- | :--- | :--- |
| **P0** | **Venue Order Attestations** | `order_attestations.status` (`db/migrations/20261202100000_order_attestations.sql`) has no `CHECK`/trigger and mixes venue outcomes with local states (`SUBMITTING`, `PENDING_OPEN`, `SUPERSEDED`, `ABANDONED`) across `apps/engine/execution/attestation.py`, `apps/engine/execution/receipt_book.py` and `apps/engine/audit/attestation_reconciler.py`. | Reconciler `upsert_rows` overwrites `SUPERSEDED`/`ABANDONED` back to `EXPIRED`/`CANCELED`, re-triggering duplicate venue retries; `stamp_trades` omits `duplicate_of`, and `_suffix_attempts(base)` loops on already-stripped `trade_id IS NULL` recipe receipts. | Split immutable `venue_status` (`CHECK` enum) from local `disposition` (`active`, `superseded`, `abandoned`, `duplicate`) with a `BEFORE UPDATE` trigger blocking retired-row overwrites. |
| **P0** | **Daily Session Leg Lifecycle** | Leg phase reconstructed from `portfolio_positions`, `trades.realized_pnl IS NULL`, and cash markers in `trades.reasoning` across `apps/engine/execution/daily_session_orders.py`, `apps/engine/execution/daily_session_reads.py`, and `apps/engine/execution/daily_session_reconcile.py`. | Any `>$0.01` cash drift strands a leg in `"unknown"` blocking all entries/exits; `_complete_entry` can double-debit cash without CAS; `open_daily_session_leg` silently overwrites an open position via `ON CONFLICT DO UPDATE`. | Explicit `leg_status` (`OPEN` \| `CLOSED`) + `closed_by_trade_id` FK with partial unique index (`WHERE leg_status = 'OPEN'`) updated solely inside atomic open/close RPCs. |
| **P0** | **Future Forces Liquidation** | `future_forces.status` (`db/migrations/20260925100000_create_future_forces.sql`) has no `CHECK`/trigger; `apps/engine/execution/future_forces.py` and `apps/engine/tasks/future_forces_task.py` collapse invalidation and realization into `pending_liquidation`. | Next-open replay defaults `is_realized=False`, corrupting realized wins into `invalidated`; `execute_force_invalidation` submits live `SELL`s without checking current `status` and logs DB update failures at `DEBUG`, leaving forces `active` for rebalance re-buys. | `CHECK (status IN ('active','pending_invalidation','pending_realization','invalidated','realized'))` + `BEFORE UPDATE` terminal-state lock + fail-loud CAS update. |
| **P0** | **Decision Attribution & Execution** | `decisions.status` (`db/migrations/20260119000001_add_status_to_decisions.sql`) is unconstrained `TEXT` with 12+ string literals in `apps/engine/pipeline/decision_processor.py` and `apps/engine/attribution/service.py`. | Retried rejection `save_decision()` upserts can clobber an `EXECUTED` row back to `REJECTED_*` (`trade_id = NULL`), and `VALIDATED` is overloaded for terminal `HOLD` and transient pre-execution locks. | `DecisionStatus(StrEnum)` splitting `PENDING_EXECUTION` from `HOLD_VALIDATED`/`EXECUTED`/`REJECTED_*`, with DB `CHECK` (`EXECUTED => trade_id IS NOT NULL`) and terminal-lock trigger. |
| **P1** | **Trade Broadcast Outbox** | `trade_broadcasts.status = 'sending'` (`db/migrations/20261205120000_create_trade_broadcast_outbox.sql`, `db/migrations/20261205140000_trade_broadcast_send_intent.sql`) implicitly splits reclaimable vs in-flight via `send_started_at IS NULL`. | `mark_trade_broadcast_attempt` filters only `status NOT IN ('sent','canceled')`, letting a late 429/5xx resurrect a lease-expired `failed` (`delivery unknown`) row back to `pending` for duplicate delivery. | 6-state `CHECK (status IN ('pending','claimed','in_flight','sent','failed','canceled'))` + cross-column timestamp `CHECK` + `BEFORE UPDATE` terminal lock. |
| **P1** | **Monid Fetch Ledger & Lane Control** | `mark()` in `apps/engine/ingest/monid_news.py` updates `monid_fetch_ledger.state` (`db/migrations/20261207235716_create_monid_ingest_tables.sql`) without CAS; `monid_lane_state` splits active/paused/halted across `halted_at`, `paused_until`, `pause_streak`. | Slow worker past the 15m lease overwrites a concurrent `spent` row to `failed` (re-enabling paid re-fetches); `ingest_monid_news` checks `halted_at` only on `lane='news'`, ignoring halts on `reddit`/`papers`. | CAS `WHERE state = 'reserved'` + `BEFORE UPDATE` trigger on `monid_fetch_ledger`, and per-lane `lane_status CHECK IN ('active','paused','halted')` checked on every lane. |
| **P1** | **Research Ingest Run Receipts** | `research_runs.status` (`db/migrations/20261130200000_research_ingest.sql`) has no `CHECK`; `apps/engine/analysis/research_ingest.py` pre-inserts `status='ok'` with `finished_at` before writing rows. | Crashed ingest strands a `status='ok'` row with zero counts; `persist_raw_articles` partial upsert violates `NOT NULL` columns during `ON CONFLICT DO UPDATE`, leaving `raw_count = 0`. | `CHECK (status IN ('running','ok','partial','empty','failed'))` + cross-column `finished_at` `CHECK`; insert `running` first and finalize via `UPDATE`. |
| **P1** | **Autoresearch Active Variant Exclusivity** | `prompt_experiments` (`db/migrations/20260510000000_create_prompt_experiments.sql`) lacks a partial unique index for `status='active'`; `apps/engine/autoresearch/prompt_store.py` runs 2–3 non-transactional writes during promote/revert. | Mid-sequence failure or overlap leaves 2 `active` rows (breaking `.maybe_single()` with `PGRST116` so `get_active_prompt()` returns `None`) or 0 `active` rows. | Partial unique index `WHERE status = 'active'` per `(prompt_name, track_id, is_backtest)` + single transactional RPC `activate_prompt_variant`. |
| **P1** | **Systematic Sector Horizons** | `apps/engine/execution/sector_horizon_trading.py` infers 30d/90d horizon state from `portfolio_positions` + `trades WHERE realized_pnl IS NULL` without filtering `signal IN ('BUY','SHORT')`. | A stale `portfolio_positions` row with no unstamped trades permanently wedges the portfolio (entries skip on active positions; exits skip on no open trades), and `sector_settlement.py` covers weekly owners only. | Explicit `PositionHorizonState = 'OPEN' \| 'MATURED_HOLD' \| 'EXIT_QUEUED' \| 'CLOSED'` persisted per horizon leg and reconciled uniformly across 7d/30d/90d. |
| **P1** | **Memory Promotion Modal** | `apps/web/src/features/chat/PromoteMemoryModal.tsx` uses 3 independent states (`isSaving`, `isRedistilling`, `error` — 8 representable vs 4 valid). | Save and Re-distill do not exclude each other (`{ isSaving: true, isRedistilling: true }`), persisting stale pre-distilled text and closing while distillation is still in flight. | Ref-latched `ModalPhase = 'idle' \| 'redistilling' \| 'saving' \| 'error'` locking all mutating controls while in flight. |

*(Pruned resolved/retired rows on 2026-12-13: retired Recipe Studio/builder rows removed after `/recipes` and `/build` retirement; **LLM Proxy Circuit Breaker** `_failures` reset on cooldown expiry and monotonic clock landed in `apps/free_llm_proxy/circuit_breaker.py`.)*

---

## 4. Verification & Audit Mandate

Whenever modifying any state machine or lifecycle:
1. Verify the change against this registry.
2. Ensure illegal states cannot be created or queried (diff-time cold review checks this via `.pi/agents/reviewer.md`, and `apps/engine/tests/test_migration_grants.py` blocks unconstrained new `*status TEXT` migration columns).
3. Update this page as part of **Tier 8 (Wiki Synchronization)** in [`.agents/skills/verify/SKILL.md`](file:///home/cv/Documents/Code/llm-market-bench/.agents/skills/verify/SKILL.md).
4. Periodically re-discover implicit state debt via `apps/engine/state_audit.py` and `.agents/skills/state-audit/SKILL.md`.
