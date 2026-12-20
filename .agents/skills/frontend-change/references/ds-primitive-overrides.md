# DS primitive overrides: why `className` cannot win

Depth for rule 21. Applies to every primitive in `packages/ui-design-system/src/primitives/`
that bakes a color or weight into its base class string, and to every caller that tries to
recolor or reweight it from `className`.

## The mechanism in one paragraph

`cn()` (`packages/ui-design-system/src/lib/cn.ts`) is plain `clsx`. It concatenates; it does not
resolve conflicts the way `tailwind-merge` would. So a caller passing `text-success` to a cell whose
base string already carries `text-voxel-ink` produces an element with **both** classes, and CSS
declaration order inside the emitted stylesheet decides which one paints. Tailwind emits utilities of
the same property in its own sorted order, not in argument order, so the base class regularly wins —
even though it appears first in the string.

## Proven ordering (Tailwind v4 build of `apps/web`)

Byte offsets into the single compiled `apps/web/dist/client/assets/app-*.css`:

| class | offset | note |
| --- | --- | --- |
| `.font-bold` | 74145 | |
| `.font-normal` | 74233 | emitted **after** bold → base weight wins |
| `.text-danger` | 75647 | |
| `.text-success` | 77798 | emitted **after** danger |
| `.text-voxel-ink` | 77990 | emitted after both → base color wins |
| `.text-voxel-muted` | 78020 | |

Consequence: on `TableCell` (`text-xs font-normal text-voxel-ink`), `className="font-bold text-success"`
renders cream `#f2ead3` at normal weight. The same call pattern on `TableHead` (`text-voxel-muted`)
and any other primitive with a hardcoded color is affected identically.

Order is a build artifact — never assume it carries over after a Tailwind upgrade or when a token is
renamed. Measure it again.

## Measurement recipe

Do not reason about which class wins; read the offsets out of the shipped CSS. From the repo root:

```sh
CSS=$(ls apps/web/dist/client/assets/app-*.css | head -1)
grep -bo '\.text-success\|\.text-danger\|\.text-voxel-ink\|\.text-voxel-muted\|\.font-bold\|\.font-normal' "$CSS"
```

Larger offset = later rule = the declaration that wins. If `apps/web/dist` is stale, rebuild first
(`cd apps/web && pnpm run build`).

Before calling the finding a deploy problem, match the hash: `curl -s https://www.benchify.dev/ | grep -o
'/assets/[A-Za-z0-9_.-]*\.css'` — the same filename as the local build proves production is running
this exact stylesheet, so the ordering is live, not just local (rule 14).

## Fix shape: capability props, base class conditional

```tsx
const TABLE_CELL_TONES = ['positive', 'negative', 'muted'] as const;
type TableCellTone = (typeof TABLE_CELL_TONES)[number];

const TONE_CLASSES: Record<TableCellTone, string> = {
    positive: 'text-success',
    negative: 'text-danger',
    muted: 'text-voxel-muted',
};

export interface TableCellProps extends React.TdHTMLAttributes<HTMLTableCellElement> {
    align?: 'left' | 'center' | 'right';
    numeric?: boolean;
    tone?: TableCellTone;
}

className={cn(
    'px-4 py-3 text-xs transition-colors',
    !tone && 'text-voxel-ink',   // base color only when the caller expressed none
    'font-normal',               // weight is Tier 3 and never conditional
    tone && TONE_CLASSES[tone],
    ...
)}
```

Weight is **not** a variant. Every `font-bold` written on a cell was inert, so reviving it as an
`emphasis` prop is tempting and wrong: it turns ~40 cells bold at once, creates a fourth typography
combination the design spec does not have, and this user rejects anything outside the approved style
set. If a bold cell is genuinely wanted, propose it and let them decide. Colour only.

Three tones, not four: the tuple is the budget, holding exactly the semantics the repo renders today
(gain, loss, unavailable). Export it from the primitive and re-export it from
`packages/ui-design-system/src/index.ts` so a test can pin it (biome sorts `TABLE_CELL_TONES` before
`Table` in the export block — let `pnpm biome check --write` order it). A tone nothing calls is the
budget drifting; this user rejects that even when the extra key looks useful.

Callers then read as intent, matching `Badge colorScheme` / `Button variant`:

```tsx
<TableCell align="right" tone={pnl >= 0 ? 'positive' : 'negative'}>
```

Why a prop and not one of the cheaper-looking alternatives:

- **Not `tailwind-merge`** — a new dependency, which GEMINI.md §16 forbids without approval.
- **Not dropping the base class outright** — technically a one-line fix (cells then inherit from the
  row/body, which is `--color-voxel-ink` anyway), but it changes inheritance for every table in the
  app at once and silently re-enables dozens of inert `font-bold`/`text-*` metadata cells as a visual
  change nobody reviewed. Correct as a deliberate repo-wide sweep, wrong as a side effect.
- **Not a `text-success` string sniffed out of `className`** — brittle, and it hides the design
  decision instead of naming it.
- **Inline `style={{ color }}`** — banned by the design spec.

## Test shape that actually catches it

A class assertion on the semantic class passes even when the bug is live. Assert the **absence** of
the base class, in `apps/web/src/test/` (the DS package has no test runner of its own — primitives
are covered through vitest in `apps/web`, e.g. `design-standardization.test.tsx`):

```tsx
const cell = render(<TableCell tone="positive">$1</TableCell>);
expect(cell.className).toContain('text-success');
expect(cell.className).not.toContain('text-voxel-ink');
expect(cell.className).toContain('font-normal');
expect(cell.className).not.toContain('font-bold');
```

Plus a default-cell case (`text-voxel-ink` + `font-normal` present, no tone class) so the backwards
compatible path is locked. jsdom does not apply the stylesheet, so no computed-style assertion can
substitute for this — the class set *is* the contract.

Two more cases close the loop, both in `apps/web/src/test/table-cell-tone.test.tsx`:

```tsx
expect([...TABLE_CELL_TONES].sort()).toEqual(['muted', 'negative', 'positive']);

const offenders = [...walk(UIDS), ...walk(WEB)]
    .filter((f) => !f.includes('.test.'))
    .filter((f) => /<TableCell[^>]*className=["'][^"']*text-(success|danger)\b/.test(readFileSync(f, 'utf8')));
expect(offenders).toEqual([]);
```

The scan is what makes the decision durable: without it the next caller writes
`className="text-success"` again, the cell paints cream, and every other assertion still passes.
Encode the *rules*, not the handful of classes that happened to be in the tree the day you wrote it:
parse each `<TableCell …>` opening tag with a brace- and quote-aware scanner, and fail on any
primitive-owned class — every semantic colour token and legacy palette colour, `text-xs|sm|base|lg`,
every `font-*` weight, `text-left|center|right`, `italic`/`underline`, **any `p-*`** (the shorthand is
emitted before `px-*`/`py-*`, so it is dead at every size), `px-N` with `N ≤ 4`, `py-N` with `N ≤ 3`,
arbitrary escapes (`max-w-[…]`), and viewport prefixes (`sm:`/`md:`/`lg:`). Also fail on a dynamic
`className` and on a resurrected `emphasis` attribute, so a removed variant cannot creep back.

## Sweeping the call sites (the part that actually takes the time)

1. **Inventory per class, with a verdict — never delete on the assumption "it looked inert".** Two
   different histories live in the same className strings:

   | class on a `TableCell` | verdict |
   | --- | --- |
   | `text-voxel-ink`, `text-xs`, `font-normal`, `px-4`, `py-3` | duplicate of the base — delete |
   | `font-bold`, `text-sm`, `py-2.5`, `p-4`, `p-6`, `px-3`, every `p-*` | inert — delete |
   | `text-zinc-300/400`, `text-slate-400`, `text-success`, `text-danger`, `text-info` | inherit the same order as the base colour: the legacy greys compile **after** `.text-voxel-ink` and were therefore **live**, the semantic tokens compile before and were dead |

   The greys are the trap: deleting them looks like palette cleanup and actually flattens real
   primary/secondary hierarchy in the earnings and leaderboard tables. Migrate a live dimmed cell to
   `tone="muted"`; delete only what never painted.
2. **Convert intent, not only redundancy.** `text-right`/`text-center` → `align="right"|"center"`;
   `text-voxel-muted` → `tone="muted"`; a colour computed from a sign → `tone={signTone(value)}`.
   Where the same sign→tone mapping repeats across files, put one `signTone` / `signToneOrMuted` helper
   in `apps/web/src/lib/` and route every caller through it — three local copies of "null means muted"
   is how the next divergence starts.
3. **A tone is a financial signal, not a quality scale.** `positive`/`negative` mean up/down. Do not
   paint "low correlation", "high conviction" or any other good-to-have metric green: the same green
   then means "gain" in one column and "nice" in the next, and a −0.29 correlation reads as a winner.
   Non-financial magnitude stays ink, or muted for the out-of-band rows.
4. **Sweep with a script, but only over tags it can actually parse.** Scope the regex to brace-free
   tags (`<TableCell\b([^<>{}]*)>`): a greedy `<TableCell[^>]*>` swallows the `>` inside
   `${score > 0 ? …}` and mangles the file. Run it with a dry-run flag that prints a unified diff,
   read the diff, then write. Hand-edit the tags that carry `{...}` — a dynamic `className` needs a
   real decision (usually the same tone mapping), not a substitution.
5. **Prove each scripted replacement landed.** `str.replace` returns success whether or not it
   matched, and a `biome check --write` between your read and your edit silently moves the anchor —
   prefer `assert s.count(old) == 1`, and grep for the new marker after the script. A no-op sweep
   passes every test because the bug it was meant to fix is still there.
6. **Guard, then re-verify.** The guard test is the deliverable that keeps the sweep from eroding;
   run the full web suite plus the verify runner after it, and read the coverage row to confirm the
   gate fired (see `references/verification-sequence.md`).

## The same trap one layer down: a plain-CSS class in `app.css`

`.voxel-card` (`apps/web/src/styles/app.css`) sets `background-color` itself, and a utility
of equal specificity layered beside it loses — the hand-written class is emitted after
`@layer utilities`. So
`className={`voxel-card bg-voxel-surface … ${isOn ? 'bg-voxel-elevated' : ''}`}` never shows
the highlight: the class list reads correct, the card never changes colour, and nothing
catches it unless a test asserts the conditional class is *absent*. Make the two
backgrounds exclusive in the ternary, then assert both halves:

```tsx
className={`voxel-card rounded-none p-3 … ${isOn ? 'bg-voxel-elevated' : 'bg-voxel-surface'}`}
// expect(card.className).toContain('bg-voxel-elevated')
// expect(card.className).not.toContain('bg-voxel-surface')
```

The general test before trusting any conditional styling on a hand-written class: grep
`app.css` for the class's own selector and for every property you are trying to override.

## Values that must not be coerced

`Number(null)` and `Number(undefined)` are `0`, which reads as "flat" and, in a `pnl >= 0` branch,
paints an unknown P&L green. Resolve to `null` first and leave the tone undefined:

```tsx
const pnl = pos.unrealized_pnl_usd == null ? null : Number(pos.unrealized_pnl_usd);
```

Same rule for a missing percentage. Unknown is not a gain. Render `—` for the unknown case rather
than a formatted `$0.00`: an em dash reads as missing data, a zero reads as a flat position.

## Surface map (what is affected)

- `primitives/Table.tsx` — `TableCell` bakes color + weight; `TableHead` bakes `text-voxel-muted` and
  is why per-column header tints do not take either.
- `primitives/Button.tsx`, `primitives/Badge.tsx` — already the reason `contrast-audit.test.tsx`
  rule 4 exists: overrides in `className` instead of `variant`/`colorScheme` fail that audit.
- Financial surfaces with signed values are the usual victims: `PositionsTable` P&L columns,
  leaderboard return cells, comparison selectors.
- Not every signed cell is broken — check where the value sits before "fixing" it. `TradesTable`'s
  realized P&L already painted green/red because the number lives in a `<span>` inside the cell and
  the span carries no competing color class; only a class on the `td` itself loses to the base.
- Grep for the shape before touching anything:
  `grep -rn '<TableCell[^>]*className="[^"]*\(text-success\|text-danger\|font-bold\)' apps/web/src --include=*.tsx | grep -v '\.test\.'`
