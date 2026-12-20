# Uniform card sets: option and preference grids

A "make all the cards the same" ask means **identical width and height on every row**,
not "equal within a row". Three mechanisms carry it, in this order.

## 1. One grid template for the whole surface

```
grid grid-cols-2 sm:grid-cols-4 gap-2 items-stretch   +   h-14 on every card
```

- `repeat(auto-fit,minmax(...))` and `flex flex-wrap` both derive a row from its own item
  count, so a two-option row comes out twice as wide as a four-option row — the exact
  inconsistency the ask is about.
- `items-stretch` only equalises within one row. A wrapped two-line label still makes that
  row taller than its neighbours, so pin the height (`h-14`) and clamp the label
  (`line-clamp-2`) rather than letting long text spill past the border.
- A short row keeps its empty cells: four tracks with two options leaves two cells blank and
  the cards stay the same size as everywhere else. Stretching them to fill re-introduces the
  inconsistency — if the gap looks wrong, say so and let the user choose, never spread
  silently.

## 2. Prove it with one unique rect

```js
[...root.querySelectorAll('button')].map((b) => {
  const r = b.getBoundingClientRect();
  return Math.round(r.width) + 'x' + Math.round(r.height);
})
```

The result must collapse to a single value across every row, measured at desktop and at
390 CSS px; quote both (e.g. all `164x56` / all `143x56`). A screenshot is not the proof — see
`previewing-a-component.md` for the render, rebuild and measurement loop, and for why a vision
pass over the PNG routinely reports a measured-uniform grid as ragged.

## 3. Two design-system traps, each worth one rebuild

- **`ring-*` and `shadow-*` utilities never paint on a `Button`.** `.voxel-btn` in `app.css`
  sets its own `box-shadow`, which overrides the utility, so an accent "glow" renders nothing
  while `getComputedStyle(el).boxShadow` still reads the bevel `2px 2px 0`. Use `outline-*`
  when a halo is genuinely wanted: structural, unaffected by the button rule, and excluded
  from the border budget.
- **`text-xs` passed to `Button` loses to the primitive.** `sizeMap` applies `text-sm`, and
  equal-specificity utilities resolve by stylesheet order, not class order. Put the smaller
  size on the label `<span>` inside the button. Never write `text-xs font-bold` in one string
  to compensate — that is a third typography combo for `design-variant-budget.test.tsx`.
  A bare `text-*` adds no combo, and `font-bold` is inherited from the button.

# Marking one item in a set without spending layout

When a recommendation badge must mark one card and the word is too wide, the marker and the
accessible name are separate concerns:

- Render a compact glyph or letter badge (`R`) with `aria-hidden`, inline in the card's flex
  row, or absolutely positioned when the label cannot wrap around it.
- Carry the meaning in `aria-label` on the control: ``aria-label={`${option} (recommended)`}``.
- Do **not** pair a visible word with an `sr-only` copy of it: accessible-name computation
  joins the text nodes with no separator (`"CloudRecommended"`), and a leading space inside
  the `sr-only` span is trimmed. Assert with `toHaveAccessibleName(/\(recommended\)$/)`.
- The marked card stays a normal `aria-pressed` card: never pre-selected on mount, and
  selecting it submits its own text like any other option.
- If the marked item must also appear first, reorder it in the parser that rebuilds the
  payload and normalise the index to `1`, so every surface inherits the invariant instead of
  each one sorting its own copy.

## 4. Ordering: DOM order is the mobile order

An auto-fit grid is a *single column* on a phone and a *two-track* grid at tablet widths, so
any order baked into the array is the order a phone user reads top-to-bottom.

- **Never sort for the look.** A `[2, 1, 3]` "podium" array (or a `.reverse()`, or
  `order-first` on one card) puts #2 above #1 on mobile and reads as a broken sort. Emit rank
  order and let the grid place the tracks. Center-is-#1 exists only where three tracks fit;
  treat that as a design decision to raise with the user, never a detail to sneak in.
- **Rank order is also the reading order.** A visual-only shuffle breaks screen-reader and
  tab order even when the wide composition looks intended.
- **Prove it where it renders.** The colocated test asserts the rendered sequence, never a
  class:

  ```tsx
  const places = screen.getAllByText(/^Place #\d$/).map((n) => n.textContent?.trim());
  expect(places).toEqual(['Place #1', 'Place #2', 'Place #3']);
  ```

  The geometry probe confirms the same order in the built app: each card's `top` at 390
  (strictly increasing in rank order) and its `left` at 1280. Recipe: `verification-sequence.md` §5c.
- **A rank-coloured border is not a substitute for order.** The green/teal/amber bevels stay
  as the place cue; they do not make an out-of-order stack legible.
- **Doc sync:** a wiki line describing the arrangement ("athletic 2nd/1st/3rd visual order")
  becomes false with the fix — update it in the same change, because the next reader trusts it.
