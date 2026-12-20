# Live trade feed (Telegram / Discord)

Outbound per-trade notifications from the paper ledger. Read this when the ask is "show
trades as they happen", "post to Discord", "live signal feed", or any consumer that must
observe **every** trade rather than one lane's output.

## Verified shape of the ledger (probe before designing, it is cheap)

- One table holds every executed trade: `public.trades` — `id`, `portfolio_id`, `ticker`,
  `signal` (`BUY`/`SELL`/`SHORT`/`COVER`), `quantity`, `price`, `total_cost`, `executed_at`
  (`timestamptz`, UTC), `decision_id`, `reasoning`, `realized_pnl`, `realized_pnl_pct`,
  `alpaca_*`. There is **no** `reason` column; projecting one is a PostgREST 400.
- Identity is `portfolios.owner_id` (unique text, no `user_id` anywhere on the table). All
  portfolios in the box belong to one owner today, which is why an *exclusion* filter is
  correct at this stage and an allowlist would need maintenance.
- Insert sites (grep `table("trades")` and `execute_portfolio_trade` before claiming a list):
  - RPC `execute_portfolio_trade` — `Portfolio.execute_trade`, and direct calls in
    `execution/max_pain.py`, `trading/intraday_portfolio.py`, `execution/daily_session_ledger.py`.
  - Raw inserts in `execution/sector_trading.py` and `execution/stock_picks_trading.py`.
  No single Python choke point exists, and the next lane will add another.
- User recipe bots are **not** in this table: their ledger is `strategy_recipes.state` JSON
  (`paper_trades`); `recipe_alerts_inbox` is the in-app alert path. A trigger on `trades`
  therefore excludes other people's public bots for free.
- Volume: ~460 trades/month, 20–80 per session day, most inside the 09:31 and 15:57 ET ticks.
  A per-trade message design must coalesce or it floods the channel twice a day.

## Design that fits this repo

1. **Outbox table, filled by a trigger.** `trade_broadcasts` with `trade_id PK → trades(id)`,
   snapshot of `portfolio_id`/`owner_id`/`ticker`/`signal`/`quantity`/`price`/`realized_pnl`,
   and `status` / `attempts` / `next_attempt_at` / `sent_at` / `provider_message_id` / `error`.
   `AFTER INSERT ON trades` inserts `pending` for in-scope owners; the PK makes a retried RPC
   unable to queue twice. Scope = inline exclusion array (`test_model` + archived ids) with a
   parity test against `packages/config/models.json` — same rule as the leaderboard read model.
   Service-role only; no public read policy, and the HTTP payload never sits in `trades` itself.
2. **One relay, two transports.** `apps/engine/notifications/relay.py`: Telegram `sendMessage`
   and Discord webhook over plain `requests` (no new dependency), enabled by presence of the
   credential. Claim with a compare-and-set — `update(status='sending').eq(status,'pending')` —
   and read the outcome from the PATCH payload, so the daemon and a workflow can never both
   post the same trade. `429`/`5xx` reschedules with backoff and stores the provider error on
   the row; permanent failure is a stored status, never a dropped message.
3. **Two drains, one sender.** An always-on `trade-broadcast` compose service (`--loop`, ~10s
   tick) covers daemon-written trades; a one-shot `--drain` step after the trade step in the
   trading workflows covers GitHub-Actions-written trades without waiting for the next tick.
4. **Message shape.** Side, quantity, ticker, price, notional, realized PnL on exits, owner
   display name, link to `/portfolios/<id>`, and a truncated decision reason. Coalesce the legs
   one portfolio writes in the same drain into one card; keep separate portfolios separate.
   That is the reading of "message per trade" that survives a 6-leg basket × 4 portfolios.
5. **Config by presence:** `TELEGRAM_TRADE_BOT_TOKEN` + `TELEGRAM_TRADE_CHAT_ID`,
   `DISCORD_TRADE_WEBHOOK_URL`, in `apps/engine/.env` and the Actions secrets. The user adds
   credentials himself; the dump-`.env` gate blocks reading that file, and the agent should
   never echo a webhook URL — verify with `--dry-run` payloads, then one real send.

## Probing the ledger without touching `.env`

Run the engine's own client, never a hand-built URL:

```
cd <repo> && ./apps/engine/.venv/bin/python3 - <<'PY'
import sys; sys.path.insert(0, "apps/engine")
from core.db import get_supabase_client
sb = get_supabase_client()
rows = sb.table("trades").select("portfolio_id,signal,executed_at") \
    .gte("executed_at", "<iso>").limit(5000).execute().data
print(len(rows))
PY
```

Join owner ids from `portfolios` in the same script and print a `Counter` per day and per
owner — that gives volume, burst windows and which lanes are live, which is what the
coalescing and scope decisions turn on. Do not quote a per-day rate from one session.

## Verification order

Hermetic tests (trigger contract against a stubbed schema, message formatting, claim/retry,
no network, no sleeps) → `verify.sh --engine` → `--dry-run` over real pending rows and read
the rendered message → one live send to each channel → confirm the row's `provider_message_id`
and `sent_at` were written back, not just that the POST returned 200.
