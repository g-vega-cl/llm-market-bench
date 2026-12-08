---
tags: [design-system, ui, anti-patterns, microcopy, telemetry, research]
category: source
---

# Source: LLM UI Smells & How to Avoid Them

Synthesized from `birep`'s *"LLM UI Smells & How to Avoid Them"* (stored in full at `knowledge-db/curated/llm-ui-smells-and-how-to-avoid-them.md`), mapped to Benchify's Matcha & Cedar / Cheddar Voxel design system and `PRODUCT.md`.

## Core Principle: The Motivated Move

Like a camera move in cinema, every animation, border, badge, and text label in a UI must **orient the user, communicate a real state change, or guide a high-priority action**. Anything added solely to look "modern" or "technical" is visual noise and should be cut.

## Key Takeaways & Benchify Mapping

1. **Monospace "Eyebrows" & Tactical Furniture (Smell 1)**: Reserve `font-mono` for real numerical telemetry, tickers, timestamps, and code (`tabular-nums`), not decorative `// 01 — MODULE` or `tracking-widest` kickers above self-explanatory headings.
2. **Context Leakage vs. "Show the Receipts" (Smell 2)**: Keep user-meaningful provenance (`PRODUCT.md`: model names, tool traces, formulas, Alpaca order attestations), but strip internal plumbing leakage (worker queue internals, tech-stack bragging, raw DB enum phrasing).
3. **Pulsing Badges & Fake Telemetry (Smell 3)**: Restrict `animate-pulse` to genuine loading/streaming states (`Skeleton`, `Button[isLoading]`, active SSE streams) and ban `animate-ping`; never pulse static status pills or display badges for perpetual default states.
4. **Generic Purple / Aurora & Card Inception (Smells 4 & 5)**: Already enforced by `.agents/rules/design-spec.md` §5–6 (single Matcha & Cedar / Cheddar palette, zero `backdrop-blur`, zero nested `.voxel-card`s).
5. **Emoji Over-Decoration & Performative Copy (Smells 6 & 7)**: Zero decorative emojis across UI source and config (`apps/web/src/test/design-variant-budget.test.tsx`), zero redundant button helper sentences, and zero startup buzzwords (`supercharge`, `unleash`, `unlock`, `elevate`, `streamline`, `empower`, `cutting-edge`, `next-generation`, `command center`).
6. **Second-Order "Tasteful AI" Trap (Smell 8)**: Avoid falling into generic indie-hacker serif + terracotta + `//` styling; Matcha & Cedar stays grounded in strict 0px voxel hardware geometry and flat data tables.

## Related

- [[entities/design-system]]
- [[concepts/unslop-editing]]
- [[concepts/design-variant-budget]]
- [[concepts/living-scene-backdrops]]
