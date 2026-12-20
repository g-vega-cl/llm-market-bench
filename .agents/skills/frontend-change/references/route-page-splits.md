# Splitting a page into hub + detail routes

Applies when one route carries a header card plus a long data surface and the
surface gets its own route (hub keeps the card, detail keeps the panels).

## Shape

- **Hub** = shared card + a summary strip of the four numbers the panels read,
  drawn from the same fields (never recomputed) + exactly one link into the
  detail route. No panels below the card.
- **Detail** = a small shell (same backdrop/world, `← <entity>` back link to the
  hub, sub-nav, optional alert slot) then the panels. Panel follows the sub-nav
  with one normal gap — no HUD band between them; a HUD that used to be
  `fixed bottom-right` goes into the header row instead.
- **Leave an editor alone.** Split data dumps, not surfaces whose below-card
  content is the editing form — a split adds a click to every edit.

## Moving action handlers moves their surfaces too

A shared actions hook (`useXHeaderActions`) usually returns handlers **and**
state that only the host renders: a confirmation trough (`{kind:'confirming'}`),
`StudioAlertSlot`-style error slots, a pledge/waitlist modal. Re-mount a panel
that owns the buttons on a new route and the hook still parks in `confirming` —
nothing renders it, `isBusy` stays false, and the button becomes a permanent
no-op while failures only reach `console.error`.

- Give the detail shell an `alerts` slot and pass the same confirmation, alert
  slot and modal the hub card renders.
- Regression-test the *action*, not the render: click the button with a fixture
  that reaches the guarded branch (live-cap quota + one live sibling for the
  confirm path; a rejected `enqueue*Fn` for the error path) and assert the
  prompt/alert text appears.
- **Owner actions may live only in a component's empty state.** If buttons only
  render when there is no chart/curve, the test fixture must clear the data
  (`equity_curve: []`, no runs, no backtests) or `getByRole('button')` fails.

## Alignment: measure, do not eyeball

A scene stage centres `max-w-7xl` **inside** its own `px-6`; a page container
that is `max-w-7xl` **with** `px-6` puts its card 24 px to the right of the
stage's back link. The panel box must be `max-w-[calc(80rem+3rem)]` with `px-6`
to land its card edge on the back link's edge.

- `PageLayout`'s `maxWidth` presets emit their own `max-w-*`; `cn` is plain clsx,
  not tailwind-merge, so a `max-w-[…]` in `className` loses. Write the box out
  as a plain div when the width is computed.
- Verify with numbers: `getBoundingClientRect().left` for back link, sub-nav and
  first card. Screenshot review will report a 24 px misalignment as "aligned"
  or vice versa; use vision for look, rects for geometry.

## Accessibility on the detail route

- Add a `sr-only` `h1` (`<entity> — <section>`); without it the outline starts at
  `h2` and there is no page title (repo convention, asserted by the
  page-surface test for action surfaces).
- A sub-nav chip that styles as active but links to the hub must announce
  `aria-current="true"`, not `"page"` (its href is not this URL) and not
  nothing. Prefer a `currentMode: 'page' | 'item' | 'none'` prop over a
  `markCurrent` boolean so the call site states which is true.
- The back link's visible text is the entity name, which reads as "<name>, link"
  on a page already about that entity — give it
  `aria-label="Back to <name> <section>"` and update tests to query that name.
- Carry identity badges (public/template) and the description into the detail
  shell, or a visitor cannot tell a public bot from a private one there.

## Shared working tree

- Before debugging a red `tsc`/vitest, run `git status` and check whether the
  failing files are ones you touched. A concurrent writer's WIP (new migration,
  new component props) fails typecheck in files you never opened.
- Stage explicit pathspecs, never `git add -A`, and report scope honestly:
  "my files pass their suites; the repo-wide failure is <other feature>."
- If the pre-commit doc hook is blocked by provider billing, do not bypass
  silently — surface the option (`--no-verify`) and let the user decide.
