---
tags: [design-system, ui, governance, testing, variants]
category: concept
---

# Design Variant Budget

The Design Variant Budget caps stylistic variety across `apps/web` and `@llm-market-bench/ui-design-system`. Enforced by `apps/web/src/test/design-variant-budget.test.tsx`.

## Core Rules

1. **At most two variants per primitive**:
   - `Button`: `solid` | `outline`
   - `Badge`: `solid` | `soft`
   - `Card`: `default` | `outlined`
2. **Zero legacy decorative props**: No `gradient`, `rounded`, `radius`, or `severity` props on primitives or `SectionHeading`.
3. **Zero legacy theme residue**: Zero `dark:`, zero `text-white`, zero `backdrop-blur`, zero `font-light`/`font-extrabold`/`font-black`, zero `text-[9px]`/`text-[10px]`, zero `text-5xl`..`text-7xl`.
4. **Zero raw `<button>` elements in `apps/web`**: Interactive controls route through `Button`, `SegmentedControl`, or `InteractiveRow` in `@llm-market-bench/ui-design-system`.
5. **Motivated UI & anti-slop guards**: Zero decorative emojis, zero fake `animate-pulse`/`animate-ping`/`.live-dot` telemetry outside approved loading/streaming states, zero startup marketing buzzwords, and zero new thick left accent stripes (`border-l-2`/`4`/`8`).

## Related

- [[entities/design-system]]
- [[concepts/fluent-responsive-design]]
- [[concepts/in-flow-inspection]]
- [[concepts/page-surface-conventions]]
