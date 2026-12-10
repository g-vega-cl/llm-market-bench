# Spec: Benchify Telegram-manual X marketing v1

## Objective
Generate DB-grounded, URL-free `@benchify_dev` tweet copy and 1200x675 Matcha & Cedar PNG receipt cards for 3 scheduled events and deliver them to private Telegram for manual review and posting.

## Simplest Acceptable Version
Read live rows from `daily_predictions`, `get_leaderboard_page`, and `prompt_experiments` via PostgREST, render unslopped tweet copy + a Pillow PNG card, and send both to private Telegram (`sendPhoto` + `sendMessage`). Wire non-blocking steps into `daily-predictor.yml` and `autoresearch.yml`.

## Non-goals
- No automated X posting or X API client (v2).
- No `marketing_x_outbox` DB migration or MiniPC daemon (v2).
- No automated replies, DMs, or X Ads API calls.

## Prior art (QMD)
- `wiki/concepts/trade-broadcast-feed.md` (Telegram transport security, never leak token URLs).
- `wiki/concepts/daily-postmortem-taxonomy.md` (`daily_predictions` postmortem columns).
- `wiki/concepts/env-vars-for-secrets-only.md` (env vars for secrets only).

## Acceptance Criteria
- WHEN `--event daily_premarket` runs on a US trading day (`is_us_trading_day`), THE SYSTEM SHALL query `daily_predictions` for SPY/TLT, render a 1200x675 PNG card + URL-free copy (`<= 280` chars, zero em dashes/emojis), and send both to Telegram (or local `--dry-run --out-dir`).
- WHEN `--event daily_postclose` runs, THE SYSTEM SHALL include realized SPY/TLT move, model hits/misses, and `postmortem_category`/`postmortem_lesson` when present, failing closed (skip, exit 0) if no evaluated rows exist for `target_date`.
- WHEN `--event weekly_digest` runs, THE SYSTEM SHALL read `get_leaderboard_page` (30d active rows) + latest `prompt_experiments` row and render weekly movers + prompt diff.
- WHEN `TELEGRAM_OPERATOR_BOT_TOKEN` or `TELEGRAM_OPERATOR_CHAT_ID` is unset in CI, THE SYSTEM SHALL log a clean skip and exit 0 so trading workflows stay green.
- WHEN `daily_premarket`/`daily_postclose` targets a non-trading day, THE SYSTEM SHALL skip cleanly.

## Permitted Paths
- `specs/marketing-bot/SPEC.md`, `specs/marketing-bot/marketing-agent-brain.md`
- `apps/engine/marketing/*.py` (vertical slice + colocated `test_*.py`)
- Approved Red-Line: `apps/engine/requirements.txt` (`Pillow`), `.github/workflows/daily-predictor.yml`, `.github/workflows/autoresearch.yml`

## Forbidden Red-Line Paths
- `db/migrations/*`, `apps/engine/autoresearch/evaluator.py`, `apps/engine/local_autoresearch/single_prompt_ratchet.py`, hook/gate scripts

## Verification Commands
- `cd apps/engine && ./.venv/bin/python3 -m pytest marketing/ -q`
- `./apps/engine/.venv/bin/ruff check apps/engine/marketing/ && ./apps/engine/.venv/bin/ruff format --check apps/engine/marketing/`
