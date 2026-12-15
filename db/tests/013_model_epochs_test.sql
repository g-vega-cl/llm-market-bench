-- Assertions for 013_model_epochs_test.sql (run by scripts/test_model_epochs.sh
-- after applying 20261215130000_rename_model_portfolios.sql,
-- 20261215140000_model_epochs_and_trade_version.sql, and
-- 20261215160000_portfolio_epoch_provider_revision.sql on a throwaway PostgreSQL).
--
-- Seeded pre-migration:
--   P_DS 11111111... owner deepseek-flash            (slot unchanged)
--   P_MM 22222222... owner MiniMax-M3.1-Flash        -> minimax-flash
--   P_PK 33333333... owner sys-picks-gpt-6-luna      -> sys-picks-gpt-luna
--   P_NM 44444444... owner sys-max-pain              (non-model, untouched)
--   P_HA 55555555... owner gpt-5.6-luna              (archived model book)
--   P_HK 66666666... owner claude-haiku-5-5          -> claude-haiku

\set ON_ERROR_STOP on

DO $$
DECLARE
    n INT;
    v TEXT;
BEGIN
    -- 1. Rename: active versioned owners moved to family slots, row ids preserved.
    SELECT count(*) INTO n FROM public.portfolios
     WHERE id IN ('22222222-2222-2222-2222-222222222222',
                  '33333333-3333-3333-3333-333333333333',
                  '66666666-6666-6666-6666-666666666666',
                  '88888888-8888-8888-8888-888888888888')
       AND owner_id IN ('minimax-flash', 'sys-picks-gpt-luna', 'claude-haiku', 'gemini-flash-lite');
    IF n <> 4 THEN
        RAISE EXCEPTION 'expected 4 renamed portfolios with unchanged ids, found %', n;
    END IF;
    SELECT count(*) INTO n FROM public.portfolios
     WHERE owner_id IN ('MiniMax-M3.1-Flash', 'sys-picks-gpt-6-luna', 'claude-haiku-5-5', 'gemini-3.5-flash-lite');
    IF n <> 0 THEN
        RAISE EXCEPTION 'versioned owner ids still present: %', n;
    END IF;
    SELECT owner_id INTO v FROM public.portfolios WHERE id = '44444444-4444-4444-4444-444444444444';
    IF v <> 'sys-max-pain' THEN
        RAISE EXCEPTION 'unmapped portfolio owner changed: %', v;
    END IF;

    -- 2. Anchoring whitelist follows the slots.
    IF NOT public.is_anchored_benchmark_owner('claude-haiku')
       OR NOT public.is_anchored_benchmark_owner('minimax-flash')
       OR public.is_anchored_benchmark_owner('claude-haiku-5-5')
       OR NOT public.is_anchored_benchmark_owner('sys-picks-gpt-luna')
       OR public.is_anchored_benchmark_owner('gpt-5.6-luna') THEN
        RAISE EXCEPTION 'is_anchored_benchmark_owner slot whitelist mismatch';
    END IF;

    -- 3. Epochs seeded: five active model-driven books open, archived closed, non-model none.
    SELECT count(*) INTO n FROM public.portfolio_model_epochs
     WHERE ended_at IS NULL
       AND portfolio_id IN ('11111111-1111-1111-1111-111111111111',
                            '22222222-2222-2222-2222-222222222222',
                            '33333333-3333-3333-3333-333333333333',
                            '66666666-6666-6666-6666-666666666666',
                            '88888888-8888-8888-8888-888888888888');
    IF n <> 5 THEN
        RAISE EXCEPTION 'expected 5 open epochs for active model books, found %', n;
    END IF;
    SELECT count(*) INTO n FROM public.portfolio_model_epochs
     WHERE ended_at IS NOT NULL AND portfolio_id = '55555555-5555-5555-5555-555555555555';
    IF n <> 1 THEN
        RAISE EXCEPTION 'expected 1 closed epoch for archived model book, found %', n;
    END IF;
    SELECT model_id INTO v FROM public.portfolio_model_epochs
     WHERE portfolio_id = '55555555-5555-5555-5555-555555555555';
    IF v <> 'gpt-5.6-luna' THEN
        RAISE EXCEPTION 'archived epoch model_id wrong: %', v;
    END IF;
    SELECT count(*) INTO n FROM public.portfolio_model_epochs
     WHERE ended_at IS NOT NULL AND portfolio_id = '77777777-7777-7777-7777-777777777777';
    IF n <> 1 THEN
        RAISE EXCEPTION 'expected 1 closed epoch for archived Jev book, found %', n;
    END IF;
    SELECT model_id INTO v FROM public.portfolio_model_epochs
     WHERE portfolio_id = '77777777-7777-7777-7777-777777777777';
    IF v <> '~typesafe/jev-latest' THEN
        RAISE EXCEPTION 'archived Jev epoch model_id wrong: %', v;
    END IF;
    SELECT count(*) INTO n FROM public.portfolio_model_epochs
     WHERE portfolio_id = '44444444-4444-4444-4444-444444444444';
    IF n <> 0 THEN
        RAISE EXCEPTION 'non-model portfolio got an epoch: %', n;
    END IF;

    -- 3b. Provider revisions backfilled for open Gemini / DeepSeek epochs only.
    SELECT provider_revision INTO v FROM public.portfolio_model_epochs
     WHERE portfolio_id = '11111111-1111-1111-1111-111111111111' AND ended_at IS NULL;
    IF v IS DISTINCT FROM 'DeepSeek-V4.1-Flash' THEN
        RAISE EXCEPTION 'DeepSeek open epoch provider_revision wrong: %', v;
    END IF;
    SELECT provider_revision INTO v FROM public.portfolio_model_epochs
     WHERE portfolio_id = '88888888-8888-8888-8888-888888888888' AND ended_at IS NULL;
    IF v IS DISTINCT FROM '3.5-flash-lite-07-2026' THEN
        RAISE EXCEPTION 'Gemini open epoch provider_revision wrong: %', v;
    END IF;
    SELECT provider_revision INTO v FROM public.portfolio_model_epochs
     WHERE portfolio_id = '55555555-5555-5555-5555-555555555555';
    IF v IS NOT NULL THEN
        RAISE EXCEPTION 'closed archived epoch provider_revision expected NULL, got %', v;
    END IF;

    -- 4. Backfilled trades: decision first, then the covering epoch, null for non-model.
    SELECT model_version INTO v FROM public.trades WHERE id = 'aaaaaaaa-0000-0000-0000-000000000001';
    IF v IS DISTINCT FROM 'deepseek-flash' THEN
        RAISE EXCEPTION 'T1 (epoch backfill) expected deepseek-flash, got %', v;
    END IF;
    SELECT model_version INTO v FROM public.trades WHERE id = 'aaaaaaaa-0000-0000-0000-000000000002';
    IF v IS DISTINCT FROM 'MiniMax-M3.1-Flash' THEN
        RAISE EXCEPTION 'T2 (decision backfill) expected MiniMax-M3.1-Flash, got %', v;
    END IF;
    SELECT model_version INTO v FROM public.trades WHERE id = 'aaaaaaaa-0000-0000-0000-000000000003';
    IF v IS NOT NULL THEN
        RAISE EXCEPTION 'T3 (non-model) expected NULL, got %', v;
    END IF;
    SELECT model_version INTO v FROM public.trades WHERE id = 'aaaaaaaa-0000-0000-0000-000000000004';
    IF v IS DISTINCT FROM 'gpt-5.6-luna' THEN
        RAISE EXCEPTION 'T4 (archived closed epoch) expected gpt-5.6-luna, got %', v;
    END IF;
    SELECT model_version INTO v FROM public.trades WHERE id = 'aaaaaaaa-0000-0000-0000-000000000005';
    IF v IS DISTINCT FROM 'claude-haiku-5-5' THEN
        RAISE EXCEPTION 'T5 (renamed slot epoch) expected claude-haiku-5-5, got %', v;
    END IF;
    SELECT model_version INTO v FROM public.trades WHERE id = 'aaaaaaaa-0000-0000-0000-000000000012';
    IF v IS DISTINCT FROM '~typesafe/jev-latest' THEN
        RAISE EXCEPTION 'T12 (archived Jev closed epoch) expected ~typesafe/jev-latest, got %', v;
    END IF;

    -- 5. Trigger fills new rows: decision beats epoch; epoch fills no-decision trades;
    --    explicit model_version is preserved; non-model stays NULL.
    INSERT INTO public.trades (id, portfolio_id, ticker, signal, quantity, price, decision_id, executed_at)
    VALUES ('aaaaaaaa-0000-0000-0000-000000000006', '11111111-1111-1111-1111-111111111111',
            'SPY', 'BUY', 1, 500, 'bbbbbbbb-0000-0000-0000-000000000002', '2026-12-04T15:00:00Z');
    SELECT model_version INTO v FROM public.trades WHERE id = 'aaaaaaaa-0000-0000-0000-000000000006';
    IF v IS DISTINCT FROM 'deepseek-v9-preview' THEN
        RAISE EXCEPTION 'T6 (decision precedence) expected deepseek-v9-preview, got %', v;
    END IF;

    INSERT INTO public.trades (id, portfolio_id, ticker, signal, quantity, price, executed_at)
    VALUES ('aaaaaaaa-0000-0000-0000-000000000007', '11111111-1111-1111-1111-111111111111',
            'SPY', 'BUY', 1, 501, '2026-12-04T15:05:00Z');
    SELECT model_version INTO v FROM public.trades WHERE id = 'aaaaaaaa-0000-0000-0000-000000000007';
    IF v IS DISTINCT FROM 'deepseek-flash' THEN
        RAISE EXCEPTION 'T7 (trigger epoch fill) expected deepseek-flash, got %', v;
    END IF;

    INSERT INTO public.trades (id, portfolio_id, ticker, signal, quantity, price, executed_at)
    VALUES ('aaaaaaaa-0000-0000-0000-000000000008', '44444444-4444-4444-4444-444444444444',
            'SPY', 'BUY', 1, 502, '2026-12-04T15:10:00Z');
    SELECT model_version INTO v FROM public.trades WHERE id = 'aaaaaaaa-0000-0000-0000-000000000008';
    IF v IS NOT NULL THEN
        RAISE EXCEPTION 'T8 (non-model trigger) expected NULL, got %', v;
    END IF;

    INSERT INTO public.trades (id, portfolio_id, ticker, signal, quantity, price, executed_at, model_version)
    VALUES ('aaaaaaaa-0000-0000-0000-000000000009', '11111111-1111-1111-1111-111111111111',
            'SPY', 'BUY', 1, 503, '2026-12-04T15:15:00Z', 'explicit-version');
    SELECT model_version INTO v FROM public.trades WHERE id = 'aaaaaaaa-0000-0000-0000-000000000009';
    IF v IS DISTINCT FROM 'explicit-version' THEN
        RAISE EXCEPTION 'T9 (explicit version) expected explicit-version, got %', v;
    END IF;

    -- 6. Epoch bump: close the old epoch, open a new one, then new trades get the new
    --    model while a backdated trade still resolves to the closed epoch's model.
    UPDATE public.portfolio_model_epochs
       SET ended_at = '2026-12-10T00:00:00Z'
     WHERE portfolio_id = '11111111-1111-1111-1111-111111111111' AND ended_at IS NULL;
    INSERT INTO public.portfolio_model_epochs (portfolio_id, model_id, started_at)
    VALUES ('11111111-1111-1111-1111-111111111111', 'deepseek-v10', '2026-12-10T00:00:00Z');

    INSERT INTO public.trades (id, portfolio_id, ticker, signal, quantity, price, executed_at)
    VALUES ('aaaaaaaa-0000-0000-0000-000000000010', '11111111-1111-1111-1111-111111111111',
            'SPY', 'BUY', 1, 504, '2026-12-11T15:00:00Z');
    SELECT model_version INTO v FROM public.trades WHERE id = 'aaaaaaaa-0000-0000-0000-000000000010';
    IF v IS DISTINCT FROM 'deepseek-v10' THEN
        RAISE EXCEPTION 'T10 (post-bump) expected deepseek-v10, got %', v;
    END IF;

    INSERT INTO public.trades (id, portfolio_id, ticker, signal, quantity, price, executed_at)
    VALUES ('aaaaaaaa-0000-0000-0000-000000000011', '11111111-1111-1111-1111-111111111111',
            'SPY', 'BUY', 1, 505, '2026-12-05T15:00:00Z');
    SELECT model_version INTO v FROM public.trades WHERE id = 'aaaaaaaa-0000-0000-0000-000000000011';
    IF v IS DISTINCT FROM 'deepseek-flash' THEN
        RAISE EXCEPTION 'T11 (backdated to closed epoch) expected deepseek-flash, got %', v;
    END IF;

    -- 7. At most one open epoch per portfolio (unique partial index).
    BEGIN
        INSERT INTO public.portfolio_model_epochs (portfolio_id, model_id, started_at)
        VALUES ('22222222-2222-2222-2222-222222222222', 'minimax-m4', '2026-12-12T00:00:00Z');
        RAISE EXCEPTION 'second open epoch was accepted';
    EXCEPTION WHEN unique_violation THEN
        NULL;
    END;
END
$$;
