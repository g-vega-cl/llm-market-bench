---
tags: [tools, hallucination, enforcement, validation]
category: concept
---

# Tool Enforcement & Hallucination Prevention

A 4-layer defense system preventing LLM hallucinations in tool usage and pricing.

## Layer 1: Pre-Prompt Strengthening

System prompt includes explicit instructions: prices are pre-injected, quantity
tools are mandatory for BUY/SELL, text-only claims = hallucination = rejection.
Few-shot examples show correct vs incorrect patterns.
- **Sequence Constraint Rule**: `SYSTEM_PROMPT_CONSTRAINTS_HEADER` (the immutable prompt header) contains a strict ordering constraint enforcing that all tool calls must be fully executed before the final structured JSON decision block is produced.

## Layer 2: Context Enhancement

Portfolio source-of-truth statement + held tickers quick reference + verified
market data block injected before LLM reasons.
- **Dynamic Tool-Selection Fallback**: For auto-research experiment agents running under the pull-based paradigm, the tools list is dynamically resolved from the database variant metadata. If the variant lacks configured tools or is an uninitialized bootstrap baseline, the engine automatically defaults allowed tools to the pull-based baseline list: `["get_portfolio_ledger", "get_todays_news_menu", "web_search"]` (plus force-injected safety tools).

## Layer 3: Post-Analysis Verification

Server-side scan of conversation history for actual `calculate_buy/sell_quantity`
function calls. Robust to formatting variances (normalizes whitespace, casing).
Ownership pre-validation catches SELL-on-unheld-ticker before verification.

- **Self-Correction Retry Loop**: If the LLM generates a BUY/SELL recommendation without executing the required tool call (a common failure pattern in models like `gemini-3.1-flash-lite` that return the structured response in their first turn), the engine intercepts this post-analysis. It appends a correction request directly to the unflattened conversation history and triggers a single-attempt retry loop of the provider's tool-calling sequence. A subsequent extraction is then performed. If the model executes the tool call on this retry turn, the trade is verified as valid rather than rejected.
  - **Gemini Role Mapping**: When retrying Gemini, the correction message appended to history with role `"assistant"` is translated to `"model"` right before passing to the `instructor` client. This prevents a `ValueError: Unsupported role: assistant` crash, because the Google GenAI SDK client only supports `"user"`, `"model"`, and `"system"` roles.
- **DeepSeek & Anthropic Message Preservation**: Because Anthropic/Claude models require content flattening, and DeepSeek models require message flattening (`prepare_messages_for_instructor`) for Instructor structured compatibility, their structured tool calling blocks are natively destroyed during these preparation steps. To prevent incorrect `REJECTED_TOOL_USAGE` rejections, the engine preserves a deep copy of the raw message history (`unflattened_messages`) right after the tool loops run (before any preparation/flattening occurs) and performs the post-analysis verification scan against this unflattened copy.
- **MiniMax Bypass & Cognitive Nudge**: The MiniMax-M3.1-Flash simplified portfolio does not require native function calling or tool execution loops at execution time, so Layer 3 is entirely bypassed for MiniMax-derived trade signals. However, during the analysis phase, the model is nudged via a dedicated system prompt prefix to call the quantity calculation tools to ensure it remains cognitively aligned with real-time portfolio metrics.

## Layer 4: Structured Output Isolation

Deep-copy isolation prevents Instructor schema injection from polluting audit
logs. Execution authority means LLM specifies ticker + signal + allocation; the
system computes price, quantity, limit price server-side.

- **MiniMax Bypass**: Since MiniMax returns raw structured JSON (instead of using Instructor client tools), Layer 4 is bypassed. The system still computes price and quantity server-side to prevent price hallucinations.
- **Verifier Response Schema Normalization**: To prevent structured schema extraction crashes (e.g. `type object 'list' has no attribute 'model_json_schema'` when DeepSeek is run in `instructor.Mode.MD_JSON` mode), the Verifier Agent's `response_model` is dynamically set. Gemini uses `list[VerificationResult]` (to support multi-block tool calling), while other providers (OpenAI, Anthropic, DeepSeek) use `VerificationResult` directly. The output is normalized via `ensure_list` before downstream checks.
  - **Gemini Verifier Role Mapping**: Similar to the retry loop, any message with role `"assistant"` passed to the Verifier's `instructor` completion request is translated to `"model"` to adhere to Google GenAI SDK limitations.
  - **Gemini Turn-Sequence Sanitization**: Any message history passed to `instructor` for Gemini (in analysis extraction, retry loops, or verification) that ends on a `model` turn has a final `user` prompt appended requesting structured extraction. This prevents Google GenAI API `400 INVALID_ARGUMENT: Requests ending with a model turn are not supported` rejections.
  - **OpenAI Reasoning Compatibility**: For OpenAI reasoning models (such as `gpt-6-luna`), `reasoning_effort="none"` is explicitly injected in all tool loops, Instructor structured extractions (analysis, retry, verifier, and autoresearch). This is required because `/v1/chat/completions` disallows combining function tools with active reasoning tokens (`reasoning_effort != "none"`).

- **Adjusted Allocation Failsafe**: When the verifier returns `ADJUSTED_ALLOCATION`, the engine requires a valid, positive integer in `adjusted_quantity`. If `adjusted_quantity` is missing, `None`, or $\le 0$ due to LLM extraction or parsing errors, the JIT engine rejects the trade entirely via status `REJECTED_VERIFICATION` to prevent executing the full unadjusted trade size (failing safe).

## Layer 3b: Sizing Parity & Position Cap

`pipeline/decision_processor.py` sizes BUYs from the quantity the tool returned, not from
`allocation_percentage × buying_power`:

- **Tool quantity wins**: `extract_tool_recommended_quantity` reads the `calculate_*` result out
  of the unflattened history (OpenAI/DeepSeek `role: tool`, Anthropic `tool_result`, Gemini
  `function_response`) and `_calculate_standard_buy_quantity` uses it when present. The
  allocation math remains the fallback for decisions with no captured tool quantity.
- **Weight ceiling**: held + bought is clamped to `MAX_POSITION_WEIGHT_PCT` (default 22, env
  override, `0` disables) of total equity. A BUY with no room left under the ceiling — the
  position is at or above it, or a single whole share no longer fits — is rejected as
  `REJECTED_POSITION_CAP` instead of silently buying one share; a book with no buying power
  still falls through to `REJECTED_MARGIN`.
- **Verifier re-clamp**: an `ADJUSTED_ALLOCATION` quantity is re-clamped before execution.
- **Divergence is recorded**: when the fill differs from the tool's number, both values land in
  the decision metadata (`tool_quantity`, `filled_quantity`) and a `SIZING DIVERGENCE` warning
  is logged. Presence-only enforcement (Layer 3) never compared these two numbers; that gap is
  what produced the 2026-12-07 XLB overshoot (tool said 20 shares, engine filled 43 = 34% of
  equity against a prompt-only 22% cap).


## Price Hallucination Prevention

The system pre-fetches all relevant prices before analysis and injects them as
VERIFIED MARKET DATA. The LLM never produces price fields. If JIT price at
execution drifts >2% from injected price, trade is `REJECTED_STALE_QUOTE` (this drift rejection is bypassed for the MiniMax model to favor simulated instant execution).

- **Ticker Extraction**: Newsletter chunks are scanned for `$TICKER` patterns using the `_extract_tickers_from_chunks()` helper.
- **Batch Quote Fetching**: Tickers extracted from news chunks, currently held positions, and major indices (`SPY`, `QQQ`, `DIA`, `IWM`) are combined, and their quotes are batch-fetched in parallel using `MarketDataManager.get_quotes()`.
- **Block Injection**: A formatted `market_data_block` mapping symbols to their verified prices is injected into the user prompt's `{market_data_block}` placeholder for both the Primary Analysis Agent (in `analyze_chunks` / `analyze_chunks_streaming`) and the Contrarian Agent. This ensures the models reason with up-to-date pricing context and stamps accurate pre-analysis references for JIT drift verification.
- **Pre-Market Dynamic Tool Awareness**: When agents invoke `get_stock_quote` during pre-market trading hours (04:00–09:30 AM ET), `execute_stock_tool` dynamically queries FMP `/aftermarket-quote` (via `MarketDataManager.is_premarket()` and `MarketDataManager.get_premarket_quote()`), returning explicit `Session: PRE-MARKET` status, pre-market price, previous session close, and overnight gap ($ / %) to prevent models from rejecting trades due to pre-market pricing shifts.

## Related

- [[concepts/hallucination-audit]]
- [[entities/engine]]
- [[entities/pipeline]]
- [[concepts/reasoning]]
- [[concepts/minimax-portfolio]]
