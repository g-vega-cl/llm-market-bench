# Removing or rewording user-facing copy

Scope: a request to delete a string ("remove all mentions of X"), rename a status line, drop a conditional message, or add a label/tag inside an existing control in `apps/web`.

## Procedure

1. **Search the literal phrase repo-wide** before deciding what to change — `search_files(pattern="<exact phrase>", path=".")`, falling back to `grep -rni "<exact phrase>" . --exclude-dir=node_modules --exclude-dir=.git -l` when you need ignored/generated paths in the result.
2. **Grep the concept, not only the phrase.** Test names and wiki test inventories describe copy by trait ("slow-provider copy", "failure copy") without quoting it. Search the concept across `apps/web/src` and `wiki/`; missing these leaves a test and a wiki bullet still describing the removed behaviour.
3. **Pick the end state before editing.** If the copy existed only to fill one branch, delete the branch, the threshold constant, and the helper parameter whose only consumer was that branch (tsc will flag the call site). Do not just reword the string — "remove all mentions" retires the concept. Independent feedback such as an elapsed clock can stay.
4. **Change component and test together.** A test asserting the old string must assert the single remaining line, and its `it(...)` name must drop the old concept, or the next concept grep finds it again.
5. **Update docs in the same change:** the wiki's test-inventory bullet and any prose quoting the copy. Then `qmd update && qmd embed` (Node 24, `TERM=xterm`), `cd apps/engine && ./.venv/bin/python3 wiki_lint.py`.
6. **Generated artifacts are never hand-edited.** `apps/web/dist/`, coverage output, and scratch bundles still contain the string until the next build — say so in the report and rebuild only if asked.

## Verify

From `apps/web`:
```sh
NODE_OPTIONS="--no-warnings --no-deprecation" npx vitest run <path>/<file>.test.tsx
npx tsc --noEmit
```
From the repo root:
```sh
npx biome check <touched .ts/.tsx files>
```

## Adding a visible label inside an existing control

Same class of change in the opposite direction: a tag, badge or hint added as a child of a `Button`.

1. **Take the value from the model, not the component.** A per-item flag (a 1-based `recommended` index) belongs in the reply's parser, which rebuilds each item and drops unknown fields; a default set in the view is invisible to every other surface that renders the same payload.
2. **Inherit the control's colour and weight** — `text-xs uppercase tracking-wide` with no `font-bold`, plus a comment saying why. The tag then clears contrast on both the outline and the solid-selected fill, and a class string carrying only a `text-*` adds no size/weight combo, so a file that already spells `sm/bold` + `xs/normal` stays inside the two-combo budget instead of failing `design-variant-budget.test.tsx`.
3. **Expect every exact-name query on that control to break.** A child text node joins the accessible name (`"RSI < 65"` becomes `"RSI < 65Recommended"`), so existing `getByRole('button', { name: 'X' })` calls fail; switch those selectors to a regex matching the label's prefix.
4. **Run the whole file, then read only the first failure.** Sibling tests that name elements the change never touched are cascades from that first failure — fixing it clears them.

## When the entitlement model changed and the copy did not

A quota, plan, or model-identifier change leaves the old promise on every surface that
advertised it, and nobody re-reads those surfaces. The user finds it on a screen you were
not editing, phrased as a question ("does this text align with our new format?") — so sweep
before answering, and answer with what the code enforces today, not with a reworded memory
of the old sentence.

1. **Grep the retired numbers, not the new ones.** Search the literal old claims
   (`backtests/day`, `2 free`, `three live`, `per day`) across `apps/web/src`, then again
   including `*.test.tsx`. Grepping for the new value only finds what someone already
   fixed.
2. **Enumerate the surfaces that carry the promise, not just the page in front of you.**
   Sign-in gates, builder prompts, describe steps, gallery/dashboard footers, and pricing
   or FAQ prose each restate the entitlement independently. One callout helper can hold a
   different body per return path (`resolveGateCallout`-style), so a single component
   carries the claim three times.
3. **Re-grep the file after the first patch.** A file that repeats the promise per branch
   still matches after one replacement; the second sweep is what closes it.
4. **Derive the new sentence from the enforcement.** Read the RPC or limit that actually
   binds now (grant size, refill cadence, what one unit buys) and write the copy from that.
   Paraphrasing the old line re-introduces the shape of the retired promise — "N free per
   day" becomes "N free per week" while the code has no per-day cap at all.
5. **A model or vendor name in copy is a claim the user cannot act on.** Drop it from
   headings, badges, and explainers ("How 2-week backtests work", the model row's
   fallback); keep the *behaviour* the sentence was carrying ("one at a time"). The name
   stays wherever it is data — a stored run's `model` field is historical truth and the
   page is right to render it.
6. **A badge that states a balance is data, not copy.** If the panel spells the number as a
   literal (`5 FREE TOKENS`), the entitlement change silently makes it a lie even when the
   ledger is correct; grep those literals alongside the prose and read the value from the
   same source the spend path uses.

## When the refusal vocabulary changed and the classifier did not

Code that buckets an error by matching its message is copy with a control-flow job: a
predicate like `/limit reached|queue is currently full/` decides whether a failure surfaces
as a quota wall (capacity CTA, warn log, calm alert) or as an execution error. When the
entitlement model changes *what* refuses a request, the new refusal matches nothing and falls
into the generic branch — red alert, `console.error`, no CTA — so a deliberate refusal is
reported as a crash. Sweep the classifiers in the same pass as the prose.

1. **Grep the predicates, not just the strings:** `is[A-Z]\w*Message`, `/reached/`, `/full/`,
   `test(message)`, `message.includes(`.
2. **Add the new refusal to the alternation and keep the retired one.** Queued jobs, cached
   bundles and older clients still emit the old text; removing it turns their refusal into a
   generic error.
3. **Assert the bucket, not the sentence.** `it.each` over each refusal phrase asserting the
   classification, plus one proving an unrelated failure (`Could not reserve a token: …`)
   still lands in the execution bucket.
4. **A branch behind a newer one is dead, not harmless.** Once a token balance is checked
   before the daily counter, the daily-limit branch can no longer run — but it still prints
   the retired promise the day the newer read returns null. Delete the branch rather than
   keeping it as a fallback.
5. **One refusal code can need two voices — derive the audience, never thread a parameter.**
   `no_tokens` told a signed-in user to "sign up for 15 every week": a dead end for someone
   who already has an account and only needs the refill time. The audience is already in the
   ledger key the spend runs against (`user:` vs `guest:`), so pick the copy from that prefix
   inside the function that already has it (`tokenMessage(code, ownerKey)`), and give the
   error class an optional message override instead of a new required argument the whole
   call graph has to carry. The same code that arrives as a string (`TOKEN:<code>` from an
   RPC) needs the owner key too — a mapper with a fixed message defaults to the account
   voice and silently speaks it to guests.
6. **Pin both audiences in tests, not just the happy one.** One case per branch (`user:` →
   refill copy, `guest:` → sign-up copy) plus a passthrough case for an unknown code, or the
   shared default is the only thing anyone ever verified.

## Pitfalls

- **One file can carry the same stale claim several times.** Patch the first hit, then
  re-grep the file for the concept before moving on — per-branch callouts repeat it.
- **Fixing the string is not fixing the promise.** A reworded sentence whose numbers do not
  match the RPC is still false, and now harder to spot because it reads as new.
- **Historical rows keep the retired name on purpose.** A grep of the *live page* can still
  hit the old identifier because a stored record used it; say that plainly instead of
  "removing" data to make the grep clean.

- **A `{/* … */}` comment is a JSX child, so it cannot sit inside a ternary branch beside the element.** `? ( {/* why */} <span>…</span> )` fails with `JSX expressions must have one parent element` plus a burst of bogus `')' expected` / `Cannot find name 'span'` errors; put `//` lines before the element instead.
- **Do not nest a soft `Badge` inside a solid button to make an inline tag.** Badge colours are computed against the page surface, not the button's accent fill, so the contrast guarantee only holds when the tag inherits the button's own text colour.
- **Run `biome check` on touched files, not just vitest + tsc, after collapsing a multiline ternary or JSX expression.** The edit leaves the old wrap (`text:\n    detail ?? '...'`) and Biome reports a formatter-only diff while types and tests pass. Collapse to one line and re-check before reporting done.
- **A clean grep for the literal proves only the literal is gone.** Readers find the behaviour by its concept name, so scrub test titles and wiki prose too.
- **Do not commit.** The user verifies first and asks for a commit explicitly; leave the change staged in the worktree and report verification output.
