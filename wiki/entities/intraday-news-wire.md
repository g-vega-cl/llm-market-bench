---
tags: [web, today, news, catalysts, component]
category: entity
---

# Intraday News Wire

The Intraday News Wire (`IntradayNewsWire`) is the Today-page component that surfaces Jev-vetted intraday catalysts to human readers. It renders the `intraday_market_news` records as a live card grid, giving a real-time view of what the trading agents are reacting to.

## Data Flow

- Historical module note: `fetchIntradayNews(limit=50)` and `TodayPage` were retired with the legacy `/today` route (`apps/web/src/routes/today.tsx` now redirects to `/`). They previously queried `intraday_market_news` ordered by `event_timestamp` descending with Eastern-time formatting.

## Rendering & Tabs

The header includes a two-tab switcher built with `@llm-market-bench/ui-design-system` `Button` primitives:
- **⚡ Catalysts (`MARKET_MOVING`)** — default active tab showing high-impact catalysts with green `success` badges (`⚡ MARKET_MOVING <confidence>%`).
- **🔇 Filtered Noise (`NOISE`)** — secondary tab showing headlines rejected by Jev with neutral badges (`🔇 NOISE <confidence>%`), allowing human readers to audit what the sieve filtered out.

Each card shows the ET timestamp, source, Jev badge, headline, truncated summary, up to four ticker badges, and an external source link when a URL is present.

## Related

- [[entities/intraday-news]]
- [[concepts/jev-news-sieve]]
- [[entities/web-app]]
- [[entities/database]]
