# Verifying Base anchors and daily seals

The archive's on-chain layer is Base (Ethereum L2, `chainid 2105`), writing to a single anchor contract. Bitcoin OpenTimestamps is the second, slower proof on the same roots.

## Where the chain state lives

| table | grain | columns that answer "is it on chain" |
|---|---|---|
| `ledger_anchor_items` | one row per attested trade/decision | `trade_id`, `portfolio_id`, `content_key`, `kind`, `item_hash`, `tx_hash`, `block_number`, `anchor_lag_seconds`, `is_delayed` |
| `ledger_anchor_batches` | one row per submitted transaction | `payload_kind`, `status`, `tx_hash`, `block_number`, `item_count`, `batch_root`, `prev_batch_root`, `anchored_at`, `nonce` |
| `daily_ledger_seals` | one row per UTC session | `session_date`, `seal_kind` (`genesis`\|`daily`), `merkle_root`, `prev_seal_root`, `trade_count`, `attestation_count`, `base_tx_hash`, `base_block_number`, `btc_block_height`, `upgraded_at`, `anchor_address` |

There is no `created_at` on `ledger_anchor_batches` — use `anchored_at`. Items carry `created_at`.

## Probe: did today's trades reach the chain?

```bash
docker exec market-bench-archive-db psql -U postgres -d market_bench_archive -At -F'|' -c "
select distinct i.tx_hash, b.block_number, to_char(b.anchored_at,'HH24:MI:SS'),
       count(*) over (partition by i.tx_hash)
from ledger_anchor_items i
join portfolios p on p.id = i.portfolio_id
join ledger_anchor_batches b on b.tx_hash = i.tx_hash
where p.owner_id like '%sector%' and i.created_at > now() - interval '3 hours';"
```

Then verify each hash independently — never trust the table's own `status` alone:

```bash
curl -s -X POST https://mainnet.base.org -H 'content-type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"eth_getTransactionReceipt","params":["0x…"]}'
```

Read `status` (`0x1` = success), `blockNumber`, and compare against `eth_blockNumber` for depth. `to` is the anchor contract (`0x3542c9d8a0516d809caa4c1cdcf2dcd6c96623c7` for the genesis-era deployment); a `to` that differs means a redeployed anchor and a different contract to check.

## Seal timing

`anchoring/anchor_loop.py` is created by `trading/runner.py` at daemon start (one task per live-trader process) and seals after 16:15 ET:

- the loop anchors batches every `ANCHOR_INTERVAL_SECONDS` (20 s) from the outbox;
- the daily seal for session `YYYY-MM-DD` runs once the ET clock passes 16:15, so a session's seal appears hours after its fills;
- an OTS upgrade pass attaches the Bitcoin proof later (`btc_block_height`, `upgraded_at`).

Consequences to state plainly rather than diagnose as faults:

- Trades entered at the open show as `confirmed` batch items long before any `daily_ledger_seals` row for that date exists.
- Because the loop is inside the live-trader container, a container that is down at 16:15 ET delays the daily seal until it is back; per-trade anchoring resumes on start.
- `seal_kind='genesis'` is a one-off seeded root covering the pre-seal history (`trade_count` in the thousands), not a daily session.

## Reporting shape

Give the counts and the hashes, then the chain result per hash, then the seal state with its expected time. "Anchored but no daily seal yet (writes after 16:15 ET)" is a complete, correct answer — do not call it missing.
