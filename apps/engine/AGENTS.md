# Engine Rules (`apps/engine/AGENTS.md`)

Domain landmines for `apps/engine/` and `packages/config/` (imports, RLS/grants, and tool parity are enforced by pytest).

- **Neutral baseline prompts**: Keep trading heuristics, ticker filters, and scripted tool sequences out of `CORE_ANALYSIS_SYSTEM_PROMPT`. Prompt evolution lives in `apps/engine/autoresearch/prompt_blocks.py` (`auto-go` / free proxy; Strata is retired).
- **Red-Line files**: Never edit `apps/engine/autoresearch/evaluator.py` or `apps/engine/local_autoresearch/single_prompt_ratchet.py` without explicit user approval.
- **Financial & calendar bounds**: Validate IV `>= 0`, spot `> 0`, option deltas, and HTTP `400`/`401`/`403`/`429`. Keep spot VIX separate from VIX futures ETFs. Use `MarketCalendar` (`America/New_York`, `09:15 ET` zero-lookahead cutoff).
- **Ledger & error safety**: Keep ledger writes idempotent (`ON CONFLICT`), enforce FIFO lot matching, block unintended shorts on exit `SELL`, and log tracebacks with `logger.exception("Context")` (never swallow exceptions).
- **Replica cache (`PGRST205`) & CI**: Streaming replication does not forward `NOTIFY pgrst, 'reload schema'`. After migrations on `/ship`, run `./docker/archive/deploy_secondary.sh cv-minipc@minipc` and probe `200 OK` on `https://benchify-archive-db.clvg.uk`. Piggyback scheduled jobs onto existing `.github/workflows/*.yml` with full `env:` secrets.
