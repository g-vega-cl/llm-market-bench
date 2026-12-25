# Editorial Design System Overhaul — Research & Blueprint

Grounded in codebase audit (2026-12-24), attached HTML references (Track Duel, Cohort Distribution & Chronicle, NYT Broadsheet Front Page), and QMD wiki prior art (`[[entities/design-system]]`, `[[concepts/design-variant-budget]]`, `[[concepts/living-scene-backdrops]]`, `[[concepts/homepage-live-arena]]`).

## 1. Canonical Editorial Tokens (`apps/web/src/styles/app.css`)

Single-theme light paper (`color-scheme: light`). Zero `dark:` variants, zero `backdrop-blur`, zero drop shadows.

### Color Tokens
| Token | Hex | Role |
|---|---|---|
| `--color-ground` | `#FDFCF9` | Page canvas (warm alabaster newsprint) |
| `--color-parchment` | `#FAF6EE` | Hover wash, secondary strip, table zebra/subhead |
| `--color-stone` | `#F5F2EB` | Recessed slot / inspector panel / segmented control track |
| `--color-surface` | `#FFFFFF` | Primary card and table surface |
| `--color-ink` | `#1E1B2E` | Primary text, primary CTA fill, double masthead rule |
| `--color-on-ink` | `#FDFCF9` | Text/icons on `bg-ink` primary CTAs |
| `--color-muted` | `#5C586E` | Secondary text, metadata, inactive nav links |
| `--color-rule` | `#E5E0D5` | 1px hairline borders and dividers |
| `--color-pine` | `#166534` | Positive return / promoted / buy (semantic alias: `success`) |
| `--color-pine-tint` | `#ECFDF5` | Soft positive badge fill (semantic alias: `success-tint`) |
| `--color-terracotta` | `#B8371F` | Negative return / halted / no-edge / sell (semantic alias: `danger`) |
| `--color-terracotta-tint` | `#FEF2F2` | Soft negative badge fill (semantic alias: `danger-tint`) |
| `--color-amber` | `#92400E` | Threshold warning / caution (semantic alias: `warning`) |
| `--color-amber-tint` | `#FFFBEB` | Soft warning badge fill (semantic alias: `warning-tint`) |
| `--color-accent` | `#1E1B2E` | Primary interactive accent (= `ink`; hover `#3A3552` / `muted`) |
| `--color-info` | `#2B5B84` | Slate print-ink informational accent |
| `--color-info-tint` | `#EFF6FF` | Soft informational tint |

### Editorial Print-Ink Chart Palette
Used on `#FFFFFF` / `#FDFCF9` surfaces with `#E5E0D5` hairlines and zero floating tooltips (in-flow readout only):
- SPY benchmark baseline: `#1E1B2E` (`ink`), dashed (`4 4`)
- Series 1 (Leader): `#166534` (`pine`)
- Series 2: `#2B5B84` (slate blue)
- Series 3: `#9B2C2C` (burgundy)
- Series 4: `#B45309` (ochre)
- Series 5: `#6B3FA0` (plum)
- Negative/retired highlight: `#B8371F` (`terracotta`)
- Muted/background series: `#A39E93` (warm gray)

### 5-Tier Editorial Typography Scale
Loaded via Google Fonts in `apps/web/src/routes/__root.tsx`: `Instrument Serif` (400), `Inter` (400, 500, 600), `JetBrains Mono` (400, 500).

| Tier | Utility / Class | Font | Size / Line-Height / Weight / Tracking | Scope |
|---|---|---|---|---|
| **Display** | `.type-display` | `Instrument Serif` | `clamp(1.875rem, 4vw, 2.75rem)` (30px-44px) / `1.1` / `400` / `-0.02em` | Broadsheet masthead `<h1>` on `/` |
| **Headline** | `.type-headline`, `.type-headline-md` | `Instrument Serif` | `28px/34px` (`lg`) or `22px/28px` (`md`) / `400` / `-0.01em` | `SectionHeading`, card/panel `<h2>`, dossier titles |
| **Title / Label** | `.type-title`, `.type-label` | `Inter` | `16px/22px` `600` (title) · `13px/18px` `500` & `12px/16px` `500` (labels/controls) | Buttons, nav links, `SubHeading`, `Label`, `TableHead`, `Badge`, row names |
| **Body** | `.type-body`, `.type-body-sm` | `Inter` | `15px/24px` `400` (prose) · `13px/20px` `400` (compact data/descriptions) | Prose, explanations, methodology, descriptions |
| **Mono** | `.type-mono-lg`, `.type-mono`, `.type-mono-sm` | `JetBrains Mono` | `18px/24px` `500` · `13px/20px` `400` · `12px/16px` `400` (`tabular-nums`) | Returns, metrics, timestamps, table numeric cells, settlement hashes |

### Geometry & Motion Tokens
- Radii: `rounded-sm` (`4px` segments/inputs), `rounded` (`6px` cards/buttons), `rounded-md` (`8px` large panels), `rounded-full` (exception badges and rank circles only).
- Borders: `1px solid var(--color-rule)` hairlines everywhere; `2px solid var(--color-ink)` reserved for masthead bottom rule and active nav tab underline.
- Motion: `--ease-out: cubic-bezier(0.23, 1, 0.32, 1)`, `--dur-state: 100ms`, `--dur-hover: 150ms`; primary button active press `active:scale-[0.98]` (disabled under `prefers-reduced-motion`). Zero drop shadows, zero bounce.

## 2. `packages/ui-design-system` Changes (Phase 1)

### Retire
- `layouts/SceneStage.tsx`, `layouts/HeroBackground.tsx`, `layouts/GlobalBackground.tsx`, `lib/atmosphere.ts`, `lib/atmosphere.test.ts`
- `apps/web/src/styles/cedar-ridge.css`
- `apps/web/src/features/home/backdrop/*` (`CedarRidgeBackdrop`, `CedarMoon`, `CedarMeadowFauna`, `SceneHudControls`, `useCedarRidgeDrift`, `useDioramaStage`, and their tests)
- `apps/web/src/test/scene-stage.test.tsx`

### Update Existing Primitives & Patterns (keep max-2 variant budget)
- `Button`: `variant: 'solid' | 'outline'`, `size: 'sm' | 'md'`. `accent` solid = `bg-ink text-on-ink hover:bg-muted`, outline = `border border-rule bg-surface text-ink hover:bg-parchment`. Rounded `6px` (`rounded`), `active:scale-[0.98]`, `isLoading` keeps inline pulsing dot + `aria-busy` (no spinner).
- `Badge`: `variant: 'solid' | 'soft'`, `rounded-full` pill for exception/alert states (`pine-tint/pine`, `terracotta-tint/terracotta`, `amber-tint/amber`, `stone/muted`). High-contrast solid fills use `text-on-ink`.
- `Card`: `variant: 'default' | 'outlined'` (`default` = `bg-surface border border-rule rounded`; `outlined` = `bg-stone border border-rule rounded` recessed inspector/trough surface). Zero bevels/shadows.
- `Input` / `Label` / `Select`: `bg-surface border border-rule rounded-sm text-ink placeholder:text-muted focus-within:border-ink`; `Label` uses `type-label` (`13px` `font-medium` `text-ink`).
- `Table` suite: `bg-surface border border-rule rounded overflow-hidden`, header row `bg-stone border-b border-rule`, row dividers `divide-y divide-rule`, `TableCell` keeps `TABLE_CELL_TONES` (`positive` -> `text-pine`, `negative` -> `text-terracotta`, `muted` -> `text-muted`), `isInactive` -> `opacity-65 bg-parchment/60 text-muted`.
- `Skeleton`: `bg-stone border border-rule rounded` with `bg-rule/70 animate-pulse motion-reduce:animate-none` bars (`text | block | card | row`).
- `SectionHeading`, `SubHeading`, `MetricTile`, `ConfidenceBar`, `EmptyState`, `ErrorCard`, `LoadingBoundary`: migrated to `Instrument Serif` (`SectionHeading`) / `Inter` / `JetBrains Mono` and flat paper surfaces.

### New Primitives
- `SegmentedControl`: Apple-style `role="tablist"` pill group inside a `bg-stone border border-rule rounded p-1` track; active item `bg-surface text-ink border border-rule rounded-sm`, inactive `text-muted hover:text-ink`. Keyboard-operable (`button` elements inside DS so apps/web keeps zero raw `<button>`).
- `InteractiveRow`: Full-row clickable/keyboard button surface (`bg-surface hover:bg-parchment`, selected `bg-stone`, trailing `›` chevron, `transition-colors duration-100`) used for clickable audit rows, lead cards, and list items without raw `<button>` in `apps/web`.

## 3. Site-Wide Token Migration Map (~115 `voxel-*` files, ~36 legacy-ramp files)

| Legacy Token / Utility | Editorial Replacement |
|---|---|
| `bg-voxel-canvas`, `bg-void-950` | `bg-ground` |
| `bg-voxel-surface`, `bg-void-900`, `voxel-card` | `bg-surface border border-rule rounded` |
| `bg-voxel-trough`, `voxel-trough` | `bg-stone border border-rule rounded` |
| `bg-voxel-elevated`, `hover:bg-voxel-elevated` | `bg-parchment`, `hover:bg-parchment` |
| `text-voxel-ink`, `text-zinc-100/200` | `text-ink` |
| `text-voxel-muted`, `text-steel-400/500`, `text-zinc-400/500` | `text-muted` |
| `text-voxel-trough`, `text-accent-ink` (on solid CTA) | `text-on-ink` |
| `border-voxel-bevel-hi`, `border-voxel-bevel-lo`, `border-steel-600`, `border-zinc-700/800` | `border-rule` |
| `voxel-btn`, `voxel-badge`, `voxel-dot-matrix` | Removed (handled by `Button`/`Badge` primitives) |
| `text-success` / `bg-success` / `neon-green-*` | `text-pine` / `bg-pine` / `bg-pine-tint` (with `success` alias) |
| `text-danger` / `bg-danger` / `alert-red-*` | `text-terracotta` / `bg-terracotta` / `bg-terracotta-tint` (with `danger` alias) |
| `text-warning` / `cyber-yellow-*` | `text-amber` / `bg-amber` / `bg-amber-tint` (with `warning` alias) |
| `electric-blue-*`, `deep-purple-*` | `ink` / `info` / `stone` depending on semantic role |

## 4. Global Chrome (`apps/web/src/routes/__root.tsx` + nav tests)

- Sticky topbar (`bg-ground border-b border-rule sticky top-0 z-50`):
  - Left: `Benchify` wordmark in `Instrument Serif` linking to `/`
  - Center/Primary nav: plain text links `Portfolios` (`/`), `Chat` (`/chat`), `Lab` (`/lab`), `Methodology` (`/how-it-works`) with active `border-b-2 border-ink text-ink` and inactive `text-muted hover:text-ink`
  - Right (`ml-auto`): `Login` / `Logout` editorial button
- Update `-__root.test.tsx`, `-profile-navigation.test.tsx`, and `-routing-migration.test.tsx` in the same edit.

## 5. Vitest Guard Suite Updates (Phase 1)

- `contrast-audit.test.tsx`: Invert from dark-only to light-paper enforcement. Ban light-on-light unreadable tokens (`text-on-ink` without dark `bg-ink`/`bg-pine`/`bg-terracotta`/`bg-amber`), ban dark-theme backgrounds (`bg-zinc-900/950`, `bg-black`), ban `voxel-*` and legacy ramps (`electric-blue-*`, `neon-green-*`, `alert-red-*`, `cyber-yellow-*`, `deep-purple-*`, `void-*`, `steel-*`, `zinc-*`), keep primitive `Button`/`Badge` className color-override bans.
- `design-variant-budget.test.tsx`: Keep max-2 variants on `Button`/`Badge`/`Card`, zero `dark:`, zero `backdrop-blur`, zero raw `<button>` in `apps/web`, zero decorative emojis, zero marketing buzzwords, zero fake `animate-pulse`/`animate-ping`/`.live-dot`, zero left accent stripes; replace 3-tier font check with the 5-tier editorial scale (allowing `font-medium`/`font-semibold` and editorial `.type-*` tokens while still banning `font-light`/`extrabold`/`black` and arbitrary `text-[9px]`/`text-6xl`+).
- `design-standardization.test.tsx`: Replace `rounded-none`/`.voxel-trough`/`text-voxel-trough`/`SceneStage`/`HeroBackground` assertions with editorial paper surfaces, `SegmentedControl`, `InteractiveRow`, `Instrument Serif` `SectionHeading`, and light-paper `Skeleton`/`Table`/`ErrorCard`/`EmptyState`.
- `page-surface-conventions.test.tsx`: Keep `sr-only h1` on `/chat`, `PageLayout` padding opt-out, zero `dvh`, zero custom layout CSS; remove `SceneStage` `backdropMode="page"` block.
- `table-cell-tone.test.tsx` and `no-native-tooltips.test.ts`: Keep intact (update default ink assertion to `text-ink`).

## 6. Documentation & Wiki Sync (Phase 1)

Files to update and validate with `wiki_lint.py`:
- `.agents/rules/design-spec.md`, `apps/web/AGENTS.md`, `PRODUCT.md`, `MOTION.md`
- `wiki/entities/design-system.md`, `wiki/concepts/design-variant-budget.md`, `wiki/concepts/living-scene-backdrops.md` (mark retired), `wiki/entities/global-background.md` (mark retired), `wiki/concepts/homepage-live-arena.md`, `wiki/entities/web-app.md`, `wiki/index.md`

## 7. Phase 2 Blueprint (Flagship Route Redesigns, Separate Worktree / Spec)

After Phase 1 lands green, Phase 2 redesigns the 4 flagship routes and runs 2-pass `/qa` at `360x800` and `1280x900`:
1. **`/` (`LeaderboardPage.tsx`)**: NYT Broadsheet Front Page shell. Double-ruled masthead (Vol/session metadata + 1D/7D/30D cohort excess stats + latest Base/OTS seal) -> 4-card lead standings ribbon (`InteractiveRow`/cards) -> 180D Arena curve (`ArenaChartPanel` in print-ink palette + playback scrubber + synced `ArenaReceiptsTape`) -> fluid 7/5 audit ledger (`PortfolioTrustAuditsTable` with `SegmentedControl` cohort/gate filters) + synchronized inline dossier & retired agents ledger + two-column methodology summary.
2. **`/portfolios/$portfolioId`**: Editorial dossier header (serif strategy title, tabular mono return/alpha/Sharpe strip, settlement proof hash), print-ink equity curve vs SPY with in-flow readout, and full-width tabular positions/trades ledger.
3. **`/lab`**: Broadsheet directory incorporating Track Duel (Systematic vs Frontier LLMs) and Audit Chronicle (Cohort Distribution Dot-Plot + milestone timeline) patterns alongside the clean 3-section lab index.
4. **`/chat`**: Quiet Apple-like editorial workspace (retaining `sr-only h1` and primary prompt input above history, stone composer box, crisp paper message stream, inline `PromoteMemoryPanel`).
