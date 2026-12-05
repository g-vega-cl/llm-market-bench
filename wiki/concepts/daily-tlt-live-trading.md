---
tags: [concept, trading, bond, tlt, systematic]
category: concept
---

# Daily TLT Live Trading

Daily TLT live trading is the systematic, close-exit day-trading loop for the iShares 20+ Year Treasury Bond ETF. It is the fixed-income counterpart to [[concepts/daily-spy-live-trading]]: both open one position at 09:31 ET on a live quote and flatten before the close (TLT at 15:50, SPY at 15:57), but TLT trades a ~17-year duration bond instrument whose price is driven by Treasury yields, Fed expectations, and macro prints.

## Loop

1. **Predict** — pre-market, the [[entities/bond-predictor]] runs a tool-first arena (`gpt-6-luna`, `deepseek-flash`, Jev) and writes `UP`/`DOWN` forecasts to `daily_predictions` (ticker `TLT`).
2. **Enter** — the daemon's session loop opens one position per model portfolio (`sys-daily-tlt-close-{model}`) at 09:31 ET on a forced-fresh TLT quote: long on `UP`, virtual short on `DOWN`. TLT does not mirror at insert (`mirror=False`); the receipt drain attests the leg later as a one-share sell on the secondary account, so no `NO_MIRROR` row is the end of the story.
3. **Exit** — at 15:50 ET the same loop liquidates on a fresh quote and stamps realized PnL on the entry row ([[entities/daily-bond-trading]]). The retired 16:00 batch — which deleted the session's TLT trades and re-inserted both legs from OHLC plus 2 bps — is gone; `evaluate_daily_predictions` now scores TLT without writing trades, and the lane refuses to run over a session it already owns.
4. **Evaluate & audit** — bottom-up evaluation and the [[entities/portfolio-auditor]] reconcile each model's TLT trades for the session, with idempotent cleanup guarding against double-counting.

Entry and exit are the same code path as SPY: `TLT_LANE` is a row in the lane table, and each leg is one Postgres transaction (`open_daily_session_leg` / `close_daily_session_leg`). See [[concepts/daily-spy-live-trading]].

## Key Properties

- **Directional bet on the curve** — predictions hinge on yield movement; the strategy is explicitly a duration trade, not an equity-index trade.
- **No modeled slippage** — the ledger records the quote the order acted on, so friction is whatever the live market actually showed.
- **Full-cash sizing** — each model portfolio commits 100% of available cash per session.

## Related

- [[entities/bond-predictor]]
- [[entities/daily-bond-trading]]
- [[concepts/system-portfolios]]
- [[concepts/daily-spy-live-trading]]
