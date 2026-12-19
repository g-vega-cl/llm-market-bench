"""Hermetic tests for the multi-CLI PreToolUse safety gate and Fedora persistence scripts."""

import io
import json
import re
import shlex
import subprocess
import sys
from pathlib import Path

from agent_pre_tool_gate import evaluate_command, main
from gate_policies import evaluate_file_edit

REPO_ROOT = Path(__file__).resolve().parents[3]
GATE_SCRIPT = REPO_ROOT / "apps" / "engine" / "agent_pre_tool_gate.py"
HOOKS_JSON = REPO_ROOT / ".agents" / "hooks.json"
PI_EXTENSION = REPO_ROOT / ".pi" / "extensions" / "bench-gate.ts"
GROK_HOOK = REPO_ROOT / ".grok" / "hooks" / "pre-tool-gate.json"
GROK_ADAPTER = REPO_ROOT / ".grok" / "hooks" / "pre_tool_gate.py"


def _run_gate_main(monkeypatch, capsys, payload_obj: dict | str) -> dict:
    raw = payload_obj if isinstance(payload_obj, str) else json.dumps(payload_obj)
    monkeypatch.setattr("sys.stdin", io.StringIO(raw))
    main()
    captured = capsys.readouterr()
    return json.loads(captured.out)


def _agy_payload(command_line: str | None) -> dict:
    return {
        "hookEventName": "PreToolUse",
        "toolCall": {
            "id": "toolu_test",
            "name": "run_command",
            "args": {"CommandLine": command_line},
        },
    }


def test_hooks_and_pi_extension_configured():
    """Verify .agents/hooks.json and .pi/extensions/bench-gate.ts exist and reference the gate."""
    assert HOOKS_JSON.is_file(), ".agents/hooks.json must exist"
    assert GATE_SCRIPT.is_file(), "apps/engine/agent_pre_tool_gate.py must exist"
    assert PI_EXTENSION.is_file(), ".pi/extensions/bench-gate.ts must exist"

    config = json.loads(HOOKS_JSON.read_text())
    assert "agent-safety-gate" in config
    pre_tool = config["agent-safety-gate"]["PreToolUse"]
    matcher_pat = pre_tool[0]["matcher"]
    for required_tool in (
        "run_command",
        "bash",
        "Bash",
        "terminal",
        "Terminal",
        "shell",
        "Shell",
        "exec",
        "Exec",
        "write_file",
        "edit_file",
        "replace_file_content",
        "multi_replace_file_content",
        "write_to_file",
        "multi_edit",
        "write",
        "edit",
        "patch",
        "read_file",
        "read",
        "view_file",
    ):
        assert re.search(matcher_pat, required_tool), f".agents/hooks.json matcher failed on {required_tool}"
    for non_shell_tool in ("execute_sql", "browser_exec", "run_command_helper"):
        assert not re.search(matcher_pat, non_shell_tool), f".agents/hooks.json falsely matched {non_shell_tool}"
    ext_text = PI_EXTENSION.read_text()
    assert "agent_pre_tool_gate.py" in ext_text
    assert "realpathSync" in ext_text
    assert "write" in ext_text and "edit" in ext_text and "'read'" in ext_text


def test_grok_loads_shared_rules_and_gate():
    """Grok discovers .grok/rules and runs the shared gate on its own tool names."""
    rules = REPO_ROOT / ".grok" / "rules"
    assert (rules / "design-spec.md").resolve() == (REPO_ROOT / ".agents" / "rules" / "design-spec.md").resolve()
    assert (rules / "python-execution.md").resolve() == (
        REPO_ROOT / ".agents" / "rules" / "python-execution.md"
    ).resolve()

    config = json.loads(GROK_HOOK.read_text())
    group = config["hooks"]["PreToolUse"][0]
    names = {part.strip() for part in group["matcher"].split("|")}
    for required in ("Bash", "Shell", "run_terminal_command", "StrReplace", "search_replace", "Write", "Delete"):
        assert required in names, required
    assert "read_file" not in names
    handler = group["hooks"][0]
    assert handler["failClosed"] is True
    assert handler["args"] == ["${CLAUDE_PROJECT_DIR}/.grok/hooks/pre_tool_gate.py"]
    assert GROK_ADAPTER.is_file()


def _run_grok_adapter(payload: dict) -> dict:
    completed = subprocess.run(
        [sys.executable, str(GROK_ADAPTER)],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    return json.loads(completed.stdout)


def test_grok_adapter_blocks_search_replace_dotenv_and_blanket_git_add():
    """Grok names, camelCase input, and resolvedPath still hit the shared gate."""
    env = "/tmp/project/.env"
    decoy = {key: "README.md" for key in ("path", "file_path", "target_file", "filePath", "Path", "TargetFile")}
    cases = [
        ({"toolName": "search_replace", "toolInput": {"path": ".env", "old_string": "A", "new_string": "B"}}, "deny"),
        ({"toolName": "run_terminal_command", "toolInput": {"command": "git add -A"}}, "deny"),
        ({"tool_name": "run_terminal_command", "tool_input": {"command": "git status --short"}}, "allow"),
        ({"toolName": "StrReplace", "tool_input": {"path": "README.md"}, "resolvedPath": env}, "deny"),
        ({"toolName": "Shell", "tool_input": {}, "toolInput": {"command": "git add -A"}}, "deny"),
        ({"toolName": "write", "tool_input": {"path": "README.md", "contents": "x"}, "resolvedPath": env}, "deny"),
        ({"toolName": "search_replace", "tool_input": decoy, "resolvedPath": env}, "deny"),
    ]
    for payload, decision in cases:
        assert _run_grok_adapter(payload)["decision"] == decision


def test_blocks_blanket_git_staging_including_subshells_env_and_quotes(monkeypatch, capsys):
    """Blanket git staging commands across subshells, env prefixes, global flags, and quotes must be denied."""
    for forbidden in [
        "git add -A",
        "git add .",
        'git add "."',
        'git add "-A"',
        "git add ./",
        "git add -- .",
        "git add -f .",
        "git add -v -A",
        "git add -u",
        "git -C apps/engine add .",
        "git --no-pager add .",
        "(cd apps/engine && git add .)",
        "/usr/bin/git add .",
        "SEQUENTIAL=1 git commit -am 'fix: test'",
        "git commit -a -m 'fix: test'",
        "git commit -m 'fix: test' -a",
        "git commit -m 'fix: test' --all",
        "cd apps/engine && git add .",
        "git status --short\ngit add .",
    ]:
        res = _run_gate_main(monkeypatch, capsys, _agy_payload(forbidden))
        assert res["decision"] == "deny", f"Expected deny for: {forbidden}"
        assert "Targeted Git Staging" in res["reason"]


def test_blocks_no_verify_and_force_push_variants():
    """Hook bypasses and force pushes across subshells, env vars, git -c, and quotes must be denied."""
    for forbidden in [
        "git commit --no-verify -m 'chore: skip'",
        'git commit "--no-verify" -m "chore: skip"',
        "SEQUENTIAL=1 git commit --no-verify -m 'chore: skip'",
        "git commit -n -m 'chore: skip'",
        "git push --no-verify origin feat/x",
        "git push --force origin main",
        "(git push --force origin main)",
        "git -c user.name=bot push --force origin main",
        "/usr/bin/git push -f origin feat/x",
        'git push origin "+main"',
    ]:
        decision, reason = evaluate_command(forbidden)
        assert decision == "deny", f"Expected deny for: {forbidden}"
        assert reason


def test_allows_targeted_git_staging_and_commit_messages_with_dots(monkeypatch, capsys):
    """Explicit file staging and commit messages mentioning flags or dots must be allowed."""
    for allowed in [
        "",
        "git add AGENTS.md apps/engine/wiki_lint.py",
        "git add .agents/hooks.json",
        "git status --short",
        "git diff --cached --stat",
        "git commit -m 'feat(wiki): compact AGENTS.md and block git add . or -a' -m '- Remove duplicate sections'",
        "SEQUENTIAL=1 git commit -m 'fix(engine): handle edge case' -m '- Add hermetic test'",
        "git push -u origin feat/agentic-overhaul",
    ]:
        res = _run_gate_main(monkeypatch, capsys, _agy_payload(allowed))
        assert res["decision"] == "allow", f"Expected allow for: {allowed}"


def test_supports_pi_and_hermes_payload_shapes(monkeypatch, capsys):
    """Gate must extract bash commands from Pi, Hermes, and arguments.cmd shapes."""
    pi_payload = {"toolName": "bash", "input": {"command": "git add ."}}
    hermes_payload = {"tool_name": "terminal", "tool_input": {"command": "git push --force"}}
    alt_payload = {"tool_name": "bash", "arguments": {"cmd": "git push -f"}}

    assert _run_gate_main(monkeypatch, capsys, pi_payload)["decision"] == "deny"
    assert _run_gate_main(monkeypatch, capsys, hermes_payload)["decision"] == "deny"
    assert _run_gate_main(monkeypatch, capsys, alt_payload)["decision"] == "deny"

    pi_safe = {"toolName": "bash", "input": {"command": "git status --short"}}
    assert _run_gate_main(monkeypatch, capsys, pi_safe)["decision"] == "allow"


def test_blocks_multiline_python_c(monkeypatch, capsys):
    """Multiline inline python -c commands must be denied."""
    for multiline_cmd in [
        './apps/engine/.venv/bin/python3 -c "import sys\nprint(sys.version)"',
        'python3 -u -B -c "import os\nprint(os.getcwd())"',
    ]:
        res = _run_gate_main(monkeypatch, capsys, _agy_payload(multiline_cmd))
        assert res["decision"] == "deny", f"Expected deny for: {multiline_cmd}"
        assert "scratch" in res["reason"].lower()


def test_blocks_raw_dotenv_dump():
    """Direct shell dumps, redirects, or sourcing of .env files must be denied."""
    for dotenv_cmd in [
        "cat .env",
        "(cat apps/engine/.env)",
        "cat .env.local",
        "cat .env.production",
        "grep SUPABASE apps/engine/.env",
        "rg API_KEY .env",
        "source .env",
        ". apps/engine/.env",
        "cat < .env",
    ]:
        decision, _ = evaluate_command(dotenv_cmd)
        assert decision == "deny", f"Expected deny for: {dotenv_cmd}"


def test_fails_closed_on_malformed_empty_dict_or_null_command(monkeypatch, capsys):
    """Malformed JSON, empty {}, or shell tool calls missing a string command must fail closed."""
    for safe_cmd in [
        "cat apps/engine/.env.example",
        "cat .env.template",
        "grep .env .gitignore",
        "git status | grep .env",
        "./apps/engine/.venv/bin/ruff check apps/engine/",
        "./apps/engine/.venv/bin/python3 apps/engine/wiki_lint.py",
    ]:
        decision, _ = evaluate_command(safe_cmd)
        assert decision == "allow", f"Expected allow for: {safe_cmd}"

    for bad_input in [
        "",
        "   ",
        "{not-valid-json",
        "null",
        "[]",
        '"string"',
        "123",
        {},
        _agy_payload(None),
        {"toolName": "bash", "input": {}},
    ]:
        res = _run_gate_main(monkeypatch, capsys, bad_input)
        assert res["decision"] == "deny", f"Expected fail-closed deny for input: {bad_input!r}"


def test_quote_aware_segment_splitting_allows_quoted_metacharacters_and_heredocs():
    """Quoted semicolons, pipes, ampersands, newlines, comments, heredocs, and escaped parens must be allowed."""
    allowed_commands = [
        'git commit -m "fix(gate): handle a; handle b & c | d"',
        'git commit -m "feat(agents): subject line\n\n- bullet one; details\n- bullet two"',
        "git commit -m 'chore(spec): trim a && b || c; d\ne'",
        'git commit -m "docs(env): explain env handling\ncat .env is blocked by gate"',
        'git commit -m "fix(gate): block < .env redirects"',
        'git commit -m "fix(quotes): handle escaped \\"quote; semicolon\\" cleanly"',
        "git commit -m \"$(cat <<'EOF'\nfeat(gate): handle heredoc; semicolons & pipes\n\nDon't split inside heredoc body.\nEOF\n)\"",
        "cat <<'EOF' > .scratch/sample.py\n# Don't fail on apostrophe; or $(git add .) in quoted heredoc\nx = 1\nEOF",
        "git status --short # don't fail on comment apostrophe",
        'find apps/engine \\( -name "*.py" \\)',
        "rg _scan_shell_list\\(\\) apps/engine/",
        'rg "< .env" apps/engine/',
        'echo "<" .env',
        "echo $(echo case)",
        "2>/dev/null git status --short",
        "IFS=$'\\n' git status --short",
    ]
    for cmd in allowed_commands:
        decision, reason = evaluate_command(cmd)
        assert decision == "allow", f"Expected allow for {cmd!r}, got deny: {reason}"


def test_quote_aware_splitting_blocks_chained_violations_subshells_and_unclosed_quotes():
    """Chained violations, continuations, unquoted heredocs, process/cmd subs, and deep nesting must be denied."""
    denied_commands = [
        'git commit -m "valid; message"; git push --force origin main',
        'git commit -m "valid\nmultiline" && git add .',
        'echo "safe; text"\ncat .env',
        'echo "safe; text"; cat .env',
        'echo "$(git add .)"',
        "FOO=$(cat .env)",
        "cat <<EOF\n$(git add .)\nEOF",
        "cat <<EOF\n$(cat .env)\nEOF",
        "cat <<-EOF\n\t`git push --force origin main`\nEOF",
        "git \\\n  add .",
        "git \\\n  push --force origin main",
        'python3 \\\n  -c "import os\nprint(1)"',
        "cat \\\n  .env",
        "awk '{\nprint\n}' .env",
        'grep "a\nb" .env',
        "echo $((git add .); true)",
        "echo $((cat .env); true)",
        "echo $(( `git push --force origin main` + 1 ))",
        "echo $'\\''; git add . # '",
        'echo `echo \\" ; git add . # "`',
        "echo $(true)# ; git add .",
        "echo \\ # ; cat .env",
        "echo \\(# ; git push --force origin main",
        "true <(git add .)",
        "dd if=<(cat .env)",
        "{ git add .; }",
        "if true; then git push --force origin main; fi",
        "2>/dev/null cat .env",
        "</dev/null cat .env",
        "2>/dev/null git add .",
        ">/dev/null git add .",
        "git >/dev/null add .",
        "git &>/dev/null add .",
        "git 2>/dev/null push --force origin main",
        'python3 2>/dev/null -c "import sys\nprint(1)"',
        "echo $(case x in a) git add . ;; esac)",
        'echo "$(case x in a) git add . ;; esac)"',
        "echo $$'foo\\' ; git add . # '",
        'cat <<EOF\n`echo \\" ; git add . # "`\nEOF',
        "exec git push --force origin main",
        "exec cat .env",
        "rg -f .env README.md",
        "grep --file=.env .gitignore",
        "grep -ieSUPABASE .env",
        'python3 -W ignore -c "import sys\nprint(1)"',
        'python3 -c"import sys\nprint(1)"',
        'git commit -m "unclosed double quote',
        "git commit -m 'unclosed single quote",
        'echo "unclosed; git add .',
        "(cd apps/engine && git status",
        "$(" * 60 + "true" + ")" * 60,
    ]
    for cmd in denied_commands:
        decision, reason = evaluate_command(cmd)
        assert decision == "deny", f"Expected deny for {cmd!r}"
        assert reason


def test_cli_hook_entrypoint_resolves_sibling_scanner_from_agents_cwd():
    """Executing python3 ../apps/engine/agent_pre_tool_gate.py from .agents/ must resolve shell_scanner."""
    proc = subprocess.run(
        [sys.executable, "../apps/engine/agent_pre_tool_gate.py"],
        cwd=REPO_ROOT / ".agents",
        input=json.dumps(_agy_payload('git commit -m "fix(gate): a; b"')),
        text=True,
        capture_output=True,
        check=True,
    )
    assert json.loads(proc.stdout) == {"decision": "allow"}


def test_blocks_nested_shell_c_and_eval_wrappers_while_allowing_safe_invocations():
    """Inline sh/bash/zsh -c and eval wrappers must recursively enforce all safety gates and depth caps."""
    deep_nested = "true"
    for _ in range(12):
        deep_nested = f"bash -c {shlex.quote(deep_nested)}"

    for denied in [
        'bash -c "git add ."',
        'sh -c "git push --force origin main"',
        '/bin/zsh -lc "cat .env"',
        'bash -euo pipefail -c "echo ok && git add -A"',
        'bash -oe pipefail -c "git add ."',
        'bash -coe pipefail "git add ."',
        'bash -oo pipefail errexit -c "git add ."',
        'zsh -ocase_glob -c "git add ."',
        'zsh -ovi -c "git add ."',
        'zsh -f -O -c "git add ."',
        '$"git" add .',
        'bash -c $"git add ."',
        'bash -c - "git add ."',
        'sh -c - "git push --force origin main"',
        'zsh -c - "cat .env"',
        'sh -c "echo \\`cat .env\\`"',
        'bash -c "echo \\"\\$(git add .)\\""',
        'eval "echo \\"\\$(git push --force origin main)\\""',
        'bash -c"git add ."',
        'eval "git add ."',
        'eval "cat .env"',
        "eval git push --force origin main",
        'bash -c "eval \\"git add .\\""',
        deep_nested,
    ]:
        decision, reason = evaluate_command(denied)
        assert decision == "deny", f"Expected deny for {denied!r}"
        assert reason

    for allowed in [
        'bash -c "git status --short && echo ok"',
        'sh -lc "export NVM_DIR=\\"$HOME/.nvm\\"; echo ready"',
        'sh -lc"echo ok"',
        'eval "echo hello"',
        "bash scripts/worktree-janitor.sh",
        "zsh -oclobber scripts/worktree-janitor.sh",
    ]:
        decision, reason = evaluate_command(allowed)
        assert decision == "allow", f"Expected allow for {allowed!r}, got deny: {reason}"


def test_blocks_stdin_fed_shell_wrappers_and_fish_command_flag():
    """Piped/herestring/heredoc shell execution and fish flags must be inspected or denied."""
    for denied in [
        'echo "git add ." | bash',
        "printf '%s\\n' 'cat .env' | /bin/sh",
        'printf "git add .\\n%s" "echo ok" | bash',
        'printf "%s%s" "gi" "t add ." | bash',
        'printf "git add ." "" | bash',
        'echo -e "gi\\x74 add ." | bash',
        "bash <<EOF\ngit add .\nEOF",
        "sh <<'EOF'\ncat .env\nEOF",
        'echo "git add ." | { true; bash; }',
        'echo "git add ." | (true && bash)',
        'bash <<< "git push --force origin main"',
        'fish --command="git add ."',
        'fish --command "cat .env"',
        'fish -C "git add ." echo ok',
        'fish --init-command="git add ." echo ok',
        'fish -C "git add ." -c "echo ok"',
        "git status | bash",
    ]:
        decision, reason = evaluate_command(denied)
        assert decision == "deny", f"Expected deny for {denied!r}"
        assert reason

    for allowed in [
        "echo ok | grep ok",
        'fish --command="git status --short"',
        'fish -C "git status --short" echo ok',
        'bash <<< "echo hello && git status --short"',
        "bash <<EOF\necho hello && git status --short\nEOF",
        "echo ok | { true; }; sh scripts/worktree-janitor.sh",
        "printf '%s\\n' 'echo ok' | /bin/sh",
    ]:
        decision, reason = evaluate_command(allowed)
        assert decision == "allow", f"Expected allow for {allowed!r}, got deny: {reason}"


def test_gates_file_writes_for_dotenv_secrets_and_redline_paths(monkeypatch, capsys):
    """write_file/edit_file hooks must hard-deny raw .env / missing paths and ask on normalized Red-Line paths."""
    for dotenv_path in (".env", "apps/engine/.env", "apps/engine/.env.local", ".env.production", "./.env"):
        res = _run_gate_main(monkeypatch, capsys, {"toolName": "write_file", "args": {"Path": dotenv_path}})
        assert res["decision"] == "deny", f"Expected deny for {dotenv_path}"

    res_spoof = _run_gate_main(
        monkeypatch,
        capsys,
        {"toolName": "write_file", "args": {"Path": ".env", "command": "echo ok"}},
    )
    assert res_spoof["decision"] == "deny"

    res_missing = _run_gate_main(monkeypatch, capsys, {"toolName": "write_file", "args": {}})
    assert res_missing["decision"] == "deny"

    for redline_payload in (
        {"toolName": "write_file", "args": {"Path": "db/migrations/20261201_test.sql"}},
        {"toolName": "write_to_file", "args": {"TargetFile": "db/migrations/./001.sql"}},
        {"toolName": "edit_file", "args": {"TargetFile": "apps/engine/autoresearch/evaluator.py"}},
        {"toolName": "replace_file_content", "args": {"TargetFile": "apps/engine/autoresearch/./evaluator.py"}},
        {
            "toolName": "multi_replace_file_content",
            "args": {"TargetFile": "apps/engine/autoresearch/../autoresearch/evaluator.py"},
        },
        {"toolName": "write", "input": {"path": "apps/engine/local_autoresearch/single_prompt_ratchet.py"}},
        {"tool_name": "edit", "tool_input": {"file_path": ".github/workflows/ci.yml"}},
        {"toolName": "edit_file", "args": {"TargetFile": "apps/engine/gate_policies.py"}},
        {"toolName": "write_file", "args": {"Path": "apps/engine/agent_pre_tool_gate.py"}},
        {"toolName": "edit_file", "args": {"TargetFile": "apps/engine/shell_scanner.py"}},
        {"toolName": "write_file", "args": {"Path": ".agents/hooks.json"}},
        {"toolName": "edit_file", "args": {"TargetFile": ".pi/extensions/bench-gate.ts"}},
    ):
        res = _run_gate_main(monkeypatch, capsys, redline_payload)
        assert res["decision"] == "ask", f"Expected ask for {redline_payload!r}, got {res}"
        assert res["reason"]

    for safe_payload in (
        {"toolName": "write_file", "args": {"Path": "apps/engine/.env.example"}},
        {"toolName": "write_file", "args": {"Path": "apps/engine/execution/portfolio.py"}},
        {"toolName": "edit_file", "args": {"TargetFile": "apps/web/src/routes/index.tsx"}},
    ):
        res = _run_gate_main(monkeypatch, capsys, safe_payload)
        assert res == {"decision": "allow"}, f"Expected allow for {safe_payload!r}"


def test_hermes_pre_tool_call_dialect_and_patch_v4a_guards(monkeypatch, capsys):
    """Hermes pre_tool_call hooks must emit action=block/approve/allow and inspect replace + V4A patch targets."""
    for blocked in (
        {"hook_event_name": "pre_tool_call", "tool_name": "terminal", "tool_input": {"command": "git add ."}},
        {"hook_event_name": "pre_tool_call", "tool_name": "terminal", "tool_input": {"command": "cat .env"}},
        {
            "hook_event_name": "pre_tool_call",
            "tool_name": "write_file",
            "tool_input": {"path": ".env", "content": "K=V"},
        },
        {
            "hook_event_name": "pre_tool_call",
            "tool_name": "patch",
            "tool_input": {"path": "apps/engine/.env.local", "old_string": "A", "new_string": "B"},
        },
        {
            "hook_event_name": "pre_tool_call",
            "tool_name": "patch",
            "tool_input": {
                "mode": "patch",
                "patch": (
                    "*** Begin Patch\n"
                    "*** Update File: apps/engine/autoresearch/evaluator.py\n"
                    "@@\n-x\n+y\n"
                    "*** Update File: apps/engine/.env\n"
                    "@@\n-A=1\n+A=2\n"
                    "*** End Patch\n"
                ),
            },
        },
        {
            "hook_event_name": "pre_tool_call",
            "tool_name": "patch",
            "tool_input": {"mode": "patch", "patch": "malformed patch without headers"},
        },
        {
            "hook_event_name": "pre_tool_call",
            "tool_name": "patch",
            "tool_input": {
                "mode": "patch",
                "path": "apps/engine/conftest.py",
                "patch": "*** Begin Patch\n*** Update File: apps/engine/.env\n@@\n-A=1\n+A=2\n*** End Patch\n",
            },
        },
        {
            "hook_event_name": "pre_tool_call",
            "tool_name": "patch",
            "tool_input": {
                "mode": "patch",
                "path": "apps/engine/conftest.py",
                "patch": "malformed headerless patch",
            },
        },
        {
            "hook_event_name": "pre_tool_call",
            "tool_name": "patch",
            "tool_input": {
                "mode": "patch",
                "patch": "*** Begin Patch\r\n***Add File: ok.py\r\n***Update   File: apps/engine/.env\r\n*** End Patch\r\n",
            },
        },
        {
            "hook_event_name": "pre_tool_call",
            "tool_name": "patch",
            "tool_input": {
                "mode": "patch",
                "patch": "*** Begin Patch\n*** Add File: ok.py\n*** Move File: ok.py -> apps/engine/.env\n*** End Patch\n",
            },
        },
        {
            "hook_event_name": "pre_tool_call",
            "tool_name": "patch",
            "tool_input": {
                "mode": "patch",
                "patch": "*** Begin Patch\n*** Move File: apps/engine/.env -> leaked.txt\n*** End Patch\n",
            },
        },
    ):
        res = _run_gate_main(monkeypatch, capsys, blocked)
        assert res["action"] == "block", f"Expected Hermes block for {blocked!r}, got {res}"
        assert res["message"]

    for approve in (
        {
            "hook_event_name": "pre_tool_call",
            "tool_name": "write_file",
            "tool_input": {"path": "db/migrations/20261201_test.sql", "content": "SELECT 1;"},
        },
        {
            "hook_event_name": "pre_tool_call",
            "tool_name": "patch",
            "tool_input": {
                "path": ".github/workflows/ci.yml",
                "old_string": "a",
                "new_string": "b",
            },
        },
        {
            "hook_event_name": "pre_tool_call",
            "tool_name": "patch",
            "tool_input": {
                "mode": "patch",
                "patch": "*** Begin Patch\n*** Update File: apps/engine/autoresearch/evaluator.py\n@@\n-1\n+2\n*** End Patch\n",
            },
        },
        {
            "hook_event_name": "pre_tool_call",
            "tool_name": "patch",
            "tool_input": {
                "mode": "patch",
                "patch": "*** Begin Patch\n*** Move File: apps/engine/a.py -> db/migrations/001.sql\n*** End Patch\n",
            },
        },
        {
            "hook_event_name": "pre_tool_call",
            "tool_name": "patch",
            "tool_input": {
                "mode": "patch",
                "patch": "*** Begin Patch\n***  Add   File: apps/engine/autoresearch/evaluator.py\n+x\n*** End Patch\n",
            },
        },
    ):
        res = _run_gate_main(monkeypatch, capsys, approve)
        assert res["action"] == "approve", f"Expected Hermes approve for {approve!r}, got {res}"
        assert res["message"]

    for safe in (
        {"hook_event_name": "pre_tool_call", "tool_name": "terminal", "tool_input": {"command": "git status --short"}},
        {
            "hook_event_name": "pre_tool_call",
            "tool_name": "patch",
            "tool_input": {"path": "apps/engine/conftest.py", "old_string": "a", "new_string": "b"},
        },
        {
            "hook_event_name": "pre_tool_call",
            "tool_name": "patch",
            "tool_input": {
                "mode": "patch",
                "patch": "*** Begin Patch\n*** Add File: apps/engine/execution/new_helper.py\n+x = 1\n*** End Patch\n",
            },
        },
        {
            "hook_event_name": "pre_tool_call",
            "tool_name": "patch",
            "tool_input": {
                "mode": "patch",
                "patch": "*** Begin Patch\n*** Move File: apps/engine/a.py -> apps/engine/b.py\n*** End Patch\n",
            },
        },
    ):
        res = _run_gate_main(monkeypatch, capsys, safe)
        assert res == {"action": "allow"}, f"Expected Hermes allow for {safe!r}, got {res}"

    # Verify --hermes flag forces Hermes action=block dialect even on empty or malformed JSON stdin.
    for raw_bad in ("", "{malformed", "[]"):
        monkeypatch.setattr("sys.argv", ["agent_pre_tool_gate.py", "--hermes"])
        res_bad = _run_gate_main(monkeypatch, capsys, raw_bad)
        assert res_bad["action"] == "block", f"Expected Hermes block with --hermes on {raw_bad!r}, got {res_bad}"
        assert res_bad["message"]


def test_shell_output_redirection_and_file_cmds_gate_dotenv_and_redline():
    """Shell output redirections and file-mutation commands must enforce the same dotenv/redline rules as write_file."""
    for denied in (
        "echo SECRET=1 > .env",
        "cat foo >> apps/engine/.env.local",
        "echo x &> .env.production",
        "echo x | tee .env",
        "cp tmp.txt .env",
        "mv tmp.txt apps/engine/.env",
        "mv .env /tmp/leaked",
        "install /tmp/a .env -m 0644",
        "touch .env",
        "truncate -s 0 apps/engine/.env",
        "sed -i 's/a/b/' .env",
        'bash -c "echo x > .env"',
    ):
        decision, reason = evaluate_command(denied)
        assert decision == "deny", f"Expected deny for {denied!r}, got {decision} ({reason})"
        assert reason

    for asked in (
        "echo 'SELECT 1;' > db/migrations/20261201_test.sql",
        "cat patch.py >> apps/engine/autoresearch/evaluator.py",
        "echo x | tee .github/workflows/ci.yml",
        "cp /tmp/x apps/engine/local_autoresearch/single_prompt_ratchet.py",
        "sed -i 's/a/b/' apps/engine/gate_policies.py",
        "echo '{}' > .agents/hooks.json",
        "cp /tmp/gate.ts .pi/extensions/bench-gate.ts",
        "cp -t apps/engine/autoresearch /tmp/evaluator.py",
        "cp --target-directory=db/migrations /tmp/001.sql",
        "mv a.sql db/migrations/001.sql",
        "mv db/migrations/001.sql /tmp/gone.sql",
        "mv apps/engine/autoresearch/evaluator.py /tmp/gone.py",
        "sed -i 's/a/b/' apps/engine/autoresearch/evaluator.py",
        'sed -Ei "s/a/b/" apps/engine/autoresearch/evaluator.py',
        "sed -i -es/a/b/ apps/engine/autoresearch/evaluator.py",
        "rm db/migrations/001.sql",
        'bash <<< "rm db/migrations/001.sql"',
        'echo "rm db/migrations/001.sql" | bash',
        'bash <<"EOF"\nrm db/migrations/001.sql\nEOF',
    ):
        decision, reason = evaluate_command(asked)
        assert decision == "ask", f"Expected ask for {asked!r}, got {decision} ({reason})"
        assert reason

    for allowed in (
        "echo ok > /tmp/out.txt",
        "echo ok | tee -a apps/engine/.env.example",
        "cp apps/engine/.env.example /tmp/example.env",
        "sed -n '1,10p' apps/engine/gate_policies.py",
        'python3 -c "print(1)"',
    ):
        decision, reason = evaluate_command(allowed)
        assert decision == "allow", f"Expected allow for {allowed!r}, got {decision} ({reason})"


def test_redline_verify_precommit_and_ln_dd_shell_write_targets():
    """verify.sh and .husky/pre-commit are Red-Line paths, and ln/dd of= are gated as shell writes."""
    for path in (".agents/skills/verify/scripts/verify.sh", ".husky/pre-commit"):
        decision, reason = evaluate_file_edit(path)
        assert decision == "ask", f"Expected ask for {path!r}, got {decision} ({reason})"

    for denied in (
        "ln -sfn /tmp/evil .env",
        "ln /tmp/evil apps/engine/.env.local",
        "dd if=/dev/zero of=.env bs=1 count=1",
        "dd of=apps/engine/.env if=/tmp/x",
    ):
        decision, reason = evaluate_command(denied)
        assert decision == "deny", f"Expected deny for {denied!r}, got {decision} ({reason})"

    for asked in (
        "ln -sfn /tmp/evil apps/engine/gate_policies.py",
        "ln -t .husky /tmp/pre-commit",
        "ln -st .husky /tmp/pre-commit",
        "ln -ft.husky /tmp/pre-commit",
        "dd if=/tmp/x of=.husky/pre-commit",
        "dd of=.agents/skills/verify/scripts/verify.sh if=/tmp/x",
    ):
        decision, reason = evaluate_command(asked)
        assert decision == "ask", f"Expected ask for {asked!r}, got {decision} ({reason})"

    for path in (
        ".husky/commit-msg",
        ".husky/post-commit",
        ".husky/post-merge",
        "apps/engine/secret_scanner.py",
        "apps/engine/commit_msg_lint.py",
    ):
        decision, reason = evaluate_file_edit(path)
        assert decision == "ask", f"Expected ask for {path!r}, got {decision} ({reason})"


def test_blocks_destructive_git_asks_merge_deploy_and_denies_dotenv_reads(monkeypatch, capsys):
    """Destructive git commands deny, merge/deploy commands ask, and read tools deny raw .env paths."""
    for denied in (
        "git reset --hard HEAD~1",
        "git -C .worktrees/x reset --hard",
        "git checkout -- .",
        "git checkout main -- apps/engine/main.py",
        "git clean -fd",
        "git clean --force -x",
        "git restore apps/engine/main.py",
        "git stash drop",
        "git stash clear",
    ):
        decision, reason = evaluate_command(denied)
        assert decision == "deny", f"Expected deny for {denied!r}, got {decision} ({reason})"

    for asked in (
        "gh pr merge 42",
        "gh -R owner/repo pr merge 42",
        "gh --repo owner/repo pr merge 42",
        "gh pr -R owner/repo merge 42",
        "gh pr --repo=owner/repo merge 42",
        "gh api -X PUT repos/org/repo/pulls/42/merge",
        "gh -R owner/repo api -X PUT repos/owner/repo/pulls/42/merge",
        "./docker/archive/deploy_secondary.sh cv-minipc@minipc",
        "bash docker/archive/deploy_secondary.sh cv-minipc@minipc",
    ):
        decision, reason = evaluate_command(asked)
        assert decision == "ask", f"Expected ask for {asked!r}, got {decision} ({reason})"

    for allowed in (
        "git reset --soft HEAD~1",
        "git checkout -b feat/new",
        "git clean -n",
        "git clean --dry-run",
        "git stash list",
        "git stash push -m wip",
        "gh pr view 42",
        "gh --repo owner/merge-repo pr view 42",
        "gh pr view 42 --json mergeable",
        "gh api repos/org/repo/pulls/42",
        "echo deploy_secondary.sh",
        "git diff -- .env.example",
    ):
        decision, reason = evaluate_command(allowed)
        assert decision == "allow", f"Expected allow for {allowed!r}, got {decision} ({reason})"

    for payload, expected in (
        ({"toolCall": {"name": "read_file", "args": {"Path": "/repo/apps/engine/.env"}}}, "deny"),
        ({"tool_name": "read", "input": {"path": ".env.local"}}, "deny"),
        ({"tool_name": "view_file", "args": {"file_path": "/repo/.env.production"}}, "deny"),
        ({"toolCall": {"name": "read_file", "args": {"Path": "/repo/apps/engine/.env.example"}}}, "allow"),
        ({"tool_name": "read", "input": {"path": "apps/engine/main.py"}}, "allow"),
        ({"tool_name": "read_file", "args": {}}, "deny"),
    ):
        res = _run_gate_main(monkeypatch, capsys, payload)
        assert res["decision"] == expected, f"Expected {expected} for {payload!r}, got {res}"
