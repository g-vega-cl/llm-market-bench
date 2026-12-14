# SPEC: Fix Agent Trace Eval False Positives & Bypass

## Objective
Fix read-only shell classification bypasses, compact `transcript.jsonl` truncation failures, `.worktrees/<slug>/` path normalization, and post-`SHIPPED` Q&A footer false failures in `apps/engine/agent_trace_eval.py`.

## Permitted Paths (Worktree: `.worktrees/fix-agent-trace-eval`)
- `specs/fix-agent-trace-eval/SPEC.md`
- `apps/engine/agent_trace_eval.py` *(Red-Line approved: `ALLOW_REDLINE_EDIT=1`)*
- `apps/engine/agent_trace_shell.py` (new extracted shell classifier helper)
- `apps/engine/tests/test_agent_trace_evals.py`

## Scope & Implementation
1. **Segment-aware `_is_read_only_shell_cmd`** (`agent_trace_eval.py:33-38,279-282`):
   - Replace prefix-only `READ_ONLY_CMD_RE` and substring blacklist with `scan_shell_inputs`, `split_shell_words`, `_split_redirections`, and `_leading_command_index` (`shell_scanner.py`, `agent_pre_tool_gate.py`).
   - Return `False` on `ScanError`, empty/unparseable segments, or output redirections (`REDIR_OUT`).
   - Allowlist strictly read-only commands across every segment (`cd`, `ls`, `cat`, `head`, `tail`, `grep`, `rg` without `--pre`, `wc`, `pwd`, `stat`, `file`, `which`, `echo`, `printf`, `qmd`, `find` without `-delete`/`-exec*`/`-ok*`, `sed` read-only `-n '<addr>p'` print slices, `git` read-only subcommands/flags without `--output`, and non-`/tmp` `agent_finish_status.py --status`).
2. **Truncated compact Antigravity hydration** (`agent_trace_eval.py:230-243`):
   - Hydrate records carrying non-empty `truncated_fields` from sibling `transcript_full.jsonl` when present (matched by `step_index`, falling back to line index); fall back cleanly when absent.
3. **Worktree path normalization & Q&A tail footer scoping** (`agent_trace_eval.py:252-257,374-443`):
   - Strip `.worktrees/<slug>/` prefixes in `_repo_rel` before repo marker lookup.
   - Preserve valid `SHIPPED` footer verdict when trailing user/assistant turns are pure read-only Q&A, while still failing if later turns perform edits or mutating commands without a valid footer.

## Exact Verification Commands
- `cd apps/engine && ./.venv/bin/python3 -m pytest tests/test_agent_trace_evals.py -v`
- `cd apps/engine && ./.venv/bin/python3 -m pytest -n 4 --cov=. --cov-config=.coveragerc`
- `./apps/engine/.venv/bin/ruff check apps/engine/ && ./apps/engine/.venv/bin/ruff format --check apps/engine/`
- `ALLOW_REDLINE_EDIT=1 ./.agents/skills/verify/scripts/verify.sh --engine`
- `./apps/engine/.venv/bin/python3 apps/engine/agent_trace_eval.py --latest 5`
