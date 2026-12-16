-- ============================================================================
-- Migration: 20261215203000_reject_versioned_model_owner.sql
-- A stale engine process that still builds owner ids from a model version
-- created the 2026-12-15 forks (`sys-picks-gpt-6-luna`,
-- `sys-daily-spy-MiniMax-M3.1-Flash`, …). The version-free slots are now the
-- only owner ids; reject an insert/owner rename that uses a versioned model
-- id, bare or under the model-driven `sys-*` prefixes.
-- Mapping is the PORTFOLIO_MODELS pairs where slot <> model id; the
-- `versioned_owner_map_begin/end` block is pinned against packages/config/models.json
-- by apps/engine/tests/test_versioned_owner_guard.py.
-- Existing rows are untouched: the trigger only fires on INSERT or a change to
-- owner_id.
-- ============================================================================

BEGIN;

CREATE OR REPLACE FUNCTION public.reject_versioned_model_owner()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $fn$
DECLARE
    v_owner TEXT := btrim(COALESCE(NEW.owner_id, ''));
    v_prefixes TEXT[] := ARRAY[
        '',
        'sys-picks-',
        'sys-daily-spy-',
        'sys-daily-spy-close-',
        'sys-daily-tlt-close-'
    ];
    v_version TEXT;
    v_slot TEXT;
BEGIN
    IF TG_OP = 'UPDATE' AND NEW.owner_id IS NOT DISTINCT FROM OLD.owner_id THEN
        RETURN NEW;
    END IF;

    -- versioned_owner_map_begin
    FOR v_slot, v_version IN
        SELECT * FROM (VALUES
            ('claude-haiku', 'claude-haiku-5-5'),
            ('gpt-luna', 'gpt-6-luna'),
            ('gemini-flash-lite', 'gemini-3.5-flash-lite'),
            ('minimax-flash', 'MiniMax-M3.1-Flash')
        ) AS m(slot, model_id)
    LOOP
        -- versioned_owner_map_end
        IF v_owner = ANY (
            SELECT p || v_version FROM unnest(v_prefixes) AS p
        ) THEN
            RAISE EXCEPTION
                'Refusing versioned model owner id %, use the version-free slot %',
                v_owner, v_slot
                USING ERRCODE = 'check_violation';
        END IF;
    END LOOP;

    RETURN NEW;
END;
$fn$;

DROP TRIGGER IF EXISTS trg_reject_versioned_model_owner ON public.portfolios;
CREATE TRIGGER trg_reject_versioned_model_owner
    BEFORE INSERT OR UPDATE OF owner_id ON public.portfolios
    FOR EACH ROW
    EXECUTE FUNCTION public.reject_versioned_model_owner();

NOTIFY pgrst, 'reload schema';

COMMIT;
