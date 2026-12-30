# Roadmap

A living document of features and improvements in progress or planned for the platform.

---

## ⚡ Horizon 1: Immediate Focus (Now)

### Infrastructure & Operations (needs a human)

Full detail and commands in [[entities/open-operations-followups]].

- [x] - **Starter recipes never seed at worker startup** — `seed_starter_recipes` raised `TypeError: BaseSelectRequestBuilder.order() got an unexpected keyword argument 'ascending'` (`apps/engine/recipes/starter_templates.py:39`), so every `market-bench-recipe-worker` restart logged `Failed seeding starter recipes during worker startup; continuing loop` and continued without the templates. Fixed 2026-12-10 in `fix/watch-predicates`: the call is `.order("name", desc=False)` (postgrest 2.27.3's signature) and `recipes/test_starter_templates.py` now seeds through a strict fake whose `order()` carries that signature — the old `MagicMock` chain accepted any keyword, which is why seven tests passed over the bug. This was **not** the cause of the 2026-12-09 picks-close `NO_MIRROR` exits.
- [ ] - **Rotate the second value from the leaked note** — the sudo password half is done (reset, verified, confirmed distinct); the other value from that note still needs replacing and storing in a password manager.
- [ ] - **Decide the fate of `/strata/` (DEPRECATED)** — Strata is deprecated; remove the dead `172.17.0.1:8080` route in a dedicated `docker/archive/` pass.
- [ ] - **Close the Strata gap in failover (DEPRECATED)** — Strata is deprecated; drop `STRATA_BASE_URL` from secondary compose services in a dedicated `docker/archive/` pass.

### Agent Harness & Docs

- [ ] - External reference: [The Big Five (OCEAN) framework for catching silent drift in agents](https://x.com/GoogleCloudTech/status/2131144509123678676) (Google Cloud Tech, 2026-12-12 12:26:34 America/Toronto) — a Google Cloud guide by Amanda Fitch for detecting silent model/guardrail drift by scoring agents daily on the Big Five (OCEAN) behavioral framework.
- [ ] - **Refactor `AGENTS.md` — it is at its size cap.** The root file is 5,787 of a 5,800-byte limit (`apps/engine/tests/test_agentic_context_layout.py`), so a new invariant no longer fits: the `Config, Not Env` rule lives only in [[concepts/env-vars-for-secrets-only]]. Move the detailed tables into `.agents/rules/` and leave one-line pointers behind, then add the rule to the root list.

### Autoresearch & Prompt Evolution (Local Loop)

- [x] - Set up a local auto researcher with Qwen, Strata, and Jev. Evaluated across 10-batch (300 iterations) tournament on 2-year multi-regime dataset (507 days, 106 weeks). Revealed that unconstrained open-to-close daily direction caps at ~52% due to random walk noise and selectivity subsidy trap. Post-mortem documented at [[concepts/daily-directional-predictability-limits]].
- [ ] - Benchify: something I can autoresearch daily?
      Maybe 4h candles and statistics with news context? Maybe the news can be summarized from the newsletters and that can also be autoresearched optimized
- [ ] - **Inject Quantitative Microstructure Features**: Ingest dealer options gamma positioning (GEX flip levels), morning NYSE Tick cumulative volume delta, and pre-open auction imbalances into the feature cache to provide genuine quantitative state-space beyond raw EOD bars.

### Website Overhaul & UI/UX (PostHog / Voxel)

- [ ] - My site looks just like every other LLM-made site. Let's improve it.
- [ ] - Benchify: this but somehow voxel for Benchify? - procedural generation? [Swimmable underwater world in one 97 KB HTML file](https://www.reddit.com/r/ClaudeAI/comments/1xw376f/i_built_a_swimmable_underwater_world_in_one_97_kb/) — can we ship a single-file procedural voxel world as an explorable market backdrop?
- [x] - Benchify: use unlightouse to audit our whole site and fix.
 - Do consistently, last time Done 2026/11/06
- [ ] - Benchify: consider adding a small leaderboard module to the homepage as social proof (the data already exists at /leaderboard).
- [ ] - Benchify: **run the new feature path every time we build a new feature** — Playwright in a real browser walks the changed feature's flow before it ships, fails the change if any step breaks (assertions + zero console/network errors), screenshot/trace attached as evidence.

### Marketing & Building in Public

- [x] - Benchify: complete P0 launch-readiness blockers for `benchify.dev` (legal pages, SEO/share metadata, disclaimer, activation event, deploy verification).
- [ ] - Benchify: work through the remaining P1–P3 launch-readiness items in [LAUNCH_READINESS.md](./LAUNCH_READINESS.md) before the public push.
- [ ] - Benchify: start building in public. Maybe videos maybe blogs anything but start saying the things you think about that loud critique YouTube videos critique other creators or say something good about them too. Audit audit audit
- [ ] - Benchify: publish your plan for marketing and results. Make it PostHog focused
- [ ] - Benchify; can you beat the agent game
  - [ ] - Benchify: challenge people to predict daily weekly etc to produce sectors to predict etc better than you and if they consistently win give them money and they get half and you get half or you can just like a little fee and to get something etc

---

## 🚀 Horizon 2: Near-Term Expansion (Next)

### Autoresearch Scaling & Local Models

- [x] - in finance is better to be 100% confident and right in one prediction that usually confident and right on many predictions/What's the best way to set up an autoresearcher about this?
- [x] - So allow hold? improve the confidence number?

### Portfolio & Market Execution

- [ ] - **Schedule `audit-portfolios`** — `audit/portfolio_auditor.py` has no scheduled caller in the repo (CLI only; the newest `system_audits` anomaly row is 2026-10-23), so its `UNLIQUIDATED_WEEKLY_SECTOR_POSITION` check — the one that would have flagged the 2026-11-27 half-day strand four days before it corrupted the /portfolios 7D chip — never runs. Wire it to a weekday cron that leads with `AUDIT FAILED — n` and exits non-zero, and make the weekly-sector check alert or heal rather than only flag.
- [ ] - **Market-Closed Activities** - Define valuable tasks for agents when markets are closed (research, backtesting, memory consolidation)
 - This is kindof part of the pivot I'm looking to do, maybe a different category?

### Database & Performance Polish

- [ ] - **Backfill the remaining pre-split receipts** — 218 of 718 `order_attestations` rows (2026-11-20 … 2026-12-04) still have `venue_account` NULL. The column had no writer before the two-account split; today's reconciler passes repainted exactly 500 of them, and the 218 left over are the ones outside its 500-order fetch window — the same cap recorded in [specs/receipt-truth-gaps/RESEARCH.md](./specs/receipt-truth-gaps/RESEARCH.md) Finding 1. Fix either way: paginate the venue fetch, or one `UPDATE ... WHERE venue_account IS NULL AND submitted_at < '2026-12-05'` to `PA3MSJD9LU7W`. The acceptance query in [specs/receipt-two-accounts/SPEC.md](./specs/receipt-two-accounts/SPEC.md) is scoped to `submitted_at > :deploy_at`, so it does not depend on this.
- [ ] - **Attestation truth gaps** — the venue refresh truncates at 500 orders / 100 activities, and 443 one-share receipts have no ledger row to point at. Research and proposed fixes in [specs/receipt-truth-gaps/RESEARCH.md](./specs/receipt-truth-gaps/RESEARCH.md).
- [ ] **Premium Semantic Memory Search (Approach 3)** - Implement server-side vector embedding (`text-embedding-004`) + `match_memories` pgvector RPC for thematic conceptual discovery ("rate cuts" -> "dovish Fed"). Caveat: Requires runtime LLM embedding API call per search query; reserve as a premium/pro tier capability.
- [ ] - Benchify: move all newsletters to dedicated email
- [ ] - Benchify: scrape news from all time (historical backfill).
- [x] - Benchify: research every stock/sector mentioned in newsletters individually and decide if it would be worth investing in it. Save all these research reports in a DB where users could "look up all information about X company"

---

## 🔬 Horizon 3: Quantitative & Alternative Alpha (Medium-Term)

### Quantitative Models & Statistical Alpha

- [ ] - **Deflated Sharpe (DSR) + PBO on the leaderboard** — publish multiple-testing-adjusted stats beside raw Sharpe (Bailey–López de Prado), because a leaderboard of N prompt variants is a selection problem whether or not we admit it. DSR is computable today: observed Sharpe + `T` from `portfolio_performance` daily `total_equity`, trials `N` from `prompt_experiments` (`variant_tag` lineage, `status` kept/discarded/crashed). PBO (CSCV) needs a T×N aligned return matrix that live portfolios don't persist — compute offline from the local ratchet/walk-forward tournament (`apps/engine/local_autoresearch/quant_analytics.py`, `significance_funnel.py`) and publish as a methodology page. Nothing in the repo computes either today; `significance_funnel.py` has one single-test binomial p-value.
- [ ] **Money Flow Model** - Make a model (based on financial papers) to track money flows.
- [ ] **Statistical Predictions** - Implement Monte Carlo simulations, Random Forest, and other ML-based prediction models
- [ ] - Look for statistical analysis for markets
- [ ] - Integrate [Kronos predictions](https://github.com/shiyu-coder/Kronos) as extra information fed to our LLMs (K-line foundation model output as an additional context block in the prompt).
- [x] - Benchify; a daily stock picker, which stocks will go up today? And pick 3 up and 3 down.
- [ ] - Benchify: train small model?

### Prediction Markets & Copy-Trading

- [ ] - Benchify: follow the winning traders on Polymarket / betting sites / other platforms and copy them — mirror the positions of consistently profitable traders instead of deriving every view ourselves (we already pull Polymarket data via `prediction_markets`, but only as a read-only context block).

### Focused Assets (Single Ticker / ETF)

- [ ] - Single company focused llm - Did this with LIN, but I don't think it's working as expected. REVISIT. - [ ] - Benchify: "hyperfocus on a mid size company? - [ ] - Benchify: just trade one ETF on one auto researcher. Maybe the Focus on a single company related to this?

### Government, Fiscal & Alternative Data

- [ ] - audit all government information you have and how you are using it.
- [ ] - Benchify: Toronto stock market

### Multimodal & Visual Market Prediction

---

## 🌐 Horizon 4: Product, Platform & Community (Long-Term)

### Community & Multi-Tenant Features

- [ ] - Benchify allow people to use their own models/keys/prompts and compete.
- [ ] - Benchify: per user log and reasons tracker. This ties to the LLM chat. Each user can track their own trades too and their reasoning.
- [ ] - I like the idea of a "finacial/trading" benchmark for agents.
- [ ] - Benchify: What about making a benchmark for day trading/investing?
- [ ] - Benchify: build your AI trading strategy online (algobuilder.com, switchmarkets.com?)
  - [ ] - Kind of like a visual Unsloth dashboard?

### Gamifying

- [ ] - Reward $10 to the best performers?
- [ ] - Benchify; can you beat the agent game
  - [ ] - Benchify: challenge people to predict daily weekly etc to produce sectors to predict etc better than you and if they consistently win give them money and they get half and you get half or you can just like a little fee and to get something etc

### Autonomous Agents & Meta-Intelligence

- [ ] - Benchify: start a "CEO" agent. With a self-loop
- [x] - Strata: 24/7 business fit researcher
- [ ] **A programming/business buddy?**
  - Clippy (I already have something similar ) but that suggests improvements to the app. Just brainstorming the concept

---

## 🎨 Horizon 5: Creative Labs & Experiments (Moonshots)

### Career & Interview Prep

- [ ] - **Download the Hello Interview corpus — behavioral first.** Articles: `hellointerview.com/learn/courses/behavioral` and `/learn/behavioral/...` (one markdown file per lesson, same shape as the greatfrontend fixtures), plus the *Hello Interview* YouTube channel's videos (`yt-dlp` audio → transcript). Ingest as `source=hellointerview` into the knowledge-db `documents` table so Jarvis can answer from it — behaviorals first, then system design and coding.

- [ ] - Duolingo but with crypto? Take an app that already exists but "crypto"
- [ ] - Other: build my own job applier/aggregator.
- [ ] - General: Make a "my style" coder that is AI-detection proof.
  - same with text
  - When writing, use an AI text detector as an evaluator and loop until the text passes as non-AI — generate, score, revise, repeat. Start with Pangram 4.2 (model card: https://www.pangram.com/research/model-card/pangram-4-2), which scores per segment as Human / AI-Assisted / AI-Generated and flags humanizer use, so the loop has a signal to target rather than a single pass/fail.
- [ ] - Benchify : fun idea. Every morning do some kind of praying to the market God's funny tiktok video showing your prediction and kind of begging to the gambling gods allow you to win some money.
- [ ] - Random: Toronto rank councilors and what they do and categorize them
- [ ] - Benchify: research pivot? Maybe stock prediction is way over my head. But maybe I can mix my other loves - policy, economics, socials in real life, supplements, games/strategy,  chemical engineering, anti nepotism, writing/cinema/art/books, history, gym, AI, etc...

---

