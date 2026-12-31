---
name: grill-me
description: Relentless pre-coding alignment interview. Invoke with /grill-me.
disable-model-invocation: true
---

# Grill me

Run a fact-first alignment interview until every branch of the design tree is settled. Load `.agents/skills/requirements-grilling/SKILL.md` (and its `references/probing-a-running-product.md` for live-product claims) before Round 1.

## Rules

- Explore code and live data before asking anything answerable from the repo or DB.
- Deliver each round as ONE numbered text list in chat (never a timed `clarify` picker): put `(Recommended)` first with one clause of why, and let the user answer in shorthand (`1a 2a` or `defaults`).
- Resolve decisions in dependency order; check `.agents/rules/design-spec.md` before proposing UI patterns.
- Do not edit code or write specs until the design tree is resolved and the user approves.
