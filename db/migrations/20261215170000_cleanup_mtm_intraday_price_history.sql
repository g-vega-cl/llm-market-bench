-- Remove the 5-minute intraday ticks the pre-fix mtm-loop container wrote to
-- price_history on 2026-12-15.
--
-- price_history is daily EOD OHLCV only: technical indicators, autoresearch
-- SPY returns, the trade-price audit and MarketDataCache.get_history all read
-- its rows as daily bars. The old loop wrote 24 cycles (70 tickers each)
-- between 18:08:49Z and 20:05:51Z with open/high/low/volume NULL and
-- price = close. Real daily bars carry OHLCV, so the shape predicate leaves
-- them untouched; the exclusive upper bound keeps later writes out.
--
-- Idempotent (plain DELETE, no schema change): a second run deletes 0 rows.
-- Behaviour test: ./scripts/test_cleanup_mtm_intraday_price_history.sh

DELETE FROM public.price_history
WHERE fetched_at >= timestamptz '2026-12-15 18:08:00+00'
  AND fetched_at < timestamptz '2026-12-15 20:10:00+00'
  AND open IS NULL
  AND high IS NULL
  AND low IS NULL
  AND volume IS NULL
  AND price = close;
