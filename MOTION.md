# Motion Specification

Editorial motion contract for Benchify (`apps/web` and `packages/ui-design-system`).

## Tokens (`apps/web/src/styles/app.css`)

- `--ease-out: cubic-bezier(0.23, 1, 0.32, 1)`
- `--ease-in-out: cubic-bezier(0.77, 0, 0.175, 1)`
- `--dur-press: 100ms` (button/control press and state transitions)
- `--dur-fade: 150ms` (hover washes and state value fades)
- `--dur-state: 200ms` (chart curve focus opacity fade)

## Principles

1. **Restrained editorial polish**: Transitions use `100-150ms` ease-out color/opacity shifts and subtle `active:scale-[0.98]` press feedback on primary `Button`s. Zero bounce, zero drop-shadow motion, zero `backdrop-blur`.
2. **Living scene backdrops retired**: The Cedar Ridge animated diorama backdrop and `SceneStage` parallax engine were retired in Phase 1 of the editorial design system overhaul.
3. **180D Arena replay**: On `/`, first load opens settled on the latest session (zero mount `requestAnimationFrame`). On-demand `Replay 180D` runs a 16s sweep (`SWEEP_DURATION_MS = 16_000`) with 900ms swap dwells (`SWAP_DWELL_MS = 900`) and settles at the final session.
4. **Reduced motion**: Every transition, pulse (`Skeleton`, `Button[isLoading]`), `.header-stat-swap`, `.tape-enter`, and `.arena-exit-ping` honors `prefers-reduced-motion: reduce`.
