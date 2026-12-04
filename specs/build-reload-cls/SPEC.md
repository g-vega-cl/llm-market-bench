# SPEC — `/build` reload stability: no saved idea, a fixed input box, and a queued compile that survives a reload

## Problem

When a visitor returned to `/build` with a saved idea, the page painted one layout and then
changed shape after hydration:

- Measured on production (`www.benchify.dev`, Chromium 158, 4× CPU throttle), 360×640, a
  622-character parked idea: the `<textarea>` painted at its 3-row height (59 px) and the
  mount-time autosize effect set it to the 240 px cap, pushing the counter row, starter chips,
  the data-coverage note, the inline links and the stepper **181 px** down the page.
  **CLS 0.1507** (390×844: 0.1427; 768×1024: 0.0225; 1440×900: 0.0081). A guest with the same
  cookie measured 0.0002 only because `clearPendingIdea()` deleted the parked idea on every load.
- The `Clear` button was mounted conditionally on `draft.length > 0`, i.e. it appeared on the
  first keystroke. At 360 wide that grew the caption group 16 → 36 px, wrapped the row to 92 px
  and moved the CTA **329 → 349 (+20 px)**; at 1440 the row held three heights (caption 16,
  Clear 36, CTA 40).
- The saved idea could no longer be *created*: `savePendingIdea` had zero callers once the
  sign-in gate was removed in `bd998d4f`. The restore only fired for ideas parked before that
  deploy.

Both defects are the same class: a page that paints one state and changes it after hydration, and
a control that materialises inside a live row.

## Design summary

1. **No saved idea.** The builder conversation is not persisted at all. Deleted: the chunked
   `bfy_builder_idea` cookie writer/reader, `readPendingIdeaFn`, the loader read in
   `apps/web/src/routes/build.tsx`, `initialPendingIdea`, `restoredFromBrowser`, the restore
   layout effect, the guest wipe, `PendingIdeaCard`, and the unreachable `signed-out` phase.
   `apps/web/src/features/recipes/utils/local-draft.ts` keeps only the studio draft
   (`recipe_draft:v1`).
2. **One exception: a compile that is already queued.** `queued-compile.ts` writes
   `{ jobId, idea, enqueuedAt }` to `sessionStorage` after `enqueueCompileFn` returns — three
   primitives, because adoption only ever needs the job, the sentence and the clock — and
   `useBuilderChat` adopts it on mount. Adoption restores the **sentence, not the conversation**:
   the idea goes back into the fixed-height box, `messages` stays empty, `isRestoring` is true and
   `isCompiling` stays false, so the describe step keeps the exact shape the SSR frame painted. The
   CTA, `Ctrl/Cmd+Enter` and the starter chips refuse to enqueue while `isRestoring`, because the
   token is already spent. The strip reports the real phase from the poll and counts from
   `enqueuedAt`. At settle the sentence moves out of the box and into the transcript (so an enabled
   CTA can never re-spend a compile on the idea that just landed) and `Try again` re-sends what is
   in the conversation, or the box when the row vanished before a reply existed. `readCompileJob`
   answering `null` is a settle (`no longer available`), not a pending job. Abandonment is
   measured from mount, never from `enqueuedAt`, and never cancels a row the worker is already
   `processing`. A record older than ten minutes is rejected, and one dated more than five seconds
   in the future is rejected rather than trusted. `sessionStorage`, not `localStorage`: it belongs
   to the tab and dies with it.
3. **Fixed-height input.** The textarea is `h-24` + `overflow-y-auto` with no `rows` attribute and
   no autosize effect; `MAX_TEXTAREA_HEIGHT_PX` is gone. Content scrolls inside the box, so nothing
   below it can move — not on mount, not on paste, not while typing 600 characters.
4. **No `Clear` control.** Select-all and delete is the affordance. The row keeps the 16 px
   character counter on the left and the 40 px CTA on the right, and nothing can appear on it.
5. **Rules encoded** in `.agents/rules/design-spec.md` §7: controls never materialise, one height
   tier per action group (a fixed-height caption may share the action row), fixed-height inputs that
   scroll.

## Measurements (built app, 360×640, 4× CPU throttle, legacy cookie + localStorage present)

| State | Textarea | CTA top | CLS |
| :--- | :--- | :--- | :--- |
| Before, parked idea restored | 59 → 240 px | +181 px | 0.1507 |
| Before, first keystroke (Clear appears) | row 16 → 36 px, grows to 92 px | 329 → 349 | n/a (input) |
| After, reload with legacy state | 96 px, draft empty | 366 (constant) | **0.0000**, zero entries |
| After, typing 600 characters | 96 px (`scrollHeight` 293) | 366 (unchanged) | **0.0000** |

The one constant cost of the change is the taller box at rest: the CTA sits at 366 instead of 329.

**Known residue, measured but not a full CLS trace:** adopting a queued record changes the strip's
copy when the first poll lands (`STEP 1 · NOW` → `QUEUED` / `COMPILING`). At 360 the strip measures
82 px with the idle copy and 66 px with the compiling copy (46 px for both at 1440), so the residue
is ≤16 px on a phone and zero on desktop. The slow-queue hint that can replace that copy after 60 s
is deliberately one clause long so it does not wrap past the same band. A browser layout-shift trace
of the queued-record reload was not captured: the worktree has no Supabase environment, so the poll
cannot answer. The legacy-state numbers above are measured traces; this one is a rect measurement
and is labelled as such.

## Acceptance criteria

- A page load with a legacy `bfy_builder_idea` cookie and `recipe_builder_pending:v1` renders an
  empty 96 px box, no `Clear` control, and records **no layout-shift entries**.
- Typing past five lines leaves the textarea height and every sibling rect unchanged.
- A reload while a compile is queued reattaches to the same job **without changing the page
  shape**: the describe step still renders (box, chips, coverage note), the sentence is back in
  the box, the CTA and chips are disabled, and the strip shows `QUEUED` / `COMPILING` counting
  from the original enqueue. No `enqueueCompileFn` call is made until the job settles.
- The conversation is seeded in order (adopted user turn, then the reply) only when the job lands,
  so a question or alignment reply arrives as a normal transition rather than a second compile.
- A job that finished while the tab was closed is kept: a six-minute-old record settles into its
  result instead of being cancelled, and a row that no longer exists fails retryably
  (`no longer available`) rather than spinning; a `processing` row is never cancelled by the
  client.
- When the reply lands the sentence moves out of the box into the transcript, so the freshly
  enabled CTA cannot re-spend a compile on the idea that just produced the answer. `Try again`
  after a vanished row re-sends the sentence from the box.
- A `?idea=` deep link owns the page: it is never replaced by a restored record after
  hydration (that swap would shift the card), and the record is left in place for a later visit —
  where the single-flight guard answers `You already have a compile in flight` if the visitor
  submits before the paid job settles. A record whose sentence is blank never loads at all — an
  empty box behind a locked CTA is a trap, not a restore.
- A transport failure is not a settle: a rejected poll keeps the record so the next load can
  reattach to a charged row.
- Admission is one transaction. `enqueue_builder_compile` (migration
  `20261203180000_atomic_builder_enqueue.sql`) takes the single-flight check, the burst window, the
  guest meter and the queue insert together, so a refused submit spends nothing and a submit that
  loses the single-flight race has its guest charge rolled back with the failed insert. Proven on
  Postgres 15: two overlapping submits for one guest end with one row and `compiles = 1`; twelve
  concurrent meter spends against a ceiling of ten end at exactly ten.
- Failure copy never claims a charged job was not queued: the no-reply message and the strip's
  default error line both describe the outcome, not the absence of a queue.
- Once the job settles — completed, failed, abandoned — or on `reset()`, `sessionStorage` holds no
  `builder_queued_compile:v1`; a record older than ten minutes, or dated more than five seconds
  ahead, never loads.
- `queued-compile.test.ts` covers the record guard matrix, the age window, the skew tolerance and
  `openingIdea`; `use-builder-chat-reload.test.tsx` covers adoption, the elapsed clock, the kept
  result, the draft leaving the box at settle, the vanished row and its retry, the failed and
  abandoned clears, the transport failure that keeps the record but ends the adoption, the
  `?idea=` precedence, the second-compile refusal, the claimed-row exemption and `reset()`;
  `use-builder-chat.test.tsx` covers the ordinary compile lifecycle;
  `BuilderChatPanel.test.tsx` covers the unchanged reload render and the absent `Clear`;
  `local-draft.test.ts` covers the studio draft only.
- `scripts/test_builder_enqueue.sh` runs `supabase/tests/003_builder_enqueue_test.sql` against a
  throwaway Postgres 16 (stub schema, then the migration, then the contracts, then a real
  two-session race) and passes: one row and one charge for an overlapping pair, the guest meter
  exact at its ceiling, the day key UTC even in a UTC+14 session, and an unrelated unique
  violation surfacing as itself rather than as single-flight.
- `pnpm biome check`, `tsc --noEmit`, `pnpm run build`, the full web suite and `wiki_lint.py` are
  clean; `state-machines.md` no longer lists `signed-out` and documents the queued-compile rule.

## Non-goals

- No draft persistence of any kind for the builder (no autosave, no Save control, no cookie). A
  future "come back to your idea" feature needs its own user-path decision — the abandoned
  typewriter design is deliberately not implemented.
- Legacy `bfy_builder_idea` cookies and `recipe_builder_pending:v1` entries already in browsers are
  left in place, inert, until they expire; the app neither reads nor clears them.
- No change to the compile queue, the token meter or the guest identity.
