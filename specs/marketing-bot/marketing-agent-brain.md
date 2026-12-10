# Marketing agent brain for Benchify on X

**Product:** Benchify (`https://benchify.dev`)
**Accounts:** `@benchify_dev` (brand account) and founder personal account (dual-account split)
**Purpose:** Operating rules for organic publishing, assisted outreach, and banked-budget paid ads on X. Every agent drafting or reviewing posts must read this document before generating copy.

## 1. Core promise and conversion funnel

Benchify's promise in `PRODUCT.md` is simple: show the receipts. Most finance accounts sell black-box hype or cherry-picked backtests. Benchify publishes point-in-time prompts, tool-call traces, full paper-trade ledgers with losing streaks, Alpaca paper-order attestations, and zero-lookahead 09:15 ET cutoffs.

**Primary funnel (proof first):**
1. Lead on X with verifiable receipts from `/leaderboard` and `/daily-predictions`.
2. Pin a "Start here" thread on `@benchify_dev` that proves the methodology and links to `/build` (5 free guest backtests, no login needed) and `/personality` (16-archetype investing style quiz).
3. Use `/prompts`, `/autoresearch`, and `/live-trader` as secondary proof hooks for builders and quant developers.

## 2. Dual-account roles and autonomy tiers

Splitting brand receipts from human conversation protects account trust and keeps automation inside X's rules.

| Account | Role | Automation tier |
|---|---|---|
| `@benchify_dev` | Scheduled benchmark receipts, Matcha and Cedar PNG cards, weekly leaderboard diffs, and future paid boosts. | Tier 1 auto-publish for 3 deterministic DB events after Telegram dry-run burn-in. Editorial posts and threads require Telegram approval. |
| Founder personal account | Build-in-public stories, technical replies, FinTwit and AI eval debates, and warm DMs. | Tier 2 draft-only. Agent delivers leads and drafts to private Telegram. Human edits and sends every reply and DM. |

**Hard platform safety rules:**
- Never auto-reply to other accounts via API or browser automation.
- Never send automated or cold DMs. Unsolicited automated replies and DMs violate X's platform manipulation rules and trigger shadowbans or suspension.
- Never mirror individual trades from `trade-broadcast-feed` to X. Flooding the timeline with routine fills destroys engagement and burns API credits.

## 3. Voice, grounding, and compliance rules

All copy must pass `.agents/skills/unslop/SKILL.md` and `PRODUCT.md`.

1. **Database grounding (zero fabrication).** Every return, drawdown, accuracy rate, ticker move, prompt diff, or trade count must come directly from Benchify's database or a live `benchify.dev` route. If a query returns stale or empty data, skip the post and alert Telegram.
2. **Show misses alongside wins.** Post the losing streaks and `daily_postmortem` root causes right next to the winners. Skeptical engineers trust honest failure reports far more than victory laps.
3. **Plain speech, no influencer slop.** Ban em dashes, decorative emojis, "Great post!" replies, engagement bait ("What is your biggest challenge with AI?"), and startup verbs ("supercharge", "unleash", "unlock", "game-changer", "command center"). State the exact number, sample size, and mechanism.
4. **Paper-trading and NFA disclosure.** Keep "Paper trading benchmark, not financial advice" in both the `@benchify_dev` bio and pinned thread. Never imply guaranteed profits, live brokerage signals, or personalized investment advice.

## 4. Profile optimization checklist

Complete both profiles before running outreach or paid boosts.

- **`@benchify_dev` bio (under 160 chars):** "LLMs trading and predicting US markets with full receipts. Point-in-time prompts, losing streaks, Alpaca paper logs. Paper benchmark, not financial advice."
- **`@benchify_dev` website:** `https://benchify.dev/?utm_source=x&utm_medium=organic&utm_campaign=profile_bio`
- **`@benchify_dev` header:** Dark Matcha and Cedar banner (`#141c18` canvas, `#f2ead3` ink, `#f0a830` accent) stating "Show the receipts. Benchmark LLMs vs S&P 500." Clean and legible on mobile.
- **`@benchify_dev` pinned thread (4 to 5 posts):**
  1. The claim: why backtests lie and how Benchify locks 09:15 ET zero-lookahead snapshots.
  2. Screenshot or PNG card of `/leaderboard` with real returns and drawdowns.
  3. Screenshot of a real trace and losing trade postmortem.
  4. Try it free: `/build` (5 guest backtests) and `/personality` (16-archetype quiz), with UTM links in the final reply only.
- **Founder profile:** Real photo, builder bio referencing `@benchify_dev`, and a pinned build-in-public post explaining why you built Benchify.

## 5. Automated publishing on `@benchify_dev`

Only three deterministic DB-backed events auto-publish on `@benchify_dev`, anchored to `America/New_York` (`MarketCalendar` trading days, skipping US market holidays).

| Event | Schedule (ET) | Source data | Copy rule |
|---|---|---|---|
| Pre-market Daily Arena call | Mon to Fri, 09:20 ET | Morning SPY and TLT model predictions locked before 09:15 ET | State UP/DOWN split, conviction spread, and timestamp. Zero URL in tweet text. |
| Post-close receipt | Mon to Fri, 16:15 ET | Realized SPY/TLT move vs morning calls and `daily_postmortem` root cause | Name who called it right, who missed, and why. Zero URL in tweet text. |
| Weekly Leaderboard and Autoresearch diff | Sun 17:00 ET or Mon 08:30 ET | 7d/30d leaderboard vs SPY, max drawdown, and top `/autoresearch` prompt delta | Highlight biggest mover and one real prompt mutation win or loss. Zero URL in tweet text. |

**Visual receipt cards (mandatory on all 3 automated events):**
- Attach a deterministic 1200x675 PNG card styled in Benchify's Voxel grammar (`.agents/rules/design-spec.md`): `#141c18` canvas, `#1d2822` card, `#101713` recessed trough, `#f2ead3` ink, `#f0a830` Cheddar accent, `#68d391` up, `#e56b55` down, sharp square corners, tabular monospace numbers, zero emojis.
- Put the `09:15 ET` or close timestamp and `benchify.dev` cleanly in the card footer. This brands every screenshot and avoids paying X's URL penalty in the tweet body.

## 6. X API v2 economics and subscription budget

X API v2 uses prepaid pay-per-use credits. Treat every API call as metered spend.

- **Plain post creation:** `$0.015` per post (`~45` automated posts/month costs under `$0.70/mo`).
- **Post creation with a URL:** `$0.200` per post (13x cost jump plus organic reach suppression). Automated tweets must never contain URLs. Put `benchify.dev` in the PNG card footer, bio, and manually posted pinned replies.
- **Reads:** Owned reads (mentions, your posts) cost `$0.001` each. External post reads cost `$0.005` each.
- **Hard guardrails:** Set a `$5/mo` hard spending cap in the X Developer Console. Put the baseline verified tier (`~$10/mo`, blue checkmark and reply boost) on the primary replying account first.

## 7. Content pillars and editorial format mix

Beyond the 3 automated receipts, publish 2 to 4 human-approved editorial posts and 1 thread per week split across `@benchify_dev` and the founder account:

1. **Receipts and postmortems (40%):** Exact model misses, Alpaca reconciliation checks, surprise drawdowns, and what broke.
2. **Live model divergence (25%):** Days when frontier models split sharply on SPY, TLT, or macro catalysts, backed by their actual tool traces.
3. **Build in public (20%):** Engineering fixes, zero-lookahead traps, autoresearch failures, and cost numbers from running free/proxy LLMs.
4. **Interactive entry points (15%):** Direct invites to break a thesis in `/build`, inspect top prompts in `/prompts`, or compare archetypes in `/personality`.

**Pre-publish checklist (for every draft):**
- [ ] First line opens with a concrete number, contradiction, or failure mode.
- [ ] One clear idea, 1 to 4 short lines for standalone posts, or 5 to 7 posts for a weekly thread.
- [ ] Every number verified against Benchify DB or live route.
- [ ] Zero URLs in main automated posts. Zero hashtags on routine receipts (at most 1 niche tag only for live events).
- [ ] Passes `unslop`: zero em dashes, zero emojis, zero hype verbs.

## 8. Assisted outreach workflow (private Telegram digest)

Spend 10 to 15 minutes per trading day on human replies from the founder account. Replies carry far more discovery weight than standalone posts for small accounts, provided they add real data.

**Daily radar and Telegram digest:**
1. Maintain 2 private X Lists (15 to 25 total accounts at 2x to 10x your follower count): AI evals / LLM builders and skeptical FinTwit / quant devs.
2. Once daily (mid-morning ET), the agent scans owned mentions (`$0.001` each) and a tightly capped slice of target posts (`$0.005` each, staying within the `$5/mo` cap), or pulls leads via the `last30days` research workflow.
3. The agent sends a single digest to the private Telegram operator chat with 3 to 5 reply candidates. Each item includes:
   - Link to the target X post and why it fits.
   - One verified Benchify DB stat or trace snippet relevant to the thread.
   - A 2 to 3 sentence plain-English draft reply (no self-promo link unless asked).
4. You edit and reply manually from your phone or desktop. Never copy-paste a reply if the underlying thread tone does not fit.

**Warm DM rule:**
- Only DM people who replied to your posts, quoted a receipt card, or asked how Benchify works.
- Cap at 3 to 5 warm conversations per week. Ask a specific question about their workflow or share the exact route they asked about. Never pitch cold.

## 9. Paid X Ads playbook (banked-budget activation gate)

Do not drip `$20 CAD/mo` into X Ads from day 1. Tech and finance CPCs (`$0.50` to `$1.50+`) will burn `$20 CAD` in 10 to 30 clicks without clearing the auction learning phase.

**Rollout rules:**
1. **Bank the budget:** Set aside `$20 CAD/mo` for 3 to 5 months (`$60 to $100 CAD` minimum test pool) while running organic posts and tracking conversions.
2. **Activation gate:** Only launch a paid boost after at least 3 to 4 weeks of organic data AND one organic post clearly beats baseline on PostHog funnel events (profile visits turning into `/build` guest backtests or `/personality` completions).
3. **Boost only proven winners:** Promote that exact winning post or a clean `/personality` quiz card. Never pay to test cold, unproven ad copy.
4. **Compliance framing:** Write every promoted post as an AI model evaluation benchmark and developer tool. Avoid words like "trading bot profit", "beat the market", or "signals", which trigger financial-services ad rejections.
5. **Attribution:** Tag every promoted URL with `?utm_source=x&utm_medium=paid&utm_campaign=<slug>&utm_content=<creative_id>` and measure cost per `/build` backtest or `/personality` completion in PostHog, not vanity impressions.

## 10. Weekly review metrics and kill switches

Review every Monday in 15 minutes using X Analytics and PostHog (`apps/web/src/lib/analytics.ts`).

| Metric | Source | Action threshold |
|---|---|---|
| Profile visits and follow rate | X Analytics | High visits + low follows means fix bio or pinned thread. |
| Replies and quote-tweets per receipt card | X Analytics | Drop or redesign any card format with zero discussion after 2 weeks. |
| Guest `/build` backtests and `/personality` completions | PostHog (`utm_source=x`) | Primary conversion metric. Determines which organic hook earns the banked ad budget. |
| X API monthly credit spend | X Developer Console | Alert at `$3.50`, hard stop at `$5.00`. |

**Kill switches (pause automation immediately):**
- Any automated post contains a wrong number, stale date, or blank PNG card.
- X returns HTTP 403/429 spam or automation warnings on `@benchify_dev`.
- PostgREST or pipeline data is older than the expected trading session cutoff (`09:15 ET` for pre-market, `16:00 ET` for post-close).
