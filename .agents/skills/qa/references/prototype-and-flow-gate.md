# Prototype Triage & Pre-Publish Flow Gate

Deep reference moved out of `.agents/skills/qa/SKILL.md`.

## 1. Auditing a designer's HTML prototype

When given an HTML mock ("follow my design guidelines, I like the concept and placement"), deliver a **triage + rebuild plan**, never an implementation of their CSS. Split three ways:

1. **Placement (usually keep)**: block order, adjacency, and which control drives which panel.
2. **Surface (rewrite)**: run `python3 .agents/skills/qa/scripts/mock-audit.py <mock.html>` (invoke via `python3`, not directly) and consult `references/mock-audit.md` for the palette-to-editorial token map and 5-tier type-ramp collapse.
3. **Data (discard unless proven)**: verify every quoted number against the live RPC at the exact claimed window, reject client-side synthetic multipliers, and check actual population counts. Report what reproduced as loudly as what failed.
4. **State visible spec downgrades**: explicitly call out losses forced by `design-spec.md` (e.g., 36px headline -> 18px, card grid -> table rows). Open the prototype via `file://`, screenshot at two scroll positions, and inspect with `read_file`. One markup must reflow without breakpoint forks.

## 2. Pre-publish Playwright flow gate

Trigger: "run the new feature path every time we build a new feature" / "test visually before it gets published". Deliverable is a **fail-closed pass/fail check** on the built app in the worktree before commit (never a video pipeline).

- **Minimum shape**: `@playwright/test` root devDep pointing `baseURL` at the worktree's served build (`1280x900`, `retries: 0`, `workers: 1`, `screenshot: 'only-on-failure'`, `trace: 'retain-on-first-failure'`). One spec per changed feature asserting URL + visible element + zero console errors + zero failed data requests.
- **Probe live links first**: test redirects/links (`curl -L` or DOM) before writing click paths; routes that 301 or entities without outgoing links break route-based guesses.
- **Load env inside config**: worktrees lack `apps/web/.env`; read the main checkout's `.env` via `git rev-parse --git-common-dir` inside `webServer.env`. Use `__dirname` (not `import.meta.url`) in CJS Playwright configs.
- **Allowlist local PostHog proxy & prove red**: allowlist `/\/p\/[a-z/]+/` for localhost 404s, ignore matching console resource echoes, then temporarily break a heading to verify exit 1 + screenshot + `trace.zip` before restoring. See `references/pre-publish-flow-gate.md`.
