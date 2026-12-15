-- Assertions for the mtm intraday price-history cleanup (run after
-- db/migrations/20261215170000_cleanup_mtm_intraday_price_history.sql; see
-- scripts/test_cleanup_mtm_intraday_price_history.sh for fixtures).

\set ON_ERROR_STOP on
SET client_min_messages = notice;

DO $$
BEGIN
    -- The three synthetic 5-minute ticks inside the window are gone.
    ASSERT (
        SELECT count(*) FROM public.price_history
        WHERE ticker IN ('SPY', 'NVDA', 'AAPL')
          AND fetched_at >= timestamptz '2026-12-15 18:08:00+00'
          AND fetched_at < timestamptz '2026-12-15 20:10:00+00'
          AND open IS NULL AND high IS NULL AND low IS NULL AND volume IS NULL
    ) = 0, 'intraday mtm ticks must be deleted';

    -- A real daily bar inside the same window survives (OHLCV present).
    ASSERT (
        SELECT count(*) FROM public.price_history
        WHERE ticker = 'SPY' AND fetched_at = timestamptz '2026-12-15 18:30:00+00'
          AND open IS NOT NULL AND high IS NOT NULL AND low IS NOT NULL AND volume IS NOT NULL
    ) = 1, 'real daily bars inside the window must be preserved';

    -- Same NULL-OHLCV shape before the window is out of scope.
    ASSERT (
        SELECT count(*) FROM public.price_history
        WHERE ticker = 'SPY' AND fetched_at = timestamptz '2026-12-15 18:07:59+00'
    ) = 1, 'rows before the window must be preserved';

    -- Same shape at the exclusive upper bound is out of scope.
    ASSERT (
        SELECT count(*) FROM public.price_history
        WHERE ticker = 'SPY' AND fetched_at = timestamptz '2026-12-15 20:10:00+00'
    ) = 1, 'rows at the exclusive upper bound must be preserved';

    -- A row in the window with volume present does not match the tick shape.
    ASSERT (
        SELECT count(*) FROM public.price_history
        WHERE ticker = 'AAPL' AND fetched_at = timestamptz '2026-12-15 19:00:00+00'
          AND volume IS NOT NULL
    ) = 1, 'rows with volume inside the window must be preserved';

    ASSERT (SELECT count(*) FROM public.price_history) = 5,
        'only the three synthetic tick rows may be deleted';
END $$;
