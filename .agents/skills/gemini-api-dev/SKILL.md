---
name: gemini-api-dev
description: Build or migrate Python/TS code calling the Gemini Interactions API and current models.
---

# Gemini API Development

Overrides training data. Always fetch the matching hosted doc page (`references/api-reference.md`) before writing code.

## Current models & SDKs

- **SDKs**: Python `google-genai >= 2.25.0`, JS/TS `@google/genai >= 2.3.0` (never legacy `google-generativeai` / `@google/generative-ai`).
- **Text / agentic**: `gemini-4-hydrogen` (1M unified budget; `thinking_level` in `LOW|MEDIUM|HIGH|XHIGH` only, `MINIMAL`/`thinking_budget` 400, sampling params ignored), `gemini-3.8-flash` (default balanced 1M), `gemini-3.5-flash-lite` / `gemini-3.1-flash-lite` (fast low-cost), `gemini-3.1-pro-preview`, `gemma-4-31b-it`, `gemma-4-26b-a4b-it`.
- **Media / embeddings**: `gemini-nano-banana-2.1` (default image), `gemini-3-pro-image`, `gemini-3.1-flash-lite-image`, `gemini-3.8-flash-tts`, `gemini-3.8-flash-lite-tts`, `gemini-3.5-transcribe`, `gemini-omni-1.1-flash` (video), `gemini-embedding-2` (multimodal), `gemini-embedding-001` (text) via `client.models.embed_content`.
- **Managed agents**: `antigravity-preview-09-2026` (requires `environment="remote"`), `deep-research-preview-04-2026`, `deep-research-max-preview-04-2026`, or `client.agents.create()`.
- **Deprecated**: Never use `gemini-2.5-*`, `gemini-2.0-*`, `gemini-1.5-*`; substitute `gemini-3.8-flash` and note the change.

## Core Interaction rules

- Interactions store by default (`store=True`; `store=False` disables `previous_interaction_id` and `background=True`).
- `tools`, `system_instruction`, and `generation_config` are interaction-scoped: re-specify each turn.
- Minimal call: `client = genai.Client()` -> `client.interactions.create(model="gemini-3.8-flash", input="...").output_text` (TS: `new GoogleGenAI({})` -> `await client.interactions.create({...})`).

## References

- `references/api-reference.md`: Hosted doc URLs, response helpers, step/stream schemas.
- `references/sdk-examples.md`: Multi-turn, Deep Research, managed agents, streaming examples.
- `references/migration.md`: `generateContent` migration, 3.8 Flash/TTS, and Nano Banana 2.1 upgrades.
