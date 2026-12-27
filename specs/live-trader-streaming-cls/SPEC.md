# Live Trader Streaming Label CLS Fix

## Goal
Stop the live trader header from changing layout when the SSE tape stream connects and `(STREAMING)` appears after the session status label.

## Scope
- Web-only presentation change in `LiveAgentConsole.tsx`: keep the session status label constant (`LIVE 24/7` for BTC, `LIVE SESSION` for SPY, `MARKET CLOSED` off-hours) and rely on the existing pulsing status dot for streaming state.
- Add a unit test that opens a mocked EventSource and asserts the label stays exact with no `(STREAMING)` suffix.
- Update the live-agent-trader wiki note.

## Invariants
- No API, Streaming protocol, RPC, database, or engine changes.
- No new UI controls, tooltips, or copy beyond removing the transient `(STREAMING)` suffix.
- The pulsing dot and streaming connection behavior remain unchanged.

## Acceptance
- After the stream opens, the status label text is still exactly `LIVE SESSION` / `LIVE 24/7` with no `(STREAMING)`.
- The header metadata row height and `live-trader-layout` position do not change when streaming starts.
- Targeted tests, typecheck, biome, and `verify.sh --web` pass.
