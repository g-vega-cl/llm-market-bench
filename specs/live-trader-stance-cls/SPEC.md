# Live Trader Stance CLS Fix

## Goal
Remove Jev's standalone BUY/HOLD/SELL probability breakdown row from the Active Agent Stance card on `/live-trader` because it is distracting and wraps at mid/mobile widths, changing card height and shifting the chart when switching between the auto-go and Jev tabs.

## Scope
- Web-only presentation change in `LiveAgentConsole.tsx`; keep `probabilities` in the fetched Jev stance payload and the thought trace text untouched.
- Keep the `Action` value and `Agent Conviction` bar unchanged; render the portfolio strip as a stable two-column grid below `md` so label/equity width differences cannot change row wrapping between tabs.
- Drop the duplicate `Jev Classifier` status label in the header (the selected tab already names it), so auto-go and Jev headers occupy the same height at narrow widths.
- Update the Jev stance unit test and the live-agent-trader wiki note.

## Invariants
- No API, RPC, database, or engine changes.
- No new UI controls, tooltips, or copy.
- Auto-go/SPY views and Jev tab behavior remain identical otherwise.

## Acceptance
- The stance card never renders `stance-probabilities` or standalone `BUY x% / HOLD x% / SELL x%` labels.
- Switching between auto-go and Jev tabs produces zero vertical layout shift of `live-trader-layout` at 1280px, 768px, and 360px viewports.
- Targeted tests, typecheck, biome, and `verify.sh --web` pass.
