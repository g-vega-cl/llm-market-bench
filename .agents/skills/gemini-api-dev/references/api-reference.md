# Gemini API Reference & Doc URLs

Full hosted doc index and Interactions API data model moved out of `.agents/skills/gemini-api-dev/SKILL.md`.

## Hosted docs (fetch matching page before coding)

- Core: `interactions`, `quickstart`, `text-generation`, `streaming`, `tokens`, `api-key` under `https://ai.google.dev/gemini-api/docs/<slug>.md.txt`
- Tools: `function-calling`, `google-search`, `code-execution`, `url-context`, `file-search`, `tool-combination`, `computer-use`, `maps-grounding`
- Output: `structured-output`, `thinking`, `thought-signatures`, `image-generation`, `image-understanding`, `omni`, `speech-generation`, `voice-design`, `voice-replication`, `music-generation`, `embeddings`
- Multimodal & files: `audio`, `transcribe`, `video-understanding`, `document-processing`, `files`, `file-input-methods`, `caching`, `media-resolution`
- Agents & advanced: `agents`, `managed-agents-quickstart`, `antigravity-agent`, `agent-environment`, `agent-hooks`, `agent-credentials`, `custom-agents`, `deep-research`, `latest-model`, `flex-inference`, `priority-inference`, `interactions-breaking-changes-may-2026`
- API specs: `https://ai.google.dev/static/api/interactions.md.txt` and `https://ai.google.dev/static/api/interactions.openapi.json`

## Response helpers & step data model

- Helpers on `Interaction`: `output_text` (`string | null`), `output_image` (`{data, mime_type} | null`), `output_audio` (`{data, mime_type} | null`).
- `steps` types: `user_input`, `model_output` (`text` with optional `speech_metadata` annotations, `image`/`audio`/`document`/`video`), `thought` (`signature` required, optional `summary`), `function_call`/`function_result`, `google_search_*`, `code_execution_*`, `url_context_*`, `mcp_server_tool_*`, `file_search_*`.
- Streaming events: `interaction.created`, `interaction.status_update`, `step.start`, `step.delta` (`text`, `audio`, `image`, `thought_summary`, `thought_signature`), `step.stop`, `interaction.completed`.
- Status values: `completed`, `in_progress`, `requires_action`, `failed`, `cancelled`.
- Gemini Live API (`gemini-3.8-live`, `gemini-3.8-live-extended-thinking`, `gemini-3.5-transcribe-live`): use the `google-gemini/gemini-live-api-dev` skill.
