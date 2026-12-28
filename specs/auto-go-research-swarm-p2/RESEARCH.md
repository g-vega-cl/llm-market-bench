# Auto-Go Research Swarm Phase 2 — Roster, Mechanics, and Prompt Namespaces

## 1. Phase 2 Roster (+12 Exploratory Slots -> 30 Total)

| Owner ID | Lane | Stagger Batch | Cadence | Strategy Charter |
| :--- | :--- | :--- | :--- | :--- |
| `swarm-live-spy-vwap` | `live_spy` | 0 | 5m regular hours (09:30-16:00 ET) | Trade intraday SPY deviations around VWAP and opening range extremes; fade overextended spikes and exit into VWAP reversion. |
| `swarm-live-btc-momentum` | `live_btc` | 1 | 5m 24/7 | Trade 24/7 BTC/USD volatility breakouts above/below rolling range with strict reversal cuts when EMA-20 momentum breaks. |
| `swarm-pred-spy-macro` | `daily_spy` | 0 | Pre-market daily (08:45 ET) | Forecast daily SPY open-to-close direction anchored on Treasury yield curve shifts, scheduled macro prints, and liquidity regimes. |
| `swarm-pred-spy-gap` | `daily_spy` | 1 | Pre-market daily (08:45 ET) | Forecast daily SPY direction from overnight gap size, multi-day trend extension, and intraday mean-reversion odds. |
| `swarm-pred-spy-options` | `daily_spy` | 2 | Pre-market daily (08:45 ET) | Forecast daily SPY direction from index put/call skew, implied vs realized vol richness, and option pin/gamma levels. |
| `swarm-pred-spy-fade` | `daily_spy` | 3 | Pre-market daily (08:45 ET) | Contrarian daily SPY forecaster that fades crowded consensus narratives and extreme sentiment dislocations. |
| `swarm-pred-tlt-curve` | `daily_tlt` | 0 | Pre-market daily (08:45 ET) | Forecast daily TLT 20+ year bond direction from yield curve slope, term premium shifts, and economic calendar releases. |
| `swarm-pred-tlt-haven` | `daily_tlt` | 2 | Pre-market daily (08:45 ET) | Forecast daily TLT direction from equity volatility stress, flight-to-safety demand, and macro options positioning. |
| `swarm-pred-picks-momentum` | `daily_picks` | 1 | Pre-market daily (08:45 ET) | Select 3 long momentum/catalyst leaders and 3 short broken-trend laggards for an equal-weight 50/50 daily long/short basket. |
| `swarm-pred-picks-reversion` | `daily_picks` | 3 | Pre-market daily (08:45 ET) | Select 3 oversold quality bounce candidates and 3 overextended euphoria fades for an equal-weight 50/50 daily long/short basket. |
| `swarm-pred-sector-macro` | `weekly_sector` | 1 | Monday pre-market (08:45 ET) | Pick the strongest and weakest GICS sector ETF pair for the week using market breadth, macro regime, and relative strength. |
| `swarm-pred-sector-fade` | `weekly_sector` | 3 | Monday pre-market (08:45 ET) | Contrarian weekly sector rotator picking an oversold lagging sector ETF long against an overextended leader short. |

## 2. Isolated Prompt Namespaces (`prompt_experiments.prompt_name`)

- `daily_portfolio` -> `SWARM_CORE_ANALYSIS_SYSTEM_PROMPT`
- `live_spy`, `live_btc` -> `SWARM_LIVE_INTRADAY_PROMPT`
- `daily_spy`, `daily_tlt`, `daily_picks`, `weekly_sector` -> `SWARM_PREDICTOR_PROMPT`

All three start with `SWARM_` and never collide with benchmark `CORE_ANALYSIS_SYSTEM_PROMPT`, `DAILY_PREDICTOR_PROMPT`, `BOND_PREDICTOR_PROMPT`, `STOCK_PICKER_PROMPT`, `SECTOR_PREDICTOR_PROMPT`, or `LIVE_SPY_TRADER_PROMPT` / `LIVE_BTC_TRADER_PROMPT`.

## 3. Execution & Settlement Mechanics

- **Live 5m (`swarm-live`)**: Reads latest 120 1m bars from Postgres `live_trader_bars` (falling back to Alpaca data API only when stale/empty), computes `calculate_technical_snapshot`, loads recent `MARKET_MOVING` `intraday_market_news` read-only, calls `auto-go` (`X-Purpose: swarm-live-spy` / `swarm-live-btc`), and executes via `execute_intraday_portfolio_turn(..., alpaca_broker=None, reasoning_source="swarm", skip_alpaca_mirror=True)`.
- **Daily SPY & TLT (`daily_spy`, `daily_tlt`)**: `UP` -> 100% cash long; `DOWN` -> 100% notional virtual short (`open_system_short`, `skip_alpaca_mirror=True`); `HOLD` -> flat. Entered at 09:32 ET, settled at 15:52 ET with Brier score `(p_up - y_up)^2` and directional hit flag.
- **Daily Stock Pickers (`daily_picks`)**: 3 up tickers (50% equity split equally, cash long) + 3 down tickers (50% equity split equally, virtual short). Entered at 09:32 ET, settled at 15:52 ET. Equal-weight return = `(avg_long + avg_short) / 2.0`; `is_correct = actual_return_pct > 0`.
- **Weekly Sector (`weekly_sector`)**: Monday pre-market picks best & worst GICS ETFs (`XLK`, `SMH`, `XLE`, `XLF`, `XLV`, `XLY`, `XLI`, `XLB`, `XLU`, `XLRE`, `XLC`, `XOP`, `XME`, `XBI`). Entered Monday 09:32 ET (50% long best, 50% virtual short worst), settled Friday 15:52 ET (or earlier half-day exit).
