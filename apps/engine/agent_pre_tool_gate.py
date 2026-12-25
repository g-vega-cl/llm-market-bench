#!/usr/bin/env python3
"""Deterministic fail-closed PreToolUse safety gate for Antigravity, Pi, and Hermes."""

import json
import posixpath
import re
import sys
from pathlib import PurePosixPath
from typing import Any

from gate_policies import (
    FILE_TOOL_NAMES,
    READ_TOOL_NAMES,
    Decision,
    check_destructive_git,
    check_merge_or_deploy_cmd,
    check_piped_or_herestring_shell,
    combine_decisions,
    evaluate_file_read,
    evaluate_file_targets,
    extract_file_targets,
    extract_shell_scripts,
    extract_shell_write_targets,
    is_dotenv_token,
    iter_arg_containers,
)
from shell_scanner import REDIR_HERESTRING, REDIR_IN, REDIR_OUT, ScanError, scan_shell_inputs, split_shell_words

REDIR_TOKENS = {REDIR_IN, REDIR_OUT, REDIR_HERESTRING}
MAX_EVAL_DEPTH = 8

ENV_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=.*$", re.DOTALL)
PYTHON_BIN_RE = re.compile(r"^python3?(?:\.[0-9]+)?$")
PYTHON_C_SHORT_RE = re.compile(r"^-[bBdEhiIOPqsSuvVx]*c")
PYTHON_OPTS_WITH_ARG = {"-W", "-X", "--check-hash-based-pycs"}
SHELL_BIN_RE = re.compile(r"^(?:(?:ba|da|z|k|mk|a)?sh|ksh93|fish)$")
LEADING_SHELL_KEYWORDS = {"{", "}", "!", "if", "then", "elif", "else", "while", "until", "do"} | {
    "time",
    "nohup",
    "command",
    "builtin",
    "exec",
}

GIT_GLOBAL_OPTS_WITH_ARG = {"-C", "--git-dir", "--work-tree", "-c", "--exec-path", "--namespace", "--config-env"}
GIT_ADD_BLANKET_TOKEN_RE = re.compile(r"^(?:-[a-zA-Z]*[Au][a-zA-Z]*|--all|--update|\.\.?/?)$")
GIT_ADD_MAGIC_PREFIX_RE = re.compile(r"^:(?:\([^)]*\)|[/!^]+)")
GIT_COMMIT_OPTS_WITH_ARG = {"-m", "--message", "-F", "--file", "-C", "--reuse-message", "-c", "--reedit-message"} | {
    "--author",
    "--date",
    "--cleanup",
    "--untracked-files",
}
GIT_COMMIT_ALL_TOKEN_RE = re.compile(r"^(?:-[a-zA-Z]*a[a-zA-Z]*|--all)$")
GIT_COMMIT_NO_VERIFY_TOKEN_RE = re.compile(r"^(?:-[a-zA-Z]*n[a-zA-Z]*|--no-verify)$")
GIT_PUSH_OPTS_WITH_ARG = {"--repo", "--receive-pack", "--exec", "-o", "--push-option"}
GIT_PUSH_FORBIDDEN_TOKEN_RE = re.compile(
    r"^(?:-[a-zA-Z]*f[a-zA-Z]*|--force|--force-with-lease(?:=\S+)?|--force-if-includes|--no-verify|\+\S+)$"
)

DOTENV_READERS = {
    "cat",
    "less",
    "more",
    "head",
    "tail",
    "awk",
    "sed",
    "source",
    ".",
    "dd",
    "base64",
    "strings",
    "xxd",
    "nl",
    "tac",
    "sort",
    "cut",
    "diff",
}
WRAPPER_OPTS_WITH_ARG = {
    "sudo": {
        "-u",
        "--user",
        "-g",
        "--group",
        "-C",
        "--close-from",
        "-D",
        "--chdir",
        "-R",
        "--chroot",
        "-T",
        "--command-timeout",
        "-h",
        "--host",
        "-p",
        "--prompt",
        "-r",
        "--role",
        "-t",
        "--type",
        "-U",
        "--other-user",
    },
    "nice": {"-n", "--adjustment"},
    "ionice": {"-c", "-n", "-p", "-P", "-u"},
    "timeout": {"-k", "--kill-after", "-s", "--signal"},
    "stdbuf": {"-i", "-o", "-e", "--input", "--output", "--error"},
    "setsid": set(),
    "xargs": {"-I", "-L", "-l", "-n", "-P", "-s", "-d", "-E", "-a", "-R", "-S"},
}
PYTHON_DOTENV_READ_RE = re.compile(
    r"""\b(?:open|Path|os\.open)\s*\([^)]*\.env(?:\.(?!(?:example|sample|template)\b)[A-Za-z0-9_-]+)?(?=["'\s,/)])""",
    re.IGNORECASE,
)
DOTENV_GREPPERS = {"grep", "egrep", "fgrep", "rg"}
GREP_LONG_ARG_OPTS = {"--glob", "--iglob", "--type", "--type-not", "--max-count"} | {
    "--context",
    "--after-context",
    "--before-context",
}
SHELL_TOOL_NAMES = {"run_command", "bash", "terminal", "shell", "exec"}

BLANKET_STAGE_REASON = (
    "Targeted Git Staging Mandate (AGENTS.md): Blanket staging (`git add -A`, `git add .`, "
    "`git add -u`, `git commit -a`) is prohibited. Stage only task-specific files (`git add <file1> <file2>`)."
)
HOOK_OR_FORCE_REASON = (
    "Git Hook & Branch Safety Gate (AGENTS.md): Bypassing hooks (`--no-verify`, `commit -n`) "
    "and force-pushing (`git push --force`, `-f`, `+ref`) are prohibited."
)
PYTHON_C_REASON = (
    "File-Based Python Execution Mandate (AGENTS.md): Multiline inline `python3 -c` is prohibited. "
    "Write a temporary script to `.scratch/<name>.py` and run `./apps/engine/.venv/bin/python3 .scratch/<name>.py`."
)
DOTENV_REASON = (
    "Secret Protection Gate: Dumping raw `.env` files is prohibited. "
    "Inspect `apps/engine/.env.example` or `apps/engine/core/config.py` instead."
)


def _split_redirections(raw_tokens: list[str]) -> tuple[list[str], list[str], list[str], list[str]]:
    argv, input_targets, output_targets, herestrings, i = [], [], [], [], 0
    while i < len(raw_tokens):
        tok = raw_tokens[i]
        if tok in REDIR_TOKENS:
            if i + 1 >= len(raw_tokens) or raw_tokens[i + 1] in REDIR_TOKENS:
                raise ScanError
            if tok == REDIR_IN:
                input_targets.append(raw_tokens[i + 1])
            elif tok == REDIR_OUT:
                output_targets.append(raw_tokens[i + 1])
            elif tok == REDIR_HERESTRING:
                herestrings.append(raw_tokens[i + 1])
            i += 2
        else:
            argv.append(tok)
            i += 1
    return argv, input_targets, output_targets, herestrings


def _skip_wrapper_args(cmd: str, tokens: list[str], idx: int) -> int:
    opts_with_arg = WRAPPER_OPTS_WITH_ARG[cmd]
    idx += 1
    while idx < len(tokens):
        tok = tokens[idx]
        if tok == "--":
            idx += 1
            break
        if tok in opts_with_arg:
            idx += 2
        elif tok.startswith("-") and tok != "-" or cmd == "sudo" and ENV_ASSIGN_RE.match(tok):
            idx += 1
        else:
            break
    if cmd == "timeout" and idx < len(tokens):
        idx += 1
    return idx


def _leading_command_index(tokens: list[str]) -> int:
    idx = 0
    while idx < len(tokens):
        tok = tokens[idx]
        base = PurePosixPath(tok).name
        if ENV_ASSIGN_RE.match(tok) or tok in LEADING_SHELL_KEYWORDS:
            idx += 1
        elif base == "env":
            idx += 1
            while idx < len(tokens) and (tokens[idx].startswith("-") or ENV_ASSIGN_RE.match(tokens[idx])):
                idx += 1
        elif base in WRAPPER_OPTS_WITH_ARG:
            idx = _skip_wrapper_args(base, tokens, idx)
        else:
            break
    return idx


def _tokenize_segment(segment: str) -> tuple[list[str], int, list[str], list[str]]:
    cleaned = segment.strip()
    if not cleaned:
        return [], 0, [], []
    argv, input_targets, _, herestrings = _split_redirections(split_shell_words(cleaned))
    return argv, _leading_command_index(argv), input_targets, herestrings


def _check_shell_file_mutations(segments: list[str]) -> tuple[Decision, str]:
    targets: list[str] = []
    for seg in segments:
        cleaned = seg.strip()
        if not cleaned:
            continue
        argv, _, output_targets, _ = _split_redirections(split_shell_words(cleaned))
        idx = _leading_command_index(argv)
        cmd = _cmd_basename(argv[idx]) if idx < len(argv) else ""
        args = argv[idx + 1 :] if idx < len(argv) else []
        targets.extend(extract_shell_write_targets(cmd, args, output_targets))
    return evaluate_file_targets(targets) if targets else ("allow", "")


def _cmd_basename(token: str) -> str:
    return "." if token == "." else PurePosixPath(token).name


def _extract_nested_scripts(segment: str) -> list[str]:
    tokens, idx, _, _ = _tokenize_segment(segment)
    if idx >= len(tokens):
        return []
    cmd = _cmd_basename(tokens[idx])
    rest = tokens[idx + 1 :]
    if cmd == "eval":
        if rest and rest[0] == "--":
            rest = rest[1:]
        return [" ".join(rest)] if rest else []
    return extract_shell_scripts(cmd, rest) if SHELL_BIN_RE.match(cmd) else []


def _tokenize_git_subcommand(segment: str) -> tuple[str | None, list[str]]:
    tokens, idx, _, _ = _tokenize_segment(segment)
    if idx >= len(tokens) or _cmd_basename(tokens[idx]) != "git":
        return None, []
    idx += 1
    while idx < len(tokens):
        tok = tokens[idx]
        if tok in GIT_GLOBAL_OPTS_WITH_ARG:
            idx += 2
        elif tok.startswith("-"):
            idx += 1
        else:
            return tok, tokens[idx + 1 :]
    return None, []


def _strip_opt_values(args: list[str], opts_with_arg: set[str]) -> list[str]:
    filtered, skip_next = [], False
    for tok in args:
        if skip_next:
            skip_next = False
        else:
            filtered.append(tok)
            skip_next = tok in opts_with_arg
    return filtered


def _is_blanket_git_add_token(tok: str) -> bool:
    if GIT_ADD_BLANKET_TOKEN_RE.match(tok):
        return True
    if tok == "--":
        return False
    candidate = tok
    if candidate.startswith(":"):
        if candidate.startswith((":!", ":^")):
            return True
        magic_match = GIT_ADD_MAGIC_PREFIX_RE.match(candidate)
        if not magic_match:
            return candidate == ":"
        magic = magic_match.group(0)
        if "!" in magic or "^" in magic or "exclude" in magic.lower():
            return True
        candidate = candidate[magic_match.end() :]
        if not candidate:
            return True
    cleaned = candidate.lstrip("./")
    if cleaned in {"", "*", "**"} or set(cleaned) <= {"*", "/"}:
        return True
    return posixpath.normpath(candidate) in {".", "..", "/"}


def _check_git_segment(segment: str) -> tuple[Decision, str]:
    subcmd, raw_args = _tokenize_git_subcommand(segment)
    if subcmd in {"add", "stage"} and any(_is_blanket_git_add_token(tok) for tok in raw_args):
        return "deny", BLANKET_STAGE_REASON
    if subcmd == "commit":
        args = _strip_opt_values(raw_args, GIT_COMMIT_OPTS_WITH_ARG)
        if any(GIT_COMMIT_ALL_TOKEN_RE.match(tok) for tok in args):
            return "deny", BLANKET_STAGE_REASON
        if any(GIT_COMMIT_NO_VERIFY_TOKEN_RE.match(tok) for tok in args):
            return "deny", HOOK_OR_FORCE_REASON
    if subcmd == "push":
        args = _strip_opt_values(raw_args, GIT_PUSH_OPTS_WITH_ARG)
        if any(GIT_PUSH_FORBIDDEN_TOKEN_RE.match(tok) for tok in args):
            return "deny", HOOK_OR_FORCE_REASON
    return check_destructive_git(subcmd, raw_args)


def _check_merge_or_deploy_segments(segments: list[str]) -> tuple[Decision, str]:
    outcomes = []
    for seg in segments:
        tokens, idx, _, _ = _tokenize_segment(seg)
        if idx < len(tokens):
            outcomes.append(check_merge_or_deploy_cmd(_cmd_basename(tokens[idx]), tokens[idx + 1 :]))
    return combine_decisions(*outcomes)


def _extract_python_c_script(tokens: list[str], idx: int) -> str | None:
    if idx >= len(tokens) or not PYTHON_BIN_RE.match(_cmd_basename(tokens[idx])):
        return None
    j = idx + 1
    while j < len(tokens) and tokens[j].startswith("-") and tokens[j] != "--":
        tok = tokens[j]
        if tok in PYTHON_OPTS_WITH_ARG:
            j += 2
            continue
        if not tok.startswith("--") and PYTHON_C_SHORT_RE.match(tok):
            rem = tok[tok.index("c") + 1 :]
            if rem:
                return rem
            return tokens[j + 1] if j + 1 < len(tokens) else ""
        j += 1
    return None


def _is_multiline_python_c_segment(segment: str) -> bool:
    if "\n" not in segment:
        return False
    tokens, idx, _, _ = _tokenize_segment(segment)
    return _extract_python_c_script(tokens, idx) is not None


def _classify_grep_short_flag(arg: str) -> tuple[str, str]:
    for idx, ch in enumerate(arg[1:], start=1):
        rest = arg[idx + 1 :]
        if ch == "f":
            return ("file_val", rest) if rest else ("need_file", "")
        if ch == "e":
            return ("has_pat", "") if rest else ("need_pat", "")
        if ch in "mABCgtT":
            return ("none", "") if rest else ("skip_arg", "")
    return ("none", "")


def _classify_grep_opt(arg: str) -> tuple[str, str]:
    if arg == "--file":
        return ("need_file", "")
    if arg.startswith("--file="):
        return ("file_val", arg.partition("=")[2])
    if arg == "--regexp":
        return ("need_pat", "")
    if arg.startswith("--regexp="):
        return ("has_pat", "")
    if arg in GREP_LONG_ARG_OPTS:
        return ("skip_arg", "")
    return ("none", "") if arg.startswith("--") else _classify_grep_short_flag(arg)


def _grep_targets_dotenv(args: list[str]) -> bool:
    has_pat = after_ddash = False
    pending: str | None = None
    positional: list[str] = []
    for arg in args:
        if pending == "file":
            if is_dotenv_token(arg):
                return True
            pending = None
        elif pending is not None:
            pending = None
        elif after_ddash or not arg.startswith("-") or arg == "-":
            positional.append(arg)
        elif arg == "--":
            after_ddash = True
        else:
            kind, val = _classify_grep_opt(arg)
            if kind == "file_val" and is_dotenv_token(val):
                return True
            has_pat = has_pat or kind in {"file_val", "need_file", "has_pat", "need_pat"}
            pending = "file" if kind == "need_file" else ("arg" if kind in {"need_pat", "skip_arg"} else None)
    targets = positional if has_pat else positional[1:]
    return any(is_dotenv_token(t) for t in targets)


def _is_dotenv_dump_segment(segment: str) -> bool:
    tokens, idx, input_targets, _ = _tokenize_segment(segment)
    if any(is_dotenv_token(t) for t in input_targets):
        return True
    if idx >= len(tokens):
        return False
    cmd = _cmd_basename(tokens[idx])
    args = tokens[idx + 1 :]
    if cmd in DOTENV_READERS:
        return any(is_dotenv_token(a) for a in args if not a.startswith("-"))
    if (py_script := _extract_python_c_script(tokens, idx)) is not None:
        return bool(PYTHON_DOTENV_READ_RE.search(py_script))
    return _grep_targets_dotenv(args) if cmd in DOTENV_GREPPERS else False


def _evaluate_nested_segments(segments: list[str], depth: int) -> tuple[Decision, str]:
    outcomes = [
        evaluate_command(nested_script, _depth=depth + 1)
        for seg in segments
        for nested_script in _extract_nested_scripts(seg)
    ]
    return combine_decisions(*outcomes)


def evaluate_command(command_line: str, *, _depth: int = 0) -> tuple[Decision, str]:
    """Return (decision, reason) for a shell command string."""
    if not command_line:
        return "allow", ""
    if _depth > MAX_EVAL_DEPTH:
        return "deny", "Safety gate failed closed: excessive nested shell evaluation depth."
    try:
        segments, pipe_targets, heredoc_stdin = scan_shell_inputs(command_line)
        for seg in segments:
            decision, reason = _check_git_segment(seg)
            if decision == "deny":
                return decision, reason
        if any(_is_multiline_python_c_segment(seg) for seg in segments):
            return "deny", PYTHON_C_REASON
        if any(_is_dotenv_dump_segment(seg) for seg in segments):
            return "deny", DOTENV_REASON
        return combine_decisions(
            _check_merge_or_deploy_segments(segments),
            _check_shell_file_mutations(segments),
            check_piped_or_herestring_shell(
                segments,
                pipe_targets,
                heredoc_stdin,
                _tokenize_segment,
                lambda s, d: evaluate_command(s, _depth=d),
                _depth,
            ),
            _evaluate_nested_segments(segments, _depth),
        )
    except ScanError:
        return "deny", "Safety gate failed closed: unbalanced quotes or malformed shell command."


def _first_str(mapping: dict[str, Any], keys: tuple[str, ...]) -> str | None:
    for key in keys:
        if isinstance(mapping.get(key), str):
            return mapping[key]
    return None


def _extract_tool_and_command(payload: dict[str, Any]) -> tuple[str | None, str | None]:
    tool_name = _first_str(payload, ("toolName", "tool_name", "name"))
    tool_call = payload.get("toolCall")
    if isinstance(tool_call, dict):
        tool_name = _first_str(tool_call, ("name",)) or tool_name
    for container in iter_arg_containers(payload):
        if container is payload:
            break
        cmd = _first_str(container, ("command", "CommandLine", "cmd"))
        if cmd is not None:
            return tool_name, cmd
    if isinstance(payload.get("command"), str):
        return tool_name or "shell", payload["command"]
    return tool_name, None


def _emit(decision: Decision, reason: str = "", *, hermes: bool = False) -> None:
    if hermes:
        action = {"deny": "block", "ask": "approve", "allow": "allow"}[decision]
        print(json.dumps({"action": action, **({"message": reason} if reason else {})}))
        return
    print(json.dumps({"decision": decision, **({"reason": reason} if reason else {})}))


def main() -> None:
    hermes_cli = "--hermes" in sys.argv[1:]
    raw_input = sys.stdin.read()
    if not raw_input.strip():
        return _emit("deny", "Safety gate failed closed: empty hook payload.", hermes=hermes_cli)
    try:
        payload = json.loads(raw_input)
    except Exception:
        return _emit("deny", "Safety gate failed closed: malformed JSON payload.", hermes=hermes_cli)
    if not isinstance(payload, dict) or not payload:
        return _emit("deny", "Safety gate failed closed: expected non-empty JSON object.", hermes=hermes_cli)
    hermes = hermes_cli or payload.get("hook_event_name") == "pre_tool_call"
    tool_name, command_line = _extract_tool_and_command(payload)
    if tool_name and tool_name.lower() in FILE_TOOL_NAMES:
        decision, reason = evaluate_file_targets(extract_file_targets(payload))
        return _emit(decision, reason, hermes=hermes)
    if tool_name and tool_name.lower() in READ_TOOL_NAMES:
        decision, reason = evaluate_file_read(extract_file_targets(payload))
        return _emit(decision, reason, hermes=hermes)
    if command_line is None:
        if tool_name is None or tool_name.lower() in SHELL_TOOL_NAMES:
            return _emit(
                "deny", "Safety gate failed closed: missing string command in shell hook payload.", hermes=hermes
            )
        return _emit("allow", hermes=hermes)
    try:
        decision, reason = evaluate_command(command_line)
    except Exception:
        decision, reason = "deny", "Safety gate failed closed: internal evaluation error."
    _emit(decision, reason, hermes=hermes)


if __name__ == "__main__":
    main()
