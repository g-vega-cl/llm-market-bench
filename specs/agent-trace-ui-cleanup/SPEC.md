# Agent trace UI cleanup and tonal-depth design spec

## Objective
Align `/reasoning`, `/chat`, and `.agents/rules/design-spec.md` on one strict Matcha & Cedar Voxel standard with flat in-flow proof, zero modals, zero legacy palette classes, and explicit tonal-depth rules.

## Simplest Acceptable Version
Keep `rounded-none` and zero `backdrop-blur` across the entire app, document tonal-depth/border restraint in `design-spec.md` §5, clean legacy palette/breakpoint/empty-skeleton/hover-only-copy drifts in `/reasoning`, convert `/chat`'s `ToolTracesView` and `PromoteMemoryModal` into always-visible/in-flow `.voxel-trough` panels (renaming to `PromoteMemoryPanel`), and tighten `contrast-audit.test.tsx`.

## Non-goals
- No new npm dependencies or `affectui` copy-paste.
- No streaming rewrite of `/chat` (`sendTurnWithRetry` stays request/response).
- No backend schema changes or new tool-call latency/args columns.
- No `ChatFrame.tsx` viewport-height refactor.
- No edits to `db/migrations/*`, `apps/engine/*`, or unrelated dirty files in main.

## Acceptance Criteria
- WHEN viewing `.agents/rules/design-spec.md` §5, THE SYSTEM SHALL retain `rounded-none` and zero `backdrop-blur` and specify tonal-depth separation over nested borders.
- WHEN viewing `/reasoning`, THE SYSTEM SHALL render fluent breakpoint-free layout with Matcha Voxel tokens only, zero `m-0`/`mb-*`/`-mx-*` child margins, zero fake `<Skeleton>` in the empty state, and always-visible Copy buttons.
- WHEN a `/chat` assistant reply includes `tool_traces`, THE SYSTEM SHALL render them immediately inside a flat `.voxel-trough` list with no collapsible toggle.
- WHEN promoting a `/chat` reply to memory, THE SYSTEM SHALL render `PromoteMemoryPanel` in-flow directly beneath that assistant message with zero `fixed inset-0` overlay modal and Matcha Voxel tokens only.
- WHEN running `contrast-audit.test.tsx`, THE SYSTEM SHALL catch legacy palette utilities (`text-gray-400`, `bg-*-950/*`, `bg-zinc-950`, `text-sky-300`, `border-cyan-*`, `text-amber-200`, `text-blue-300`, `text-emerald-300`, `text-red-300`).

## Permitted Paths
- `specs/agent-trace-ui-cleanup/SPEC.md`
- `.agents/rules/design-spec.md`
- `apps/web/src/features/reasoning/pages/ReasoningPage.tsx`
- `apps/web/src/features/reasoning/pages/ReasoningPage.test.tsx`
- `apps/web/src/features/reasoning/components/HumanFriendlyPrompt.tsx`
- `apps/web/src/features/reasoning/components/HumanFriendlyResponse.tsx`
- `apps/web/src/features/reasoning/components/FormattedContent.tsx`
- `apps/web/src/features/reasoning/components/DataCard.tsx`
- `apps/web/src/features/reasoning/components/ReasoningPage.test.tsx`
- `apps/web/src/features/chat/ChatInterface.tsx`
- `apps/web/src/features/chat/ChatPage.test.tsx`
- `apps/web/src/features/chat/PromoteMemoryModal.tsx` (removed)
- `apps/web/src/features/chat/PromoteMemoryModal.test.tsx` (removed)
- `apps/web/src/features/chat/PromoteMemoryPanel.tsx`
- `apps/web/src/features/chat/PromoteMemoryPanel.test.tsx`
- `apps/web/src/test/contrast-audit.test.tsx`

## Forbidden Red-Line Paths
- `db/migrations/*`, `apps/engine/*`, `.github/workflows/*`, safety/finish gates.

## Verification Commands
- `cd .worktrees/agent-trace-ui-cleanup && pnpm biome check && pnpm --filter web typecheck && pnpm build:web`
- `cd .worktrees/agent-trace-ui-cleanup/apps/web && pnpm test src/features/chat src/features/reasoning src/test/contrast-audit.test.tsx src/test/design-standardization.test.tsx src/test/design-variant-budget.test.tsx src/test/page-surface-conventions.test.tsx`
