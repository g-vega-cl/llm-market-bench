---
tags: [agent, safety, hooks, git, secrets, tooling]
category: entity
---

# Agent Pre-Tool Gate

`apps/engine/agent_pre_tool_gate.py` is a deterministic `PreToolUse` safety hook for Antigravity, Pi, Hermes, and Grok coding agents. It inspects shell commands, file reads, and file writes/edits before execution and returns an `allow`, `deny`, or `ask` decision (or Hermes's `allow`, `block`, or `approve` action), enforcing hard boundaries from `AGENTS.md` programmatically.

## Wiring

`.agents/hooks.json` registers the gate for Antigravity, `.pi/extensions/bench-gate.ts` invokes the same script for Pi, `~/.hermes/config.yaml` registers it with `--hermes` under `hooks.pre_tool_call` (`fail_closed: true`), and `.grok/hooks/pre-tool-gate.json` wires `.grok/hooks/pre_tool_gate.py` for Grok (adding read-tool matchers `read_file`/`read`/`view_file` is landing on `feat/agent-harness-unification`).

```json
{
  "agent-safety-gate": {
    "enabled": true,
    "PreToolUse": [
      {
        "matcher": "^(run_command|bash|Bash|terminal|Terminal|shell|Shell|exec|Exec|write_file|edit_file|replace_file_content|multi_replace_file_content|write_to_file|multi_edit|write|edit|patch)$",
        "hooks": [
          {
            "type": "command",
            "command": "python3 ../apps/engine/agent_pre_tool_gate.py",
            "timeout": 5
          }
        ]
      }
    ]
  }
}
```

The hook reads a JSON payload from stdin (`toolCall.args.CommandLine` for Antigravity, `input.command` for Pi, or `tool_input.command` for Hermes), evaluates the command or file edit (`write_file`, `edit_file`, `patch` replace mode and V4A multi-file patches), and prints `{"decision": "allow"|"deny"|"ask", "reason": "..."}` for Antigravity/Pi or `{"action": "allow"|"block"|"approve", "message": "..."}` when `hook_event_name == "pre_tool_call"` (Hermes). Empty, malformed, non-dict, or command-missing JSON input fails closed (`deny`), as do commands with unclosed quotes, unclosed heredocs, or unclosed command substitutions.

## Enforced rules

`evaluate_command(command_line)` delegates shell segmentation to `apps/engine/shell_scanner.py` (`scan_shell_pipeline` / `scan_shell_list`), which uses an explicit `QuoteMode` enum (`unquoted`, `single`, `double`), ANSI-C `$'...'` decoding, `\<newline>` continuation stripping, and a bounded recursion cap (`MAX_SCAN_DEPTH = 32`). Only top-level unquoted `;`, `\n`, `&`, `&&`, `|`, `||`, `(`, and `)` split command segments, so quoted commit messages containing semicolons, pipes, redirects, or multiline bodies stay intact. Comments (`# ...`) and quoted heredoc bodies (`<<'EOF'`, `<<"EOF"`, `<<\EOF`) are skipped literally, whereas unquoted heredocs (`<<EOF`, `<<-EOF`), `$(...)`, `<(...)`, `>(...)`, and `` `...` `` extract nested command substitutions and evaluate them alongside outer segments. File-edit and shell-wrapper helpers live in `apps/engine/gate_policies.py`.

Each segment or tool call is checked against the policy rules in `apps/engine/agent_pre_tool_gate.py` and `apps/engine/gate_policies.py`:

1. **Targeted git staging mandate**: Denies blanket staging (`git add -A`/`.`/`-u`/`--all`/`--update` and `git commit -a`/`--all`), including inside subshells, `$(...)` substitutions, env prefixes, and global git flags.
2. **Git hook, branch, and destructive-git safety gate**: Denies hook bypasses (`git commit --no-verify`/`-n`, `git push --no-verify`), force pushes (`git push --force`/`-f`/`--force-with-lease`/`+ref`), and destructive git operations (`check_destructive_git`, including hard resets, discards, and force cleans).
3. **Merge and deploy gate**: Checks merge and deploy commands via `check_merge_or_deploy_cmd`, requiring explicit user approval before merging to main or running production deploys.
4. **File-based Python execution mandate**: Denies segments that invoke `python`/`python3` with `-c` and an embedded newline. Single-line `python3 -c` remains allowed, and git commit messages mentioning `python3 -c` do not false-positive.
5. **Secret protection gate (reads and writes)**: Matches read tools (`READ_TOOL_NAMES` via `evaluate_file_read`) as well as direct shell reads/dumps of raw `.env` files (`cat`, `less`, `more`, `head`, `tail`, `awk`, `sed`, `source`, `.`, `< .env`, and `grep`/`egrep`/`fgrep`/`rg` targeting `.env` or `.env.<suffix>`), direct `write_file`/`edit_file` modifications, and shell output redirections or file-mutation commands (`>`, `>>`, `tee`, `cp`, `mv`, `ln`, `dd of=`, `touch`, `rm`, `truncate`, `install`, `sed -i`) targeting raw `.env` files. `.env.example`, `.env.sample`, and `.env.template` remain allowed, as does grepping for `.env` inside `.gitignore`.
6. **Nested shell `-c`, `--command`, stdin, and `eval` inspection**: Recursively evaluates positional script strings passed to `sh`, `bash`, `zsh`, `dash`, `ksh`, `mksh`, `ash`, `ksh93`, `fish` (`-c`, `--command`), `eval`, herestrings (`<<<`), and literal `echo`/`printf` pipes (`| sh`) up to `MAX_EVAL_DEPTH = 8`, failing closed on unverified non-literal pipes, malformed `-c` flags, or excessive nesting, and propagating both `deny` and `ask` (`deny > ask > allow`).
7. **File-edit Red-Line path guard**: Returns `"ask"` (or `"approve"` in Hermes mode; `ALLOW_REDLINE_EDIT=1` is the approved-edit override documented in `verify`) on `write_file`/`edit_file`/`write`/`edit`/`patch` calls and shell output redirections or file-mutation commands targeting db/migrations/*.sql, `apps/engine/autoresearch/evaluator.py`, `apps/engine/local_autoresearch/single_prompt_ratchet.py`, `apps/engine/agent_pre_tool_gate.py`, `apps/engine/gate_policies.py`, `apps/engine/shell_scanner.py`, `.agents/hooks.json`, `.agents/skills/verify/scripts/verify.sh`, `.husky/pre-commit`, `.pi/extensions/bench-gate.ts`, or `.github/workflows/*.yml`, including multi-file V4A `patch` headers. `apps/engine/gate_policies.py --check-files` serves as the single source of truth for `.agents/skills/verify/scripts/verify.sh` and `.github/workflows/ci.yml`.

## Tests

`apps/engine/tests/test_agent_pre_tool_gate.py` and `apps/engine/tests/test_shell_scanner.py` verify anchored hook and `.pi/extensions/bench-gate.ts` wiring, blanket-staging and `--no-verify`/`--force` denials, quote-aware handling of semicolons/newlines/comments/heredocs inside `git commit -m`, POSIX double-quote `\$`/`` \` `` unescaping, nested `$(...)` and `sh`/`bash`/`zsh -c`/`eval` wrapper enforcement, multiline `python3 -c` blocking, `.env` protection, and fail-closed denials on malformed payloads, unclosed quotes, or excessive nesting.

## Related

- [[entities/agent-rules]] for the `AGENTS.md` mandates this gate enforces
- [[concepts/agent-workflow]] for the Search, Plan, Worktree TDD, and Verify sequence
- [[concepts/project-linting]] for pre-commit hook ordering
- [[entities/secret-scanner]] for the complementary staged-diff secret scanner
