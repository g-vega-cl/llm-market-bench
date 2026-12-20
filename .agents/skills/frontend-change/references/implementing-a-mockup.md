# Implementing a Supplied Mockup

A user-supplied HTML mockup (Tailwind CDN, Material palette, its own icon font) is a
composition, not code. The house tokens win on colour and type; the mock wins on
**structure**. Getting the structure wrong is the failure the user notices first,
because it is the thing they were complaining about when they drew it.

## 1. Inventory the blocks, then match their SHAPE

List every block the mock draws, top to bottom, with its height on a phone and on a
desktop. Then for each block say which existing component it replaces and whether the
shape survives the re-skin.

- A mock **header bar** is a bar: title and evidence inline, filters in their own row,
  no description paragraph. Re-skinning the page's existing tall hero panel (title +
  paragraph + evidence block + both filter rows inside one card) implements the colour
  and none of the structure, and the report that follows is literally "I still see the
  old header at the top — not what the design suggested".
- A mock **podium** (three winner cards above the chart) is a reordering as much as a
  component: if the chart stays above the cards, the cards are still below the fold.
- A mock **list that only exists on mobile** is usually an artefact of the mock tool.
  Ask whether the desktop mock dropped it on purpose before building a new read for it.

Price the height you keep before building: measure the current block, subtract the
mock's block, and state the delta. That delta is exactly the distance between the
block the mock put first and the fold.

## 2. Measure the stage by its own hook

`[data-slot="scene-stage"]`, `data-testid`, `aria-label` — select the block that owns
the height. Walking up from a heading (`h1.closest('div.min-h-svh').firstElementChild`)
returns the page wrapper and reads as "the hero owns the whole screen" while the
stage is half that. Cross-check any "full-screen" conclusion against the next block's
`top`: a heading already inside the first viewport disproves it.

Report rects, not adjectives: header top/bottom, each card's top/bottom against
`innerHeight`, `document.documentElement.scrollHeight`, and horizontal overflow.

## 3. The mock's numbers are claims, not data

Read every figure in the mock against the live source at the window it states. A mock
routinely shows a composite that no single query produces (a 28 % winner beside a
real +7 % top), a per-row receipt id that lives per-trade, or a chart whose timeframes
are one series scaled in JavaScript. Build the block from real fields, name the
shrink aloud before implementing ("the cards will read +7.24 %, not +28.4 %"), and
never manufacture the dimension the mock invented.

Probe the figures **before** the interview, not after implementation — a stats-bar
mock invents a query per window. The repo's public leaderboard RPC takes the window
as an argument (`get_leaderboard_page` with `p_time_window_days` 7/30), and its
anon key answers it over PostgREST; benchmark closes live in `price_history` (order
`fetched_at.desc` for the latest rows — an ascending query with a `limit` returns the
oldest). **`p_time_window_days = 1` is not a session 1D:** it anchors at `NOW() − 1 day`
against the rolling snapshot (previous close → now), so it reads ~0.00% for nearly every
book. A mock's `1D` tab means the session's close vs `open_equity` (SPY: `price_history`
open → close); never use the RPC's 1-day column to decide what the tab will show — or to
call the tab uninformative. Probe recipe and its ordering trap: `requirements-grilling` →
`references/probing-a-running-product.md`; the metric definitions live in
`portfolio-mark-to-market`. Real values routinely settle the mock's design questions
before the user answers: absolute returns can be mostly negative, so sign colouring is
the house default rather than the mock's green. Put the measured numbers and their
source on the frontier in the grill.

Measure the mock's own palette before promising to match it: run the WCAG
relative-luminance formula on its muted label against its surface. Mock muted tones
routinely land around 4.3–4.5:1 — legible on a bright monitor, below the repo's
WCAG AAA 7:1 gate (`contrast-audit` checks class pairs, not the hexes a mock hands
you). Quote the measured ratio and recommend the house `text-voxel-muted` on
`bg-voxel-trough` pair (~8:1) instead of quietly re-skinning or silently accepting
the mock's text colour.

## 4. Prove it shipped, including against React's own markup

- SSR HTML puts a **comment node between adjacent text nodes**: the markup is
  `RANK <!-- -->1`, so `grep 'RANK 1'` on the served page returns nothing while the
  block renders correctly. Assert on one word from a single text node (`RANK `) or on
  an attribute the block owns (`data-testid`, `aria-label`).
- Verify the deploy by commit stamp **and** by the feature's own output; a matching
  chunk hash proves the code shipped, not that the block rendered.

## 5. Client-side filters on a ranked read

When the new block filters rows in the browser (`total_trades > 0`, a non-null id),
ask the read for the API's own row clamp, never a convenient slice. Filter-after-limit
converts truncation into "this cohort has fewer than three eligible rows" and renders
an empty block while eligible rows sit below the cut — invisible to a test whose
fixture seeds the top of the slice.

## 6. Placement is part of the structure, and the identity block is questioned first

- A mock's header bar does not have to stay at the top of the real page. Once the
  ranking is the point, the block that names the page and recites the counts reads
  better as a closing band: `SceneStage variant="footer"` (renders a `<footer>`,
  `border-t-2`, `min-h-44`) directly above `SiteFooter`, with the scene HUD travelling
  with its scene instead of floating over a backdrop that is now only page-deep.
  Moving it is two edits — the block and the `<PageLayout>` that follows — and the trio
  gains the whole header's height.
- Split identity from evidence before deciding to keep a block. The counts
  (`N audited`, `N fills · venue N%`, as-of date) are usually unique to the page and
  are the claim backing the ranking; the title and the one-sentence description are
  usually already carried by the site footer's own copy and its links. Recommend
  keeping the counts, dropping the prose.
- The title is not free to delete: browse surfaces must keep one visible `h1`
  (`page-surface-conventions`). Moving it below the content passes that test but
  changes reading order — the section `h2`s then precede the page's `h1` — so state the
  cost and offer the alternative (an `sr-only` `h1` at the top, visible title in the
  band) rather than silently shipping either.
- **If the block does move to a band, ship the `sr-only` `h1` at the top and make the
  band title an `h2` inside a named `section`.** Three separate traps, all silent in a
  green suite: (a) an `h1` after the content inverts the outline and the skip-link
  target lands on a filter row with no heading in reach; (b) `SceneStage` renders
  `<footer>` for `variant="footer"`, and a `<footer>` inside `<main>` is a generic
  role, so an `aria-label` on the stage is discarded — wrap the band contents in
  `<section aria-labelledby="…">` and point it at the visible title; (c) the visible
  `h2` repeats the `sr-only` `h1`'s words, which is expected — the `h1` carries the
  document outline, the `h2` labels the region.
- **Leaving the scrim card costs contrast protection — re-measure before believing the
  band.** The old bar was a `Card` with `scene-scrim` (rgba(20,28,24,0.88)); the footer
  variant supplies padding and a border only, so the muted text sits on the fixed
  page-mode backdrop. Measured on the built page at 1440×1600 that is **3.49:1** — a
  WCAG failure that no test in the repo covers (`contrast-audit` checks class pairs, not
  text over a painted backdrop). Put `scene-scrim` on the band's own section and verify
  `getComputedStyle(band).backgroundColor` rather than assuming the stage protects the
  text.
- Filters are not identity. When the identity block moves, the cohort/window controls
  stay above everything they key — the trio, the chart, the table. Pushing them down to
  the table leaves a block higher on the page changing under a control the reader cannot
  see, and the trio's own window label exists only in its error state.
