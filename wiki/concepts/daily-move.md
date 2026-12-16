---
tags: [metrics, portfolios, web, performance]
category: concept
---

# Daily Move

A per-portfolio metric that reports the most recent day-over-day percentage
change in total equity. It gives viewers an at-a-glance sense of how a portfolio
performed in the latest recorded session, without needing to read the full
equity curve.

## Calculation

The metric is derived directly from the portfolio's `portfolio_performance`
history series. It compares the two most recent snapshots:

```
todayPct = (last.total_equity - prev.total_equity) / prev.total_equity * 100
```

- `last` is the newest snapshot (highest date) in the series
- `prev` is the one immediately before it
- If fewer than two snapshots exist, no value is produced and the metric is
  hidden
- If `prev` equity is zero, the percentage falls back to `0` rather than
  dividing by zero

Because it is computed from persisted equity history rather than live quotes, it
aligns exactly with the values already shown in the portfolio performance charts
and stays consistent across surfaces.

## Where It Appears

### Portfolio Detail Page

A `Daily Move` metric tile sits alongside `Total Equity` and `Cash` (see
[[entities/web-app]]). Its icon is `📈` for gains and `📉` for losses, and the
value is formatted with a leading `+` for non-negative changes (e.g. `+1.00%`,
`-1.50%`). The tile is only rendered when at least two history points exist.

### Portfolios Page

Each active portfolio card shows a compact badge with the same percentage — a
`success` color scheme for gains, `danger` for losses. Retired portfolios do not
show the badge. The values are pulled from the comparison performance dataset
(`fetchAllActivePortfolioPerformance`) and indexed by portfolio id, so cards do
not need to fetch history individually. Below the cash and buying power metrics,
each card renders a subtle `Last updated` footer indicating the exact Eastern Time
timestamp of the portfolio's latest valuation.


## Since Open vs Daily Move

`portfolio_performance.open_equity` stores each active portfolio's session-open
equity once per trading day (write-once, captured by the `open_snapshot` daemon lane
in the first 30 seconds to 3 minutes after the 09:30 ET open via
`apps/engine/scripts/update_prices.py` `capture_open_equity`). `since open = current total_equity −
open_equity`; unlike Daily Move it excludes the overnight gap. Later
`portfolio_performance` upserts never overwrite `open_equity`.

## Related

- [[entities/web-app]] — the frontend surfaces that render this metric
- [[concepts/system-portfolios]] — system portfolios are included in the
  portfolio universe and display the same daily move indicators
- [[entities/database]] — `portfolio_performance` is the backing table
