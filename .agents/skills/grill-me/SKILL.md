---
name: grill-me
description: Interview the user relentlessly about a task until you share one understanding, walking the design tree one decision at a time. Invoke explicitly with /grill-me.
disable-model-invocation: true
---

# Grill me

The user has requested that you interview them about every aspect of their task until you have reached a shared understanding. Walk down each branch of the design tree, resolving dependencies between decisions one-by-one. For each question, provide your recommended answer.

Full procedure and measured-evidence pitfalls live in the `requirements-grilling` skill; load its SKILL.md and its `probing-a-running-product` reference before the first round.

## Guidelines

- Walk the design tree one decision at a time, but deliver the round as ONE numbered list in chat: recommended option first on every line, one clause of why, alternatives short, and `option (a) is my default`. Never put the interview behind a `clarify` picker — it expires before the user finishes reading and returns every answer as unanswered; the user answers in text (e.g. `1a 2a 3a`) or `defaults`.
- If a question can be answered by exploring the codebase, explore the codebase instead of asking the user.
- If the user reports something visible in the running product (two of one entity, a wrong number, a missing row), probe the deployed database and the live page in its interactive states (filters, tabs, replay playheads) before asking — the default render can show only one while the duplicate lives in data or behind a filter. Ask one confirmation question naming the measured candidate pairs.
- Put the recommended option first on every line, and precede the list with the measured facts that produced the options (file:line, live values). For a comprehension complaint about copy, compute both the misread and the true value from the live numbers before proposing any wording.
- Resolve decisions in dependency order: ask the question whose answer constrains the most later questions first.
- Do not implement, write plan files, or change code until the interview reaches a shared understanding.
- Keep grilling until the design tree is fully resolved. Do not stop at the first acceptable answer.
- Before proposing any UI or interaction model, check `.agents/rules/design-spec.md`. Never propose banned patterns (floating tooltips, popovers, SVG title hovers, modals, accordions) during the interview.
- When the interview concludes, summarize the decisions made and the remaining open questions, then wait for explicit approval before executing (GEMINI.md Plan First).
