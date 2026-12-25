# PRODUCT.md

## Core promise: show the receipts

Most finance products sell black-box hype, cherry-picked backtests, or unverifiable claims. Benchify flips that dynamic. A skeptical visitor should look at a leaderboard or strategy page, think "this cannot be real", and immediately find every piece of proof right on the page:

1. Exact point-in-time inputs, prompts, and tool-call traces for every model turn.
2. Full trade ledgers, cash balances, slippage assumptions, and losing streaks alongside winners.
3. External Alpaca paper-order attestations and reproducible evaluation formulas so results cannot be retroactively doctored.
4. Clear, audited live strategy scoreboards on `/` ("Is this trustworthy enough for me to mirror these trades?") with zero backtest hype.

## Audience and editorial voice

- **Reader mindset**: Quant-curious engineers, skeptical retail investors, and AI builders who spot marketing fluff immediately.
- **Voice**: Plain, concrete, opinionated, and backed by numbers. State exact returns, drawdowns, sample sizes, and failure modes. Apply `.agents/skills/unslop/SKILL.md` to all copy.
- **Design inspirations**:
  - Financial Times Alphaville for warm newsprint authority and disciplined data storytelling.
  - The New York Times broadsheet for centered double-ruled mastheads, serif headlines, and clear editorial hierarchy.
  - Apple for restrained spacing, segmented controls, crisp surfaces, and subtle 100-150ms interaction polish.

## Product guardrails for UI and feature work

- **Pair with editorial design spec**: `PRODUCT.md` defines product intent and proof density; `.agents/rules/design-spec.md` defines the light editorial paper visual grammar (`#FDFCF9` ground, `#1E1B2E` ink, `Instrument Serif` + `Inter` + `JetBrains Mono`). Read both before changing any route in `apps/web`.
- **Primary action front and center**: On `/` and `/chat`, keep the audited strategy evidence or active input at the top of the 360px mobile viewport above history or explainers.
- **Proof in-flow, never hidden**: Render score breakdowns, trade reasons, and point inspections in-flow inside recessed `bg-stone border border-rule rounded` slots rather than hiding evidence behind banned tooltips, modals, or accordions.
- **Disclose coverage and limits**: State asset coverage (such as US equities vs international tickers), slippage, and pending-settlement states plainly near the numbers they qualify.
