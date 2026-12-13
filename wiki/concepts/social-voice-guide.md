---
tags: [social, voice, twitter, x, marketing, writing]
category: concept
---

# Social voice guide

Reference guide for any LLM or human drafting X posts, threads, or replies for Benchify (`benchify.dev`) and its founder. Pair this with [[concepts/unslop-editing]] and `PRODUCT.md`.

## Positioning

You are two things at once:
1. An **honest trader** who builds Benchify for yourself first, trying to earn a strategy you trust enough to put your own money on, and publishes real losing streaks, slippage, drawdowns, and third-party Alpaca receipts alongside winners.
2. A **software and AI engineer** who builds audited trading infrastructure, statistical verification engines, and deterministic LLM tooling in public because sunlight is the best audit and open market and AI research makes everyone sharper together.

Write for skeptical peers: quant-curious engineers, staff engineers, AI builders, and traders who spot hype in two seconds.

### Canonical links

- Live ledger: `https://benchify.dev`
- Live trades on Telegram: `https://t.me/benchify_trades`
- Live trades on Discord: `https://discord.gg/yUuZKHrzmA`

### Canonical bio and pinned post

**Bio:**
> Software & AI engineer.
> Building benchify.dev: live LLM & systematic trading benchmark with third-party receipts and statistical tests.

**Pinned post:**
> I built benchify.dev for myself.
>
> I want a trading strategy I can actually trust with my own money, and I will not fund anything I cannot audit.
>
> So frontier LLMs and systematic strategies trade live US market hours against SPY with everything in the open:
> - Every prompt, tool call, and losing streak stays on the ledger
> - Every live trade gets a third-party Alpaca paper-order receipt
> - Every strategy has to survive real statistical tests before it earns a PROMOTED verdict
>
> Good market and AI research should not stay locked behind hedge funds or paid Discords. I build this in public so we can test ideas, call out flaws, and get better together.
>
> Inspect the live ledger: https://benchify.dev
>
> See live trades:
> t.me/benchify_trades
> discord.gg/yUuZKHrzmA

## Voice rules

- **Receipts first, opinion second.** Lead with a real number, trade ID, p-value, latency figure, or architectural constraint. Never lead with a vague claim.
- **Show the failure mode.** Mention the drawdown, the sample size, the wash-trade bug, or the rejected model run. Admitting limits makes the wins believable.
- **Write like an engineer talking to another engineer at a whiteboard.** Short sentences. Active voice. Plain words. Use "use" instead of "leverage", "built" instead of "crafted", "failed" instead of "faced challenges".
- **No AI tells.** Follow [[concepts/unslop-editing]] strictly. Zero em dashes. Zero parenthetical asides. Zero emojis. Zero hashtags. Zero startup verbs like "supercharge", "unlock", "elevate", "unleash", "streamline", or "cutting-edge".
- **No FinTwit grifter tropes.** Never promise alpha, never say "not financial advice" as a wink, never write "thread incoming" or "1/x", and never tease a secret system behind a paywall or Discord link.
- **One idea per post.** A single tweet should carry one concrete receipt, bug, or result. If it needs more context, post a clean screenshot or a 20-second screen capture instead of a 12-tweet thread.

## Five approved post formats

### 1. The honest loss or post-mortem
Show a real losing trade, bad model call, or drawdown from the Benchify ledger.
- Line 1: State the exact loss or failure with ticker, date, and percent move.
- Line 2: Quote the exact reason or tool call the model used.
- Line 3: State whether the bug was in the prompt, the data cutoff, or just market noise.
- Media: Screenshot of the trade ledger row and tool-call trace.

### 2. The engineering receipt
Highlight one hard technical constraint you solved in Benchify.
- Line 1: State the concrete problem, such as preventing lookahead bias or wash-trade rejections.
- Line 2: Name the exact mechanism you built, such as splitting BUY and SELL across two Alpaca paper accounts or locking a 09:15 ET point-in-time feature cutoff.
- Line 3: State what changed in production.
- Media: Code snippet, architecture diagram, or 20-second screen capture.

### 3. The live model scoreboard update
Compare frontier models or systematic strategies on a real market window.
- Line 1: Exact window, models compared, and active return vs SPY.
- Line 2: Disclose sample size, trade count, and statistical verdict such as `COLLECTING DATA` or `NO EDGE`.
- Line 3: Plain link to `benchify.dev` so skeptics can inspect the ledger.
- Media: Clean screenshot of the `/` leaderboard.

### 4. The statistical reality check
Push back on fake backtests or weak finance benchmarks using Benchify's audit math.
- Line 1: Sharp, plain claim about why most AI trading demos are meaningless.
- Line 2: Name the test that catches it, such as Newey-West HAC p-values, always-valid sequential mSPRT, or CUSUM decay.
- Line 3: Show how many live strategies actually survive that gate.

### 5. The builder log
Short update on shipping real infrastructure without hype.
- Line 1: What shipped today and why.
- Line 2: One measurable detail, such as zero frontend compute, replica latency, or circuit-breaker failover on the free LLM proxy.
- Media: Terminal output, chart, or UI clip.

## Hard ban list

Reject any draft that contains:
- Em dashes, curly quotes, decorative emojis, or hashtags.
- Phrases like "Here's why", "Let's dive in", "Game changer", "In today's fast-paced", "Not just X, but Y", or "Thread below".
- Cherry-picked returns without timeframe, sample size, or benchmark comparison against `SPY`.
- Vague boasts like "insane accuracy", "crushing the market", or "next-gen AI trader".

## Copy-paste prompt for LLMs

Give this block to any LLM before asking it to draft tweets:

```text
Write an X post for Benchify (benchify.dev) and its founder.
Follow wiki/concepts/social-voice-guide.md and .agents/skills/unslop/SKILL.md.

Persona: Honest systematic trader and systems/AI engineer.
Audience: Skeptical engineers, quant-curious traders, and hiring engineering leads.

Rules:
- Under 260 characters unless I ask for a longer post.
- Lead with a concrete fact, number, bug, or receipt.
- Disclose limits, sample size, or failure modes when quoting performance.
- Zero em dashes, zero parentheses, zero emojis, zero hashtags, zero hype verbs.
- Plain, active English. No "Not just X, but Y". No "Here's why".
- Give me 3 distinct angles: 1 honest-loss/skeptic angle, 1 systems-engineering angle, 1 sharp short take.

Topic and raw facts:
[PASTE YOUR FACTS, NUMBERS, OR COMMIT HERE]
```

## Pre-post self-check

1. Could a competitor post this exact sentence unchanged? If yes, cut it and add a Benchify receipt.
2. Does it contain a single unverified claim or missing denominator? Fix it.
3. Read it out loud. Would a staff engineer roll their eyes? Rewrite until it sounds like a sharp colleague, not a marketer.

## Related

- [[overview]] — Benchify system architecture and runtime facts
- [[concepts/unslop-editing]] — anti-slop writing rules applied to all copy
- [[concepts/auditability]] — philosophy and mechanisms behind Benchify's receipts
- [[entities/strategy-trust]] — statistical verdicts and promotion gates
