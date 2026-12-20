# Page-surface conventions: titles and vertical rhythm

Two rules in `.agents/rules/design-spec.md` decide how a page opens, and both are
enforced by `apps/web/src/test/page-surface-conventions.test.tsx`. They exist
because each was violated silently: a title block nobody needed, and a padding
class that never won.

## 1. Titles: action surfaces are headerless, browse surfaces are titled

- **Action surfaces** — pages whose point is the first control (`/personality`,
  `/build` in both states, `/chat`) — carry no eyebrow, no title, no description
  above that control. They keep the page name in exactly one `sr-only` `<h1>` per
  render branch, and that text must match the route `<title>`.
- **Browse surfaces** keep a visible title (`h1` or `SectionHeading`) and at most
  one description line.

Mechanics that bite:

- One `h1` **per branch**, put in the component that branch renders
  (`BuilderChatPanel` for the chat, `CompiledBotWorkspace` for a compiled bot a
  `?recipeId=` deep link mounts straight from loader data). A file-level check
  cannot see a new early-return that omits it, so assert per branch.
- An `sr-only` h1 is only honest if the route has a `head()`. `/chat` had none,
  so its document title was the root default and the heading matched nothing;
  adding `head: () => ({ meta: [...seo({ title, description })] })` is part of the
  same change, not a follow-up.
- A heading derived from a route prop goes stale when the page can change its own
  subject. On `/personality/t/<CODE>` a retake keeps the URL, so derive from the
  live result when one exists and fall back to the prop:
  `session.phase === 'result' && session.mode === 'quiz_match' ? liveResult.id : initialArchetype`.
- Deleting the block usually deletes a wrapper too: `/chat`'s `HeroBackground`
  existed only to hold the title copy, and an empty gradient band is worse than
  no band. Remove the wrapper and say so in the report.

## 2. Vertical rhythm: opt out, never override

`PageLayout` emits `px-6 md:px-12 py-8 md:py-12` when `withPadding` is true.
There is no `paddingY` prop. A page with its own rhythm passes
`withPadding={false}` and writes its complete padding itself.

Why an override loses: `cn()` is bare clsx (no tailwind-merge), so
`className="py-6"` keeps both `py-6` and `py-8 md:py-12`, and equal-specificity
declarations resolve by stylesheet order. Measured in the built CSS
(`apps/web/dist/client/assets/*.css`):

```
.py-3 (70476) < .py-6 (70566) < .py-8 (70611) < .py-12 (70703) < .pb-24 (71842)
md:py-12 sits later still, inside the @media (min-width: 48rem) block
```

So a `py-6` page renders 32 px on mobile and 48 px at md — the authored value
never applies at desktop — while `py-12` and `pb-24` win only because they happen
to be emitted later. Read the offsets out of the compiled CSS instead of
reasoning about class-attribute order:

```python
import re
css = open('apps/web/dist/client/assets/app-<hash>.css').read()
for cls in ['.py-3', '.py-6', '.py-8', '.py-12', '.pb-24']:
    print(cls, [m.start() for m in re.finditer(re.escape(cls) + r'\s*\{', css)][:3])
```

Conversion procedure:

1. List every call site: `grep -rn '<PageLayout' apps/web/src --include=*.tsx` and
   keep the tags whose `className` contains a `p*` token.
2. Pages that want a non-default rhythm → `<PageLayout withPadding={false}
   className="px-6 md:px-12 py-6 …">` (re-declare the horizontal padding; opting
   out removes `px-6 md:px-12` too).
3. Call sites whose `py-8` only restated the default → drop the class, keep
   `withPadding`.
4. Header-band usages (a `PageLayout` inside a bordered strip, e.g. the memories
   header) convert the same way — those bands are where an override hurt most,
   because `md:py-12` made a 24 px band 48 px tall at desktop.

Market Overview is the one conversion that is not pixel-identical: `pb-24` used
to lose the top to `md:py-12` (48/48 px at md); the authored 32/96 px now
applies. Say that in the report instead of calling the sweep a no-op.

## 3. Writing the guard test

Shape: walk `apps/web/src`, regex the opening tags, assert on the source text.
The file must be `.tsx` if it renders anything (see traps). Pieces worth copying:

```ts
const SKIP_DIRS = new Set(['node_modules', 'dist', 'coverage', 'build', '.scratch', '.git', '.netlify']);
const PADDING_TOKEN = /^(p|px|py|pt|pr|pb|pl)-[\w.[\]/-]+$/;
const VARIANT_PREFIX = /^(?:[a-z0-9-]+:)+/;

function pageLayoutTags(source: string): string[] {
    return source.match(/<PageLayout\b[^>]*>/g) ?? [];   // [^>] spans newlines: multi-line JSX is matched
}

function classValuesOf(tag: string): string[] {
    const attribute = tag.match(/className=\{[\s\S]*?\}|className="[^']*"/);
    if (!attribute) return [];
    return [...attribute[0].matchAll(/["'`]([^"'`]*)["'`]/g)].map((m) => m[1]);
}

function classTokensOf(tag: string): string[] {
    const match = tag.match(/className="([^"]*)"/);
    return match ? match[1].split(/\s+/).filter(Boolean) : [];
}
```

Traps, each of which produced a silent pass or a lint failure:

- **`toContain('sr-only')` is a substring test** — `<h1 className="not-sr-only">`
  passes. Split the class attribute into tokens and assert
  `toContain('sr-only')` on the array, not the string.
- **Variant prefixes hide the exact collision the rule documents** — `md:py-6`
  matches no `^py-` anchor. Strip `(?:[a-z0-9-]+:)+` before testing.
- **`className={cn('py-6')}` yields an empty value** if you only read a quoted
  attribute. Pull every quoted string out of the braces.
- **Opt-out needs a second assertion**: `withPadding={false}` with
  `className="py-6"` loses all horizontal padding. Require a `px-` token (or `p-0`)
  on every opted-out tag.
- **The audit can never be a `.ts` file that renders.** biome's
  `lint/correctness/noChildrenProp` rejects `createElement(C, { children })`, and
  the 3rd-argument form fails `tsc` because the props type requires `children`.
  Write `.test.tsx` and use JSX.
- **Prove the guard has teeth** before trusting it: replay the regexes over the
  pre-change version (`git show HEAD:<file>`) or a synthetic tag and confirm it
  reports a violation for `className="md:py-6"`, `cn('py-6')`, and
  `withPadding={false}` without `px`.

## 4. Editing `.agents/rules/design-spec.md`

- **Never insert a `###` heading between table rows.** Adding §4a directly after
  the Tier 1 row terminated the typography table, so Tier 2 and Tier 3 rendered
  as literal pipe paragraphs. Put new subsections after the font-weight list that
  closes the section.
- **The file has a 20 000-byte budget** (`wiki_lint.py`, `agent-rules-budget`).
  Check `wc -c` before and after; when you blow it, tighten the prose you just
  wrote rather than deleting an existing rule.
- Renaming a test file breaks every reference: `wiki_lint` reports
  `[broken-code-ref]` for the wiki page, and the spec's own prose cites the path
  too — update `.agents/rules/*.md` in the same edit.

## 5. Reporting

Give measured numbers, not adjectives: which pages changed padding, by how many
pixels, at which breakpoint, and which conversions were pixel-identical. Note the
one page where a previously-losing declaration now applies (see Market Overview).

## 6. Variation selectors: paginate, never a wrapped pill strip

When a surface lets the viewer switch between N persisted items (past live turns,
previous runs, saved versions), the house pattern is **one item per page with a
pager**, not a strip of N buttons.

Why the strip fails, measured rather than argued: a `flex flex-wrap` row holding a
`Recent Live Turns:` label plus 10 `Button size="sm"` pills labelled
`Nov 24 • 4:00 PM ET` (~161 px each) wrapped into **two button rows** inside a
1132 px container, and the label — vertically centred on the *row it starts in* —
sat beside row 1 with the ragged second row beginning underneath it. That is the
"looks skewed" reading, and this user calls it an anti-pattern outright: **never put
a row label inline beside a variable-length control list.**

Shape that replaces it:

- The label is dropped or given its own line above the controls — it cannot share a
  flex row with the controls it labels.
- One item per page, with a pager built from DS `Button size="sm" variant="outline"`
  (variants are only `solid | outline`, sizes only `sm | md`) flanking one
  `text-xs font-normal` counter, ends disabled rather than hidden so the row does not
  reflow as you page.
- **Label the directions by time, not by page index, when the list is
  reverse-chronological**: `← Older` / `3 of 10` / `Newer →`. `Next →` pointing
  backwards in time is the ambiguity that generates the next bug report. (The
  `← Prev` / `Page X of Y` / `Next →` block in
  the former AgentInsights component is the closest
  precedent, but that file is legacy — it carries `sm:` breakpoints and a decorative
  emoji. Copy the shape, never the classes.)
- Selection stays in local component state seeded from the loader's first row; the
  loader already ships the whole window in one read, so a URL parameter buys nothing
  and the page is not a share target per item.
- Pagination includes failed and pending rows: a `pending` job with no `result_json`
  is a valid page whose body is the existing "no trace output yet (status: …)" trough,
  not a row silently skipped from the count.
- **The counter is the only polite live region, and it holds no clock.** Wrap it alone
  in `role="status" aria-live="polite"` so page changes are announced once; anything
  that re-renders on a timer (an elapsed counter, a countdown) belongs outside it or it
  announces per tick. The component returns `null` for a single item — a pager over one
  row is chrome that implies missing pages.
- **Clamp the page index against the list length on every render**
  (`total > 0 ? Math.min(page, total - 1) : 0`). The list is loader-fixed today, but an
  unclamped index renders `undefined` the first time a refetch or a shorter payload
  arrives, and an `activeJob?.status ?? 'pending'` fallback then hides the crash as a
  plausible "pending" row.
- **Give the fetched row its own name in the header.** With the pill strip gone, the
  page must still say *which* item it is showing: format the record's own timestamp
  (`formatEasternDateTime(result.as_of_utc)`, falling back to the job's `created_at`)
  and never print the producer's raw label (`2026-11-24 16:00 ET`) — one timestamp
  format per surface.
- **Encode "the raw source field never reaches the DOM" with a sentinel fixture, not a
  realistic value.** A negative assertion like `queryByText(/2026-04-06T09:30/)` fails on
  an unrelated cell: the position row's `entry_time` was the same ISO string, so the test
  reported a leak that did not exist. Put `slot_label: 'SLOT-LABEL-RAW'` in the fixture and
  assert that string is absent — the sentinel cannot collide — while a positive assertion
  on the formatted stamp (`getByText('Apr 6 • 5:30 AM ET')`) proves the formatter is the
  source.

Before choosing the pagination **unit**, prove which thing is actually stacking:
count the repeated blocks mounted (`llmCalls`, `card.children.length`, distinct `top`
values) and read `document.documentElement.scrollHeight`. One item's own contents
routinely dwarf the item list — a trace page measured 22 270 px tall for a single run
because the hydrated prompt printed in full — and paginating the list does nothing for
that. Name the second axis as a separate decision instead of folding it in.

## 7. Header stat bars: bind the metric basis to the numbers, and measure the row budget

- **Never place a relative metric beside the benchmark's absolute return without naming the
  basis on the metric group.** `vs SPY · Best +3.12% · Avg −3.25% · Med −2.08% · SPY: +5.37%`
  reads on one basis: the best book looks 2.25 pts behind SPY instead of 3.12 pts ahead (its
  absolute return would be +8.49%). When the numbers are excess vs SPY, make `excess` the
  subject of the group (`6 books' excess vs SPY: Best …`) so the count cannot read as the
  comparator, and drop the benchmark's own absolute figure — or put it in its own labelled
  segment ahead of the group (`SPY return +5.37%`). Reuse the page's existing vocabulary:
  the audits table header `EXCESS VS SPY`, the chart legend `Active excess d_t = r_p − r_SPY`.
- **Price copy options by measuring the row first.** A `flex-1` header bar fills its row and the trailing link's `ml-auto` absorbs any slack, so `bar.right − lastChild.right` is just the bar's right padding (measured: 14 px at 1280) — not spare room. Compute slack as the bar's inner width minus the sum of the children's widths and the flex gaps (before the excess-label change: children 654 px + 7 gaps 112 px = 766 px inside a 919 px bar → ~129 px slack, so the added label still fit on one row). Re-measure after the copy change rather than predicting: the bar stayed one row at 1280 (932×56 px), wrapped to 3 rows at 390 px and 4 at 340 px. State which option fits and which pays for the words by dropping another segment (`SPY: +5.37%` was ~95 px including its gap). At the narrow width, read the distinct per-child `top` values to report actual wrapped rows instead of inferring the stack from classes.
- **For a comprehension complaint about copy, compute both readings from live numbers before
  offering options.** "Read as absolute, +3.12% beside SPY +5.37% looks 2.25 behind; it is 3.12
  ahead (+8.49% absolute)" turns the worry into an arithmetic fact the options follow from.
  Name the file:line that renders the copy and the tests that pin the strings.
