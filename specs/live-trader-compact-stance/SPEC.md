# Live Trader Compact Stance

## Goal
Remove the `/live-trader` desk header copy and duplicate price strip, then move a compacted Active Agent Stance card into the strip's slot above the chart.

## Metric
- HomePage no longer renders the "Live Trader Desk" header block.
- LiveAgentConsole no longer renders the `live-price-header` card (Last / change / ET time / OHLC).
- Active Agent Stance sits above `live-trader-layout` (and therefore above the chart) with the same auto-go/Jev tabs, action, conviction, probabilities, and portfolio metrics in a tighter horizontal layout.
- Thought Trace remains in the right rail beside the chart.

## Invariants
- Existing data/state/streaming behavior unchanged; SPY default and BTC tabs preserved.
- Existing chart behavior unchanged.
- House design tokens and DS primitives only; no new dependencies or breakpoints.
- Web-only, no DB/RPC/engine changes.

## Acceptance
- Tests assert no `live-price-header`, no "Live Trader Desk" heading, stance above chart and outside rail, thought trace in rail.
- Targeted tests, biome, typecheck, browser QA at 1280/360, and `verify.sh --web` pass.
