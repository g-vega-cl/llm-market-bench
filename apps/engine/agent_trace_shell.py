"""Read-only shell command classification helpers for Layer 4 trace evaluation."""

from __future__ import annotations

import re
from collections.abc import Callable

from agent_pre_tool_gate import (
    GIT_GLOBAL_OPTS_WITH_ARG,
    _cmd_basename,
    _leading_command_index,
    _split_redirections,
)
from shell_scanner import ScanError, scan_shell_inputs, split_shell_words

READ_ONLY_CMDS = frozenset(
    {
        "cd",
        "ls",
        "cat",
        "head",
        "tail",
        "grep",
        "egrep",
        "fgrep",
        "rg",
        "wc",
        "pwd",
        "stat",
        "file",
        "which",
        "echo",
        "printf",
        "qmd",
        "tr",
        "cut",
        "diff",
        "readlink",
        "realpath",
        "dirname",
        "basename",
        "true",
        "false",
    }
)
FIND_MUTATING_FLAGS = frozenset(
    {"-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fprint0", "-fprintf", "-fls"}
)
GIT_READ_ONLY_SUBCMDS = frozenset({"status", "log", "diff", "show", "rev-parse", "describe", "ls-files"})
GIT_BRANCH_READ_ONLY_FLAGS = frozenset(
    {"-a", "--all", "-r", "--remotes", "-l", "--list", "-v", "-vv", "--verbose", "--show-current"}
)
SED_PRINT_EXPR_RE = re.compile(r"^\s*(?:\d+|\$)(?:,(?:\d+|\$))?p(?:\s*;\s*(?:\d+|\$)(?:,(?:\d+|\$))?p)*\s*$")


def _is_read_only_git(args: list[str]) -> bool:
    idx = 0
    while idx < len(args):
        tok = args[idx]
        if tok == "--":
            return False
        if tok in GIT_GLOBAL_OPTS_WITH_ARG:
            idx += 2
        elif tok.startswith("-"):
            idx += 1
        else:
            sub_args = args[idx + 1 :]
            if tok in GIT_READ_ONLY_SUBCMDS:
                return not any(a == "--output" or a.startswith("--output=") for a in sub_args)
            if tok == "worktree":
                return sub_args[:1] == ["list"]
            if tok == "branch":
                return all(a in GIT_BRANCH_READ_ONLY_FLAGS or a.startswith(("--format=", "--sort=")) for a in sub_args)
            return False
    return False


def _is_read_only_sed(args: list[str]) -> bool:
    quiet, exprs, files_or_script, i = False, [], [], 0
    while i < len(args):
        tok = args[i]
        if tok in {"-n", "--quiet", "--silent"}:
            quiet = True
            i += 1
        elif tok in {"-e", "--expression"}:
            if i + 1 >= len(args):
                return False
            exprs.append(args[i + 1])
            i += 2
        elif tok.startswith("--expression="):
            exprs.append(tok.partition("=")[2])
            i += 1
        elif tok in {"-E", "-r", "--regexp-extended"}:
            i += 1
        elif tok.startswith("-"):
            return False
        else:
            files_or_script = args[i:]
            break
    if not quiet:
        return False
    if exprs:
        return all(SED_PRINT_EXPR_RE.match(e) for e in exprs)
    return bool(files_or_script) and bool(SED_PRINT_EXPR_RE.match(files_or_script[0]))


def _is_read_only_invocation(cmd_name: str, args: list[str], *, is_safe_status_script: Callable[[str], bool]) -> bool:
    if cmd_name == "rg" and any(a == "--pre" or a.startswith("--pre=") for a in args):
        return False
    if cmd_name in READ_ONLY_CMDS:
        return True
    if cmd_name == "git":
        return _is_read_only_git(args)
    if cmd_name == "find":
        return not any(a in FIND_MUTATING_FLAGS for a in args)
    if cmd_name == "sed":
        return _is_read_only_sed(args)
    if cmd_name in {"python", "python3"}:
        return len(args) >= 2 and is_safe_status_script(args[0]) and "--status" in args[1:]
    return False


def _is_read_only_segment(segment: str, *, is_safe_status_script: Callable[[str], bool]) -> bool:
    cleaned = segment.strip()
    if not cleaned:
        return True
    argv, _, output_targets, herestrings = _split_redirections(split_shell_words(cleaned))
    if output_targets or herestrings:
        return False
    idx = _leading_command_index(argv)
    if idx >= len(argv):
        return False
    return _is_read_only_invocation(
        _cmd_basename(argv[idx]), argv[idx + 1 :], is_safe_status_script=is_safe_status_script
    )


def is_read_only_shell_cmd(cmd: str, *, is_safe_status_script: Callable[[str], bool]) -> bool:
    """Return True when every shell pipeline/substitution segment is strictly read-only."""
    if not cmd or not cmd.strip():
        return False
    try:
        segments, _, heredoc_stdin = scan_shell_inputs(cmd)
        if heredoc_stdin:
            return False
        non_empty = [seg for seg in segments if seg.strip()]
        return bool(non_empty) and all(
            _is_read_only_segment(seg, is_safe_status_script=is_safe_status_script) for seg in non_empty
        )
    except ScanError:
        return False
