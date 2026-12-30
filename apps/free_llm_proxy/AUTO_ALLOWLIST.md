# Auto model allowlist

Data for the selective `auto` alias. `auto` is free-first, with paid OpenCode Go only as fallback. Warning-flagged or undersized entries stay disabled and are not routed.

## Defaults

- `default_max_reasoning_tokens`: 65,536
- `answer_reserve_tokens`: 1,024
- `min_reasoning_floor`: 2,048
- `reasoning_accounting`: inside_output
- Effective max reasoning: `min(default_max_reasoning_tokens, max_output_tokens - answer_reserve_tokens)` when output is known; otherwise the default with an `output unknown` warning.

Enabled: **67** models. Review/disabled: **34** entries.

## Enabled models

| Provider | Model | Billing | Context | Max output | Reasoning level | Effective max reasoning | Notes |
|---|---|---|---:|---:|---|---:|---|
| `gemini` | `gemini-2.5-computer-use-preview-10-2025` | free | 131,072 | 65,536 | thinking | 64,512 | — |
| `gemini` | `gemini-2.5-flash` | free | 1,048,576 | 65,536 | thinking | 64,512 | — |
| `gemini` | `gemini-2.5-flash-lite` | free | 1,048,576 | 65,536 | thinking | 64,512 | — |
| `gemini` | `gemini-2.5-pro` | free | 1,048,576 | 65,536 | thinking | 64,512 | — |
| `gemini` | `gemini-3-flash-preview` | free | 1,048,576 | 65,536 | thinking | 64,512 | — |
| `gemini` | `gemini-3.1-flash-lite` | free | 1,048,576 | 65,536 | thinking | 64,512 | — |
| `gemini` | `gemini-3.1-flash-lite-preview` | free | 1,048,576 | 65,536 | thinking | 64,512 | — |
| `gemini` | `gemini-3.1-pro-preview` | free | 1,048,576 | 65,536 | thinking | 64,512 | — |
| `gemini` | `gemini-3.1-pro-preview-customtools` | free | 1,048,576 | 65,536 | thinking | 64,512 | — |
| `gemini` | `gemini-3.5-flash` | free | 1,048,576 | 65,536 | thinking | 64,512 | — |
| `gemini` | `gemini-3.5-flash-lite` | free | 1,048,576 | 65,536 | thinking | 64,512 | — |
| `gemini` | `gemini-3.6-flash` | free | 1,048,576 | 65,536 | thinking | 64,512 | — |
| `gemini` | `gemini-3.7-flash` | free | 1,048,576 | 65,536 | thinking | 64,512 | — |
| `gemini` | `gemini-3.8-flash` | free | 1,048,576 | 65,536 | thinking | 64,512 | — |
| `gemini` | `gemini-4-argon` | free | 1,048,576 | 32,768 | thinking | 31,744 | — |
| `gemini` | `gemini-4-carbon` | free | 1,048,576 | 32,768 | thinking | 31,744 | — |
| `gemini` | `gemini-4-helium` | free | 1,048,576 | 65,536 | thinking | 64,512 | — |
| `gemini` | `gemini-4-hydrogen` | free | 1,048,576 | 65,536 | thinking | 64,512 | — |
| `gemini` | `gemini-4-neon` | free | 1,048,576 | 65,536 | thinking | 64,512 | — |
| `gemini` | `gemini-flash-latest` | free | 1,048,576 | 65,536 | thinking | 64,512 | — |
| `gemini` | `gemini-flash-lite-latest` | free | 1,048,576 | 65,536 | thinking | 64,512 | — |
| `gemini` | `gemini-helium` | free | 1,048,576 | 65,536 | thinking | 64,512 | — |
| `gemini` | `gemini-omni-1.1-flash` | free | 131,072 | 65,536 | thinking | 64,512 | — |
| `gemini` | `gemini-omni-1.2-flash` | free | 131,072 | 65,536 | thinking | 64,512 | — |
| `gemini` | `gemini-omni-flash-preview` | free | 131,072 | 65,536 | thinking | 64,512 | — |
| `gemini` | `gemini-pro-latest` | free | 1,048,576 | 65,536 | thinking | 64,512 | — |
| `gemini` | `gemma-4-26b-a4b-it` | free | 262,144 | 32,768 | thinking | 31,744 | — |
| `gemini` | `gemma-4-31b-it` | free | 262,144 | 32,768 | thinking | 31,744 | — |
| `kilo` | `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free` | free | 256,000 | 65,536 | thinking | 64,512 | — |
| `kilo` | `nvidia/nemotron-3.5-lightning:free` | free | 1,000,000 | 65,000 | thinking | 63,976 | — |
| `kilo` | `nvidia/nemotron-3.5-super-vl:free` | free | 1,000,000 | 131,072 | thinking | 65,536 | — |
| `kilo` | `particle-ai/particle-1:free` | free | 1,048,576 | 943,718 | xhigh | 65,536 | — |
| `kilo` | `prime-intellect/intellect-4:free` | free | 1,048,576 | 131,072 | max | 65,536 | — |
| `kilo` | `recursive/flint-v1.1:free` | free | 262,144 | 235,929 | thinking | 65,536 | — |
| `kilo` | `upstage/solar-mini-4-5-free` | free | 524,288 | 131,072 | high | 65,536 | — |
| `kilo` | `~recursive/flint-latest:free` | free | 262,144 | 235,929 | thinking | 65,536 | — |
| `nous` | `upstage/solar-mini-4-5:free` | free | 524,288 | 131,072 | xhigh | 65,536 | — |
| `nvidia` | `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning` | free | 262,144 | 65,536 | max | 64,512 | — |
| `nvidia` | `nvidia/nemotron-3-ultra-550b-a55b` | free | 1,048,576 | 65,536 | max | 64,512 | — |
| `nvidia` | `nvidia/nemotron-3.5-lightning-30b-a3b` | free | 1,048,576 | 65,536 | max | 64,512 | — |
| `nvidia` | `nvidia/nemotron-3.5-super-vl-120b-a12b` | free | 1,048,576 | 131,072 | max | 65,536 | — |
| `opencode-go` | `beam-contributor` | paid | 1,048,576 | 131,072 | max | 65,536 | — |
| `opencode-go` | `claude-haiku-5-5` | paid | 1,000,000 | 128,000 | max | 65,536 | — |
| `opencode-go` | `deepseek-v4-pro` | paid | 1,000,000 | 384,000 | max | 65,536 | — |
| `opencode-go` | `deepseek-v4.1-flash` | paid | 1,000,000 | 384,000 | max | 65,536 | — |
| `opencode-go` | `deepseek-v4.1-flash-fast` | paid | 1,000,000 | 384,000 | max | 65,536 | — |
| `opencode-go` | `gemini-4-argon` | paid | 1,048,576 | 65,536 | high | 64,512 | — |
| `opencode-go` | `glm-5.3` | paid | 1,000,000 | 131,072 | max | 65,536 | — |
| `opencode-go` | `glm-5.3-fast` | paid | 1,000,000 | 131,072 | max | 65,536 | — |
| `opencode-go` | `glm-5.3-flash` | paid | 1,000,000 | 131,072 | max | 65,536 | — |
| `opencode-go` | `glm-5.4` | paid | 1,000,000 | 131,072 | max | 65,536 | — |
| `opencode-go` | `gpt-5.6-luna` | paid | 1,050,000 | 128,000 | max | 65,536 | — |
| `opencode-go` | `gpt-6-luna` | paid | 1,050,000 | 128,000 | max | 65,536 | — |
| `opencode-go` | `hy4` | paid | 1,048,576 | 65,536 | high | 64,512 | — |
| `opencode-go` | `hy4-flash` | paid | 1,048,576 | 65,536 | high | 64,512 | — |
| `opencode-go` | `minimax-m3.1-flash` | paid | 1,000,000 | 524,288 | max | 65,536 | — |
| `opencode-go` | `minimax-m4` | paid | 1,000,000 | 262,144 | max | 65,536 | — |
| `opencode-go` | `muse-ember-1.1` | paid | 1,048,576 | 270,000 | max | 65,536 | — |
| `opencode-go` | `qwen3.8-flash` | paid | 1,000,000 | 131,072 | xhigh | 65,536 | — |
| `opencode-go` | `qwen3.8-max` | paid | 1,000,000 | 131,072 | xhigh | 65,536 | — |
| `opencode-go` | `qwen4-max` | paid | 1,000,000 | 262,144 | xhigh | 65,536 | — |
| `opencode-go` | `step-5` | paid | 1,000,000 | 65,536 | max | 64,512 | — |
| `openrouter` | `nvidia/nemotron-3-ultra-550b-a55b:free` | free | 1,000,000 | 65,536 | high | 64,512 | — |
| `openrouter` | `particle-ai/particle-1:free` | free | 1,048,576 | 943,718 | xhigh | 65,536 | — |
| `openrouter` | `prime-intellect/intellect-4:free` | free | 1,048,576 | 131,072 | max | 65,536 | — |
| `openrouter` | `z-ai/glm-5.3:free` | free | 1,048,576 | 943,718 | max | 65,536 | — |
| `openrouter` | `~z-ai/glm-latest:free` | free | 1,048,576 | 943,718 | max | 65,536 | — |

## Review / disabled

| Provider | Model | Billing | Context | Max output | Effective max reasoning | Reason | Notes |
|---|---|---|---:|---:|---:|---|---|
| `freeai` | `cheaperinference/beam-contributor` | free | 1,048,576 | 131,072 | 65,536 | reasoning_supported_no_max_level | — |
| `freeai` | `cheaperinference/flint-v1.1` | free | 262,144 | 262,144 | 65,536 | reasoning_supported_no_max_level | no prompt room |
| `freeai` | `cheaperinference/glyph-cluster` | free | 256,000 | 256,000 | 65,536 | reasoning_supported_no_max_level | no prompt room |
| `freeai` | `cheaperinference/nemotron-3.5-lightning-free` | free | 1,000,000 | 65,000 | 63,976 | reasoning_supported_no_max_level | — |
| `kilo` | `kilo-auto/free` | free | 256,000 | 32,768 | 31,744 | reasoning_supported_no_max_level | — |
| `nvidia` | `minimaxai/minimax-m3.1-flash` | free | 262,144 | — | 65,536 | warning_max_output_tokens_unknown_verify | max output unknown |
| `nvidia` | `moonshotai/kimi-k3.1-pro` | free | 1,048,576 | — | 65,536 | warning_max_output_tokens_unknown_verify | max output unknown; model page 404s; catalog/search says 1M/max |
| `nvidia` | `poolside/laguna-xs-2.1` | free | 262,144 | — | 65,536 | warning_max_output_tokens_unknown_verify | max output unknown |
| `nvidia` | `qwen/qwen4-35b-a3b` | free | 1,048,576 | — | 65,536 | warning_max_output_tokens_unknown_verify | max output unknown |
| `nvidia` | `stepfun-ai/step-5-preview` | free | 1,048,576 | 1,048,576 | 65,536 | warning_context_equals_under_max_output_no_prompt_room_verify | no prompt room |
| `nvidia` | `thinkingmachines/inkling-2-mini` | free | 1,048,576 | — | 65,536 | warning_max_output_tokens_unknown_verify | max output unknown |
| `nvidia` | `thinkingmachines/inkling-2-small` | free | 1,048,576 | — | 65,536 | warning_max_output_tokens_unknown_verify | max output unknown |
| `opencode-go` | `grok-4.7` | paid | 500,000 | 500,000 | 65,536 | warning_context_equals_under_max_output_no_prompt_room_verify | no prompt room |
| `opencode-go` | `iceman-contributor-free` | paid | 1,048,576 | 131,072 | 65,536 | reasoning_supported_no_max_level | paid |
| `opencode-go` | `kimi-k3` | paid | 1,048,576 | 1,048,576 | 65,536 | warning_context_equals_under_max_output_no_prompt_room_verify | no prompt room |
| `opencode-go` | `kimi-k3.1-pro` | paid | 1,048,576 | 1,048,576 | 65,536 | warning_context_equals_under_max_output_no_prompt_room_verify | no prompt room |
| `opencode-go` | `kimi-k3.1-pro-fast` | paid | 1,048,576 | 1,048,576 | 65,536 | warning_context_equals_under_max_output_no_prompt_room_verify | no prompt room |
| `opencode-go` | `kimi-k3.2-flash` | paid | 1,048,576 | 1,048,576 | 65,536 | warning_context_equals_under_max_output_no_prompt_room_verify | no prompt room |
| `opencode-go` | `longcat-2.5` | paid | 1,000,000 | 262,144 | 65,536 | reasoning_supported_no_max_level | paid |
| `opencode-go` | `mimo-v2.6-flash` | paid | 1,048,576 | 131,072 | 65,536 | reasoning_supported_no_max_level | paid |
| `opencode-go` | `mimo-v2.6-pro` | paid | 1,048,576 | 131,072 | 65,536 | reasoning_supported_no_max_level | paid |
| `opencode-go` | `minimax-m3` | paid | 1,000,000 | 131,072 | 65,536 | reasoning_supported_no_max_level | paid |
| `opencode-go` | `qwen3.7-plus` | paid | 1,000,000 | 65,536 | 64,512 | reasoning_supported_no_max_level | paid |
| `opencode-go` | `subq-savant-1.4` | paid | 4,194,304 | 4,194,304 | 65,536 | warning_context_equals_under_max_output_no_prompt_room_verify | no prompt room |
| `opencode-go` | `subq-savant-1.5` | paid | 4,194,304 | 4,194,304 | 65,536 | warning_context_equals_under_max_output_no_prompt_room_verify | no prompt room |
| `openrouter` | `google/gemma-4-26b-a4b-it:free` | free | 262,144 | 32,768 | 31,744 | reasoning_supported_no_max_level | — |
| `openrouter` | `google/gemma-4-31b-it:free` | free | 262,144 | 32,768 | 31,744 | reasoning_supported_no_max_level | — |
| `openrouter` | `liquid/lfm-3-1.7b:free` | free | 262,144 | 8,192 | 7,168 | small_output_8192 | same size as removed kilo lfm; keep as fallback only if you want it |
| `openrouter` | `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free` | free | 256,000 | 65,536 | 64,512 | reasoning_supported_no_max_level | — |
| `openrouter` | `nvidia/nemotron-3.5-lightning:free` | free | 1,000,000 | 65,536 | 64,512 | reasoning_supported_no_max_level | — |
| `openrouter` | `nvidia/nemotron-3.5-super-vl:free` | free | 1,000,000 | 131,072 | 65,536 | reasoning_supported_no_max_level | — |
| `openrouter` | `openrouter/free` | free | 200,000 | — | 65,536 | max_output_unknown | max output unknown; max output not exposed; review before enabling |
| `openrouter` | `recursive/flint-v1.1:free` | free | 262,144 | 235,929 | 65,536 | reasoning_supported_no_max_level | — |
| `openrouter` | `~recursive/flint-latest:free` | free | 262,144 | 235,929 | 65,536 | reasoning_supported_no_max_level | — |

## Warnings

- `freeai/cheaperinference/flint-v1.1`: context equals/under max output; no prompt room; verify
- `freeai/cheaperinference/glyph-cluster`: context equals/under max output; no prompt room; verify
- `openrouter/openrouter/free`: max_output_tokens unknown; verify
- `nvidia/minimaxai/minimax-m3.1-flash`: max_output_tokens unknown; verify
- `nvidia/moonshotai/kimi-k3.1-pro`: max_output_tokens unknown; verify
- `nvidia/qwen/qwen4-35b-a3b`: max_output_tokens unknown; verify
- `nvidia/poolside/laguna-xs-2.1`: max_output_tokens unknown; verify
- `nvidia/stepfun-ai/step-5-preview`: context equals/under max output; no prompt room; verify
- `nvidia/thinkingmachines/inkling-2-mini`: max_output_tokens unknown; verify
- `nvidia/thinkingmachines/inkling-2-small`: max_output_tokens unknown; verify
- `opencode-go/grok-4.7`: context equals/under max output; no prompt room; verify
- `opencode-go/kimi-k3`: context equals/under max output; no prompt room; verify
- `opencode-go/kimi-k3.1-pro`: context equals/under max output; no prompt room; verify
- `opencode-go/kimi-k3.1-pro-fast`: context equals/under max output; no prompt room; verify
- `opencode-go/kimi-k3.2-flash`: context equals/under max output; no prompt room; verify
- `opencode-go/subq-savant-1.4`: context equals/under max output; no prompt room; verify
- `opencode-go/subq-savant-1.5`: context equals/under max output; no prompt room; verify

## Routing

- `auto` uses this list, free entries first, then paid OpenCode Go. `auto-go` remains the legacy free-first/paid-last alias with its old provider catalog logic.
- Enabled entries with verification warnings are excluded at load time; they remain visible in this file for review.
- `free-auto` is untouched and remains strictly free.

## Removed

- `kilo/liquid/lfm-3-1.7b:free` — removed; 8,192 max output is too small for a max-reasoning profile.
