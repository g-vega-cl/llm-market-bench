# Wiki Semantic Sync & Emerging Patterns (Dec 2026 Audit)

## Objective
Bring `wiki/` into factual parity with the post-Dec 20 codebase (including all fixes landing in Waves 1–4), document emerging Dec 2026 patterns, replace all 32 `Auto-indexed page` summaries in `wiki/index.md`, and clean up resolved entries and section ordering in `wiki/entities/triage-inbox.md`.

## Simplest Acceptable Version
Fix all 27 verified factual contradictions across core `wiki/entities/` and `wiki/concepts/` pages, expand `trade-reasoning.md`, `design-system.md`, `agentic-worktree-spine.md`, `agent-pre-tool-gate.md`, and `verify-skill.md`, create `goal-card-communication.md` and `homepage-live-arena.md`, replace all 32 `Auto-indexed page` placeholders in `wiki/index.md`, fix `strata-laya-double-ratchet.md` self-link and `web-deployment-source.md` superseded banner, move `## Related` to the bottom of `wiki/entities/triage-inbox.md`, and delete resolved triage items verified fixed across this audit + Waves 1–4.

## Non-goals
- Do not edit any code outside `wiki/` or `specs/wiki-semantic-sync-dec20/SPEC.md`.
- Do not keep unverified guesses as fixed; only delete `triage-inbox.md` bullets verified fixed on disk.

## Acceptance Criteria
- WHEN `./apps/engine/.venv/bin/python3 apps/engine/wiki_lint.py` runs, THE SYSTEM SHALL exit 0 with zero broken wikilinks, zero broken code refs, and zero oversized rule files.
- WHEN `wiki/index.md` is searched for `Auto-indexed page`, THE SYSTEM SHALL return 0 matches.
- WHEN `wiki/entities/triage-inbox.md` is inspected, THE SYSTEM SHALL have `## Related` at the bottom and zero already-resolved bullets from the audit list.
- WHEN the 27 drifted pages and 7 new/expanded concept pages are read, THE SYSTEM SHALL match the live code (10 daemon loops, 10 MiniPC services, 36 CLI commands with `daily-recap`, read-only auditor, `15:57-16:00` picks exit, `ledger_note`/`reasoning_source`, `auto-go` `high`, 2-item topbar, text-based `/grill-me`, shared `.agents/skills/`).

## Permitted Paths
- `specs/wiki-semantic-sync-dec20/SPEC.md`
- `wiki/**`

## Forbidden Red-Line Paths
- Everything outside `wiki/` and `specs/wiki-semantic-sync-dec20/SPEC.md`

## Verification Commands
- `./apps/engine/.venv/bin/python3 apps/engine/wiki_lint.py`
