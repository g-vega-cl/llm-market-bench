# Choosing and arming an X (Twitter) data lane

Use when asked whether X research works, which X lane to arm, what it costs, or how to set one up.

## Prove the lane before promising it

- `--diagnose` is the authority. `x` must appear in `available_sources` and `x_backend` must be non-null. `bird_installed: true` on its own means nothing; `bird_authenticated` is the gate.
- `doctor` prints the per-source verdict plus the fix line for an unconfigured X lane. Quote its chain, not a guess.
- Never inspect `~/.config/last30days/.env` to check credentials. The host secret gate refuses env dumps, and a raw value does not prove the lane resolves anyway. Diagnose and doctor answer from the engine's own resolution.
- A question about a third-party tool is answered the same way: enumerate its channels (`agent-reach list`, `monid discover`) instead of inferring from the tag list in the skill metadata.
- When the user needs a live yes/no and no lane is armed, a $0 endpoint is the cheapest proof: `monid run -p sft -e /free/x/search` returns real posts at no charge.

## Backends: what each needs, costs, and exposes

Auto chain order unless pinned: `bird -> xai -> xurl -> xquik -> grok -> xapi`. The chain takes the first that is configured, so an unconfigured head costs one failed attempt per run.

| Backend | Requires | Cost | Exposure |
|---|---|---|---|
| `bird` | `AUTH_TOKEN` + `CT0` from a logged-in browser session, or setup browser-cookie consent | $0 | Burns a real account session; ToS violation; ban risk |
| `xapi` | `X_BEARER_TOKEN` (app-only) | ~$0.005 per post read, 3M reads/mo cap | Compliant; needs a developer account |
| `xai` | `XAI_API_KEY` | $5/1k posts fetched + token rates | No X login; needs only an xAI account |
| `xurl` | `xurl` CLI installed and OAuth-authenticated | X API plan rates | Compliant; user-run OAuth |
| `xquik` | `XQUIK_API_KEY` | Vendor rate | Third-party holds the exposure |
| `grok` | Signed-in `grok` CLI | $0 relative to X | Opt-in only; never auto-selected |

Pin with `LAST30DAYS_X_BACKEND=<backend>` when a lane is chosen deliberately. A pin disables failover, which is the point: it stops every report paying for a dead head of the chain. Pin the model with `XAI_MODEL_PIN` or `LAST30DAYS_X_MODEL`; default is `grok-4.20-0309-non-reasoning`.

## Estimating an xai report before spending

The engine makes one `x_search` call per report and asks for 8-12 posts on `--quick`, 20-30 default, 40-60 on `--deep` (`DEPTH_CONFIG`). xAI bills the tool at $5 per 1k posts **fetched**, counted per fetch and not de-duplicated, and grok typically fetches more than it returns. Budget roughly $0.05-0.10 for `--quick` and $0.15-0.30 default, then read the actual usage from the response's `server_side_tool_usage_details.x_posts_fetched` rather than trusting the estimate. State the estimate and the driver before running a paid lane.

## Account-free lanes, ranked by cost per post

Use when the user has no X account, a suspended one, or wants X as supporting evidence only.

- `monid` sft `/free/x/search` - $0. Google's index of X, max 10 posts, shared 200/day X cap, no `since:`/`lang:`, not newest-first. Good for discovery, thin for recency claims.
- `monid` crawl4ai `/x/user-tweets` - $0.00013/call.
- `monid` apify `/apidojo/tweet-scraper` - $0.00038/result; keyword search.
- `monid` scrapecreators `/twitter/search-posts` - $0.00188/call.
- Official X API - $0.005/post read.

Check before running: `monid discover -q "twitter posts" -t free` lists free tiers, `monid inspect -p <provider> -e <endpoint>` gives the body schema and the price. Verify prices at run time; these move.

## Suspension rule

Never arm a replacement or secondary account's `AUTH_TOKEN`/`CT0` after a suspension. X's authenticity policy treats creating a new account, repurposing an existing one, and having someone else operate one as ban evasion, and reserves the right to suspend any other account it believes the same holder runs; the banned account's cookies are dead anyway. Offer the account-free lanes above, plus an appeal through help.x.com.
