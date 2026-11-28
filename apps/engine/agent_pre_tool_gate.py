#!/usr/bin/env python3
"""Deterministic fail-closed PreToolUse safety gate for Antigravity, Pi, and Hermes.

Enforces hard boundaries from AGENTS.md before shell commands execute:
1. Blocks blanket git staging (git add -A, git add ., git add -u, git commit -a/-am).
2. Blocks git hook bypasses (--no-verify, git commit -n) and force pushes (git push --force/-f/+ref).
3. Blocks multiline inline python -c execution (requires .scratch/ scripts).
4. Blocks direct shell reads/dumps of raw .env secret files.
5. Fails closed (decision == "deny") on empty, malformed, non-dict, or unparseable shell payloads.
"""

import json
import re
import shlex
import sys
from pathlib import PurePosixPath
from typing import Any, Literal

from shell_scanner import REDIR_IN, REDIR_OUT, ScanError, scan_shell_list

Decision = Literal["allow", "deny"]
REDIR_TOKENS = {REDIR_IN, REDIR_OUT}

ENV_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=.*$", re.DOTALL)
PYTHON_BIN_RE = re.compile(r"^python3?(?:\.[0-9]+)?$")
PYTHON_C_SHORT_RE = re.compile(r"^-[bBdEhiIOPqsSuvVx]*c")
PYTHON_OPTS_WITH_ARG = {"-W", "-X", "--check-hash-based-pycs"}
LEADING_SHELL_KEYWORDS = {
    "{",
    "}",
    "!",
    "if",
    "then",
    "elif",
    "else",
    "while",
    "until",
    "do",
    "time",
    "nohup",
    "command",
    "builtin",
    "exec",
}

GIT_GLOBAL_OPTS_WITH_ARG = {"-C", "--git-dir", "--work-tree", "-c", "--exec-path", "--namespace", "--config-env"}
GIT_ADD_BLANKET_TOKEN_RE = re.compile(r"^(?:-[a-zA-Z]*[Au][a-zA-Z]*|--all|--update|\.\.?/?)$")
GIT_COMMIT_OPTS_WITH_ARG = {
    "-m",
    "--message",
    "-F",
    "--file",
    "-C",
    "--reuse-message",
    "-c",
    "--reedit-message",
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

DOTENV_EXEMPT_NAMES = {".env.example", ".env.sample", ".env.template"}
DOTENV_READERS = {"cat", "less", "more", "head", "tail", "awk", "sed", "source", ".", "dd"}
DOTENV_GREPPERS = {"grep", "egrep", "fgrep", "rg"}
GREP_LONG_ARG_OPTS = {
    "--glob",
    "--iglob",
    "--type",
    "--type-not",
    "--max-count",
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


def _split_redirections(raw_tokens: list[str]) -> tuple[list[str], list[str], bool]:
    argv: list[str] = []
    input_targets: list[str] = []
    i = 0
    while i < len(raw_tokens):
        tok = raw_tokens[i]
        if tok in REDIR_TOKENS:
            if i + 1 >= len(raw_tokens) or raw_tokens[i + 1] in REDIR_TOKENS:
                return [], [], True
            if tok == REDIR_IN:
                input_targets.append(raw_tokens[i + 1])
            i += 2
        else:
            argv.append(tok)
            i += 1
    return argv, input_targets, False


def _leading_command_index(tokens: list[str]) -> int:
    idx = 0
    while idx < len(tokens):
        tok = tokens[idx]
        if ENV_ASSIGN_RE.match(tok) or tok in LEADING_SHELL_KEYWORDS:
            idx += 1
        elif PurePosixPath(tok).name == "env":
            idx += 1
            while idx < len(tokens) and (tokens[idx].startswith("-") or ENV_ASSIGN_RE.match(tokens[idx])):
                idx += 1
        else:
            break
    return idx


def _tokenize_segment(segment: str) -> tuple[list[str], int, list[str], bool]:
    cleaned = segment.strip()
    if not cleaned:
        return [], 0, [], False
    try:
        raw_tokens = shlex.split(cleaned)
    except ValueError:
        return [], 0, [], True
    argv, input_targets, redir_failed = _split_redirections(raw_tokens)
    if redir_failed:
        return [], 0, [], True
    return argv, _leading_command_index(argv), input_targets, False


def _cmd_basename(token: str) -> str:
    return "." if token == "." else PurePosixPath(token).name


def _tokenize_git_subcommand(segment: str) -> tuple[str | None, list[str], bool]:
    tokens, idx, _, parse_failed = _tokenize_segment(segment)
    if parse_failed:
        return None, [], True
    if idx >= len(tokens) or _cmd_basename(tokens[idx]) != "git":
        return None, [], False
    idx += 1
    while idx < len(tokens):
        tok = tokens[idx]
        if tok in GIT_GLOBAL_OPTS_WITH_ARG:
            idx += 2
        elif tok.startswith("-"):
            idx += 1
        else:
            return tok, tokens[idx + 1 :], False
    return None, [], False


def _strip_opt_values(args: list[str], opts_with_arg: set[str]) -> list[str]:
    filtered: list[str] = []
    skip_next = False
    for tok in args:
        if skip_next:
            skip_next = False
        else:
            filtered.append(tok)
            skip_next = tok in opts_with_arg
    return filtered


def _check_git_segment(segment: str) -> tuple[Decision, str]:
    subcmd, raw_args, parse_failed = _tokenize_git_subcommand(segment)
    if parse_failed:
        return "deny", "Safety gate failed closed: unbalanced quotes in shell command."
    if subcmd == "add" and any(GIT_ADD_BLANKET_TOKEN_RE.match(tok) for tok in raw_args):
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
    return "allow", ""


def _is_multiline_python_c_segment(segment: str) -> bool:
    if "\n" not in segment:
        return False
    tokens, idx, _, parse_failed = _tokenize_segment(segment)
    if parse_failed:
        return True
    if idx >= len(tokens) or not PYTHON_BIN_RE.match(_cmd_basename(tokens[idx])):
        return False
    j = idx + 1
    while j < len(tokens) and tokens[j].startswith("-") and tokens[j] != "--":
        tok = tokens[j]
        if tok in PYTHON_OPTS_WITH_ARG:
            j += 2
            continue
        if not tok.startswith("--") and PYTHON_C_SHORT_RE.match(tok):
            return True
        j += 1
    return False


def _is_dotenv_token(tok: str) -> bool:
    candidate = tok.partition("=")[2] if "=" in tok else tok
    name = PurePosixPath(candidate).name
    return name not in DOTENV_EXEMPT_NAMES and (name == ".env" or (name.startswith(".env.") and len(name) > 5))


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
            if _is_dotenv_token(arg):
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
            if kind == "file_val" and _is_dotenv_token(val):
                return True
            has_pat = has_pat or kind in {"file_val", "need_file", "has_pat", "need_pat"}
            pending = "file" if kind == "need_file" else ("arg" if kind in {"need_pat", "skip_arg"} else None)
    targets = positional if has_pat else positional[1:]
    return any(_is_dotenv_token(t) for t in targets)


def _is_dotenv_dump_segment(segment: str) -> bool:
    tokens, idx, input_targets, parse_failed = _tokenize_segment(segment)
    if parse_failed or any(_is_dotenv_token(t) for t in input_targets):
        return True
    if idx >= len(tokens):
        return False
    cmd = _cmd_basename(tokens[idx])
    args = tokens[idx + 1 :]
    if cmd in DOTENV_READERS:
        return any(_is_dotenv_token(a) for a in args if not a.startswith("-"))
    return _grep_targets_dotenv(args) if cmd in DOTENV_GREPPERS else False


def evaluate_command(command_line: str) -> tuple[Decision, str]:
    """Return (decision, reason) for a shell command string."""
    if not command_line:
        return "allow", ""
    try:
        segments, _ = scan_shell_list(command_line)
    except ScanError:
        return "deny", "Safety gate failed closed: unbalanced quotes or substitution in shell command."
    for seg in segments:
        decision, reason = _check_git_segment(seg)
        if decision == "deny":
            return decision, reason
    if any(_is_multiline_python_c_segment(seg) for seg in segments):
        return "deny", PYTHON_C_REASON
    if any(_is_dotenv_dump_segment(seg) for seg in segments):
        return "deny", DOTENV_REASON
    return "allow", ""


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
        args = tool_call.get("args")
        if isinstance(args, dict) and isinstance(args.get("CommandLine"), str):
            return tool_name, args["CommandLine"]
    for container_key in ("input", "tool_input", "args", "arguments"):
        sub = payload.get(container_key)
        if isinstance(sub, dict):
            cmd = _first_str(sub, ("command", "CommandLine", "cmd"))
            if cmd is not None:
                return tool_name, cmd
    if isinstance(payload.get("command"), str):
        return tool_name or "shell", payload["command"]
    return tool_name, None


def main() -> None:
    raw_input = sys.stdin.read()
    if not raw_input.strip():
        print(json.dumps({"decision": "deny", "reason": "Safety gate failed closed: empty hook payload."}))
        return
    try:
        payload = json.loads(raw_input)
    except Exception:
        print(json.dumps({"decision": "deny", "reason": "Safety gate failed closed: malformed JSON payload."}))
        return
    if not isinstance(payload, dict) or not payload:
        print(json.dumps({"decision": "deny", "reason": "Safety gate failed closed: expected non-empty JSON object."}))
        return
    tool_name, command_line = _extract_tool_and_command(payload)
    if command_line is None:
        if tool_name is None or tool_name.lower() in SHELL_TOOL_NAMES:
            reason = "Safety gate failed closed: missing string command in shell hook payload."
            print(json.dumps({"decision": "deny", "reason": reason}))
            return
        print(json.dumps({"decision": "allow"}))
        return
    try:
        decision, reason = evaluate_command(command_line)
    except Exception:
        decision, reason = "deny", "Safety gate failed closed: internal evaluation error."
    print(json.dumps({"decision": decision, **({"reason": reason} if reason else {})}))


if __name__ == "__main__":
    main()
