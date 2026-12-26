# Data-Backed Public Pages

A public page whose numbers come from a SQL read model (a view over the archive DB)
and whose chart is drawn from those rows. Companion to rule 20 and rule 14.

## Ownership split

| Layer | Owns |
|---|---|
| View | window boundary, anchor, ranking, percent arithmetic, budget/median, population filter |
| Loader | three keyed reads, `.error` checks, coercion, `degraded` flags |
| Component | layout, labels, colour, empty/degraded copy |

The test of the split: deleting the component's ability to multiply must not change a
single number on the page. If the loader computes a percentage, the view is incomplete.

## Chart readability: overlay vs small multiples

Overlay charts fail by geometry, not by taste. Measure it before defending one:

- 5–6 series in a 640x190 box leaves ~166px of inner height.
- Real data spanned -7%..+5%, so **one percentage point was ~14px** and five lines
  crossed inside a ~30px band. No colour palette fixes a 2px separation.

Use **one row per series** — small multiples sharing a single y-domain — when:

- series cross each other repeatedly, or
- the reader's question is "which is bigger", not "what shape".

Rules that keep small multiples honest:

- Compute the domain **once** from every series (including the benchmark and the tail
  row) and pass it to each sparkline; a per-row domain makes visual size meaningless.
- Draw a dashed zero line in every row (`strokeDasharray="3 4"`) so above/below is
  visible without reading the number.
- Sparkline at `144x34`, `padding: 4`, `strokeWidth: 2` reads at a glance; `104x30`
  with `strokeWidth 1.75` did not.
- Put identity in **text**, not colour: a rank number and a name per row beats five
  strokes distinguished by hue (WCAG 1.4.1, and it survives colour-blindness and
  printing). If a legend is unavoidable, number it and number the line ends.
- Give the benchmark its own row with `stroke-muted` (or dashed `#1E1B2E` on editorial overlay charts), and show its return in the
  same column as everyone else's — a `—` in the number column looks like missing data.
- Annotate the caption with the shared-scale fact: "30 days from each portfolio's
  window open · one shared scale · the dashed line is zero".

## Population: a board must not rank what the product retired

Retirement is usually declared in app config, not in the schema
(`packages/config/models.json` `ARCHIVED_PORTFOLIO_OWNER_IDS`), so a new view over base
tables silently resurrects everything the engine already stopped touching. Encode the
exclusion **inside the view, before `RANK()`**:

```sql
WITH excluded(owner_id) AS (VALUES ('<id>'), ...),
ranked AS ( ... WHERE p.owner_id NOT IN (SELECT owner_id FROM excluded) )
```

Why before the rank and not in the loader: one population then feeds the rank column,
the `PERCENTILE_CONT` median, the "lowest of N" row and the header count. Filtering in
the page renumbers nothing and makes the count disagree with the ranks.

Two categories of row deserve exclusion, and they are not the same thing:

- **declared archived** — config says retired; the engine already stopped marking them.
- **superseded** — the model/strategy was replaced in the roster and has not traded
  since. Not declared anywhere, still marked to market, still carrying a rank.

Excluding a row from ranking is a *display* decision; do not also add it to the config
list (which freezes its mark-to-market and moves it to the retired index) unless the
user asked for that. Scope the change to the read model.

## Counts and derived columns follow the view

The header count is `select('col', { count: 'exact', head: true })` against the same
view — so it means "rows being ranked", not "rows that exist", and it needs no code
change when the population filter changes. Any aggregate computed inside the view
(median, budget) recomputes over the filtered set for the same reason. Never fall back
to `rows.length` after a `.limit()`: that reports a page size as a fact.

## Fold budget

Measure, do not estimate: `getBoundingClientRect().top` per CTA against the viewport
height, then report the numbers. A useful shape is hero -> one merged evidence block ->
desk; the board and the chart belong in **one** block, not two, because two modules
showing the same five rows spend a block (and the 3-block cap) twice.

A per-row card that spends ~220px on four numbers is a page-height bug. Collapse it to a
single line (`name · prompt · return vs benchmark · N open · model · Fork`) and move the
stat troughs and the last-action paragraph to the detail page. Six bots then cost ~250px
instead of ~1300px, and the per-row action moves above the fold.

## Loader contract

- `degraded: true` when a read fails or the payload is absent — never "nothing here yet".
- Coerce every field that crosses the boundary, nested arrays included:
  `rows.map(r => ({ ...r, series: Array.isArray(r.series) ? r.series : [] }))`.
- One optional read (a prompt excerpt) must fail soft: losing it costs the excerpt, not
  the rows.
- A stub/mock DB that throws on any table outside the expected set is the regression test
  for "the request path never computes": update the allowlist when a read is added
  legitimately, and read the failure as "new table", not "broken test".

## A ranked list with a comparison chart

The list and the chart are two ranks over one population, and they diverge the moment the
reader sorts. Keep them apart explicitly:

- **The chart's opening set is its own read.** "Open with the top 3 by return" is not
  `rows.slice(0, 3)`: `rows` follow the active sort, so sorting by win rate would silently
  re-rank the chart. Ask the server for a second read with a fixed sort (return desc) keyed
  on window+category only. The sort appears in neither that query key nor the selection key.
- **Ask for a full page, not N rows, when a client filter will drop some.** A read of
  `pageSize: 3` followed by `filter(r => r.portfolio_id)` yields two curves whenever a
  non-plottable row (a bot with no book) sits in the top three. Fetch a page and let the
  picker cut to N.
- **Cache the derived set per window.** Without it every window switch renders a
  benchmark-only chart while the second read is in flight, and the legend's empty state
  ("nothing plotted, tap Plot") invites a click that then suppresses the auto set. Keep
  `key -> ids` in a ref, read it at render, let the query fill it.
- **A keyed override masks state, it does not reset it.** `{key, ids}` hides a manual
  selection when the window changes, but returning to that window resurrects it — a
  cleared 30D chart comes back empty after a round trip through 7D. Clear the override in
  the handlers for the axis that owns it (window, category) and keep the key as a guard.
- **Rank ordering is not curve ordering.** Curve slices sort by each series' own
  normalized end; the server ranks by the stored return. They disagree for any book that
  started mid-window, so never derive a chip's number from its curve, and never assume the
  first selected id is the leader. Say the normalization rule in one line under the chart.
- Colour is positional in the chart's own order: export the colour map as a pure helper
  (`assignPortfolioColors(ids)`) and let the legend call it, rather than re-deriving hue
  from the order the reader clicked.
- Fold the legend **into** the chart card through an optional slot prop instead of adding
  a strip beside it: a free-standing trough is a fourth page block against the 3-block cap.

## Verification

1. Hash-match the served chunk against a local build (rule 14).
2. Then assert the DOM output, not the build: row count, the labels, the absence of the
   degraded string, and the number in the caption.
3. A view-only change needs **no** web deploy: replacing an existing view's body keeps its
   column set, so the API's cached *shape* is unchanged and the live page reflects the new
   rows immediately. Say so instead of implying a push shipped it.
4. A `useQuery` mock that returns `options.initialData` never runs `queryFn`, so the server
   fn it wraps is dead code in the suite: a wrong sort field, a wrong page size or a wrong
   window all stay green, and a window switch passes because the mock synthesises the new
   data instead of the cache miss. Mock the data module and invoke the captured `queryFn`
   once (asserting the params it sends), or assert the captured query keys and the payload
   shape; without one of those the page's contract is untested.
