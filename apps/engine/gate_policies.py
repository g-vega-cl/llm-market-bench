"""File-edit and nested shell/pipeline policy helpers for agent_pre_tool_gate."""

import json
import os
import posixpath
import re
from collections.abc import Callable
from pathlib import Path, PurePosixPath
from typing import Any, Literal

from harness_policy import (
    HIGH_RISK_PREFIXES as HIGH_RISK_PREFIXES,
)
from harness_policy import (
    MAX_LOW_RISK_PROD_FILES as MAX_LOW_RISK_PROD_FILES,
)
from harness_policy import (
    REDLINE_EXACT_SUFFIXES as REDLINE_EXACT_SUFFIXES,
)
from harness_policy import (
    REPO_ROOT as REPO_ROOT,
)
from shell_scanner import ScanError

Decision = Literal["allow", "deny", "ask"]

FILE_TOOL_NAMES = {
    "write_file",
    "edit_file",
    "write",
    "edit",
    "patch",
    "multi_edit",
    "replace_file_content",
    "multi_replace_file_content",
    "write_to_file",
}
READ_TOOL_NAMES = {"read_file", "read", "view_file"}
DESTRUCTIVE_GIT_REASON = (
    "Destructive Git Gate: Commands that discard uncommitted work, force-delete branches, or drop stashes "
    "(`reset --hard`, `checkout --`/`checkout .`/`checkout -f`, `switch -f`, `clean -f`, `restore` without "
    "`--staged`, `stash drop/clear`, `branch -D`) are prohibited."
)
MERGE_DEPLOY_REASON = (
    "Merge & Edge Deploy Gate: Explicit user approval is required before running `gh pr merge`, "
    "`gh api ...merge...`, or `deploy_secondary.sh`."
)
PATH_ARG_KEYS = ("Path", "TargetFile", "file_path", "path", "target_file", "filePath")
V4A_SINGLE_FILE_RE = re.compile(r"^\*\*\*\s*(?:(?:Update|Add|Delete)\s+File|Move\s+to):\s*(.+?)\s*$")
V4A_MOVE_FILE_RE = re.compile(r"^\*\*\*\s*Move\s+File:\s*(.+?)\s*->\s*(.+?)\s*$")
DOTENV_EXEMPT_NAMES = {".env.example", ".env.sample", ".env.template"}
REDLINE_MIGRATION_RE = re.compile(r"(?:^|/)db/migrations/[^/]+\.sql$")
REDLINE_WORKFLOW_RE = re.compile(r"(?:^|/)\.github/workflows/[^/]+\.ya?ml$")
SHELL_BIN_RE = re.compile(r"^(?:(?:ba|da|z|k|mk|a)?sh|ksh93|fish)$")
SHELL_LONG_ARG_OPTS = {"--rcfile", "--init-file"}
DYNAMIC_SHELL_VAR_RE = re.compile(r"\$[A-Za-z_{@*#?0-9]|__CMD_SUB__")


def is_dotenv_token(tok: str) -> bool:
    """Return True if token targets a raw .env secret file (excluding example/sample/template)."""
    candidate = tok.partition("=")[2] if "=" in tok else tok
    name = PurePosixPath(candidate.replace("\\", "/")).name
    return name not in DOTENV_EXEMPT_NAMES and (name == ".env" or (name.startswith(".env.") and len(name) > 5))


def iter_arg_containers(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Return ordered argument containers across Antigravity, Pi, and Hermes hook payloads."""
    containers: list[dict[str, Any]] = []
    tool_call = payload.get("toolCall")
    if isinstance(tool_call, dict) and isinstance(tool_call.get("args"), dict):
        containers.append(tool_call["args"])
    for container_key in ("input", "tool_input", "args", "arguments"):
        sub = payload.get(container_key)
        if isinstance(sub, dict):
            containers.append(sub)
    containers.append(payload)
    return containers


def _extract_v4a_targets(patch_text: str) -> list[str]:
    targets: list[str] = []
    for raw_line in patch_text.splitlines():
        line = raw_line.removesuffix("\r")
        if m_move := V4A_MOVE_FILE_RE.match(line):
            targets.extend([m_move.group(1).strip(), m_move.group(2).strip()])
        elif m_single := V4A_SINGLE_FILE_RE.match(line):
            targets.append(m_single.group(1).strip())
    return targets


def extract_file_targets(payload: dict[str, Any]) -> list[str]:
    """Extract all target file paths, including multi-file V4A patch headers; fail closed on malformed patches."""
    targets: list[str] = []
    for container in iter_arg_containers(payload):
        for key in PATH_ARG_KEYS:
            val = container.get(key)
            if isinstance(val, str):
                targets.append(val)
        patch_text = container.get("patch")
        if isinstance(patch_text, str):
            patch_targets = _extract_v4a_targets(patch_text)
            if not patch_targets:
                return []
            targets.extend(patch_targets)
    return targets


def evaluate_file_edit(file_path: str | None) -> tuple[Decision, str]:
    """Return (decision, reason) for write_file / edit_file paths."""
    if not file_path or not file_path.strip():
        return "deny", "Safety gate failed closed: missing target path in file-edit hook payload."
    normalized = posixpath.normpath(file_path.replace("\\", "/"))
    if is_dotenv_token(normalized):
        return "deny", "Secret Protection Gate: Direct writes to raw `.env` files are prohibited."
    is_redline = (
        any(normalized == suffix or normalized.endswith("/" + suffix) for suffix in REDLINE_EXACT_SUFFIXES)
        or bool(REDLINE_MIGRATION_RE.search(normalized))
        or bool(REDLINE_WORKFLOW_RE.search(normalized))
    )
    if is_redline:
        return (
            "ask",
            f"Red-Line Protected Path (AGENTS.md): Explicit user sign-off is required before modifying `{file_path}`.",
        )
    return "allow", ""


def combine_decisions(*outcomes: tuple[Decision, str]) -> tuple[Decision, str]:
    """Combine (decision, reason) pairs with precedence deny > ask > allow."""
    pending_ask: tuple[Decision, str] | None = None
    for decision, reason in outcomes:
        if decision == "deny":
            return decision, reason
        if decision == "ask" and pending_ask is None:
            pending_ask = (decision, reason)
    return pending_ask if pending_ask is not None else ("allow", "")


FREEZE_CONFIG_REL = ".scratch/freeze.json"
FREEZE_ENV_PATHS = "BENCH_FREEZE_PATHS"
FREEZE_ENV_FILE = "BENCH_FREEZE_FILE"


def normalize_freeze_prefix(raw: str) -> str | None:
    """Validate and normalize a repo-relative freeze prefix, returning None if unsafe or empty."""
    cleaned = raw.strip().replace("\\", "/")
    if not cleaned or cleaned.startswith("/"):
        return None
    norm = posixpath.normpath(cleaned).strip("/")
    if not norm or norm == "." or norm == ".." or norm.startswith("../"):
        return None
    return norm


def resolve_freeze_file() -> Path:
    """Locate the active `.scratch/freeze.json` for the current checkout or worktree."""
    override = os.environ.get(FREEZE_ENV_FILE, "").strip()
    if override:
        return Path(override)
    cwd = Path.cwd().resolve()
    for candidate in (cwd, *cwd.parents):
        if (candidate / ".git").exists():
            return candidate / FREEZE_CONFIG_REL
    return REPO_ROOT / FREEZE_CONFIG_REL


def _parse_freeze_prefixes(items: list[Any]) -> tuple[list[str] | None, str | None]:
    if not items:
        return None, "Edit Freeze Gate failed closed: freeze path list must be non-empty."
    prefixes: list[str] = []
    for item in items:
        if not isinstance(item, str):
            return None, "Edit Freeze Gate failed closed: freeze path entries must be strings."
        norm = normalize_freeze_prefix(item)
        if norm is None:
            return None, f"Edit Freeze Gate failed closed: invalid freeze prefix `{item}`."
        prefixes.append(norm)
    return prefixes, None


def _load_active_freeze(freeze_file: Path | None = None) -> tuple[list[str] | None, str | None, Path]:
    resolved_file = freeze_file if freeze_file is not None else resolve_freeze_file()
    env_raw = os.environ.get(FREEZE_ENV_PATHS, "").strip()
    if env_raw and freeze_file is None:
        raw_items = [tok for tok in re.split(r"[,:]", env_raw) if tok.strip()]
        prefixes, err = _parse_freeze_prefixes(raw_items)
        return prefixes, err, resolved_file
    if not resolved_file.exists():
        return None, None, resolved_file
    try:
        parsed = json.loads(resolved_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None, f"Edit Freeze Gate failed closed: malformed `{FREEZE_CONFIG_REL}`.", resolved_file
    if not isinstance(parsed, dict) or not isinstance(parsed.get("paths"), list):
        return None, f"Edit Freeze Gate failed closed: `{FREEZE_CONFIG_REL}` requires a `paths` list.", resolved_file
    prefixes, err = _parse_freeze_prefixes(parsed["paths"])
    return prefixes, err, resolved_file


def _relativize_for_freeze(file_path: str, freeze_file: Path) -> str:
    norm = posixpath.normpath(file_path.replace("\\", "/"))
    roots = [Path.cwd().resolve(), REPO_ROOT.resolve()]
    if freeze_file.parent.name == ".scratch":
        roots.insert(0, freeze_file.parent.parent.resolve())
    raw_path = Path(norm)
    candidate = raw_path if raw_path.is_absolute() else roots[0] / raw_path
    resolved = candidate.resolve(strict=False)
    for root in roots:
        try:
            return resolved.relative_to(root).as_posix()
        except ValueError:
            continue
    return resolved.as_posix()


def evaluate_freeze_scope(file_path: str | None) -> tuple[Decision, str]:
    """Enforce optional `/freeze` directory edit-lock (`BENCH_FREEZE_PATHS` or `.scratch/freeze.json`)."""
    prefixes, err, freeze_file = _load_active_freeze()
    if err is not None:
        return "deny", err
    if prefixes is None:
        return "allow", ""
    if not file_path or not file_path.strip():
        return "deny", "Edit Freeze Gate failed closed: missing target path."
    norm_raw = posixpath.normpath(file_path.replace("\\", "/"))
    rel = _relativize_for_freeze(file_path, freeze_file)
    resolved_freeze = freeze_file.resolve(strict=False).as_posix()
    resolved_target = (
        Path(norm_raw).resolve(strict=False).as_posix()
        if norm_raw.startswith("/")
        else (
            (freeze_file.parent.parent.resolve() if freeze_file.parent.name == ".scratch" else Path.cwd().resolve())
            / norm_raw
        )
        .resolve(strict=False)
        .as_posix()
    )
    if rel == FREEZE_CONFIG_REL or resolved_target == resolved_freeze or norm_raw == FREEZE_CONFIG_REL:
        return (
            "ask",
            f"Edit Freeze Gate: Explicit user approval is required to modify or clear `{FREEZE_CONFIG_REL}`.",
        )
    if any(rel == prefix or rel.startswith(prefix + "/") for prefix in prefixes):
        return "allow", ""
    allowed = ", ".join(f"`{p}`" for p in prefixes)
    return (
        "deny",
        f"Edit Freeze Gate: `{file_path}` is outside active freeze scope ({allowed}). "
        "Ask the user to expand or clear `/freeze` before editing outside this scope.",
    )


def evaluate_file_targets(targets: list[str]) -> tuple[Decision, str]:
    """Evaluate one or more target file paths; deny beats ask beats allow."""
    if not targets:
        return "deny", "Safety gate failed closed: missing target path in file-edit hook payload."
    return combine_decisions(
        *(evaluate_file_edit(t) for t in targets),
        *(evaluate_freeze_scope(t) for t in targets),
    )


def evaluate_file_read(targets: list[str]) -> tuple[Decision, str]:
    """Deny reads targeting raw .env files or missing paths; allow other file reads."""
    if not targets:
        return "deny", "Safety gate failed closed: missing target path in file-read hook payload."
    for target in targets:
        normalized = posixpath.normpath(target.replace("\\", "/"))
        if is_dotenv_token(normalized):
            return (
                "deny",
                "Secret Protection Gate: Reading raw `.env` files is prohibited. "
                "Inspect `apps/engine/.env.example` or `apps/engine/core/config.py` instead.",
            )
    return "allow", ""


def _has_short_flag(args: list[str], flag: str) -> bool:
    return any(t.startswith("-") and not t.startswith("--") and flag in t[1:] for t in args)


def _is_destructive_checkout(raw_args: list[str]) -> bool:
    if "--" in raw_args or "--force" in raw_args or _has_short_flag(raw_args, "f"):
        return True
    creates_branch = any(t in {"-b", "-B", "--orphan"} for t in raw_args)
    pos = [t for t in raw_args if not t.startswith("-")]
    return "." in pos or "./" in pos or (not creates_branch and len(pos) >= 2)


def _is_destructive_restore(raw_args: list[str]) -> bool:
    has_staged = "--staged" in raw_args or _has_short_flag(raw_args, "S")
    has_worktree = "--worktree" in raw_args or _has_short_flag(raw_args, "W")
    return not has_staged or has_worktree


def _is_destructive_branch(raw_args: list[str]) -> bool:
    flags = raw_args[: raw_args.index("--")] if "--" in raw_args else raw_args
    if _has_short_flag(flags, "D"):
        return True
    has_delete = "--delete" in flags or _has_short_flag(flags, "d")
    has_force = "--force" in flags or _has_short_flag(flags, "f")
    return has_delete and has_force


def check_destructive_git(subcmd: str | None, raw_args: list[str]) -> tuple[Decision, str]:
    """Deny irreversible git commands that discard uncommitted edits, force-delete branches, or drop stashes."""
    stash_pos = [t for t in raw_args if not t.startswith("-")]
    is_destructive = (
        (subcmd == "reset" and "--hard" in raw_args)
        or (subcmd == "checkout" and _is_destructive_checkout(raw_args))
        or (
            subcmd == "switch"
            and ("--force" in raw_args or "--discard-changes" in raw_args or _has_short_flag(raw_args, "f"))
        )
        or (subcmd == "restore" and _is_destructive_restore(raw_args))
        or (subcmd == "clean" and ("--force" in raw_args or _has_short_flag(raw_args, "f")))
        or (subcmd == "stash" and bool(stash_pos) and stash_pos[0] in {"drop", "clear"})
        or (subcmd == "branch" and _is_destructive_branch(raw_args))
    )
    return ("deny", DESTRUCTIVE_GIT_REASON) if is_destructive else ("allow", "")


def _strip_gh_flags(args: list[str]) -> tuple[list[str], list[str]]:
    """Strip gh repo/hostname flags, returning (positional_tokens, remaining_tokens)."""
    positional: list[str] = []
    remaining: list[str] = []
    skip_next = False
    for tok in args:
        if skip_next:
            skip_next = False
        elif tok in {"-R", "--repo", "--hostname"}:
            skip_next = True
        elif tok.startswith(("--repo=", "--hostname=")) or (tok.startswith("-R") and len(tok) > 2):
            continue
        else:
            remaining.append(tok)
            if not tok.startswith("-"):
                positional.append(tok)
    return positional, remaining


_GH_API_VALUE_OPTS = {
    "--cache",
    "--jq",
    "-q",
    "--template",
    "-t",
    "--header",
    "-H",
    "--hostname",
    "--raw-field",
    "-f",
    "--field",
    "-F",
    "--input",
    "-X",
    "--method",
    "-p",
    "--preview",
}
_GH_API_EQ_PREFIXES = (
    "--cache=",
    "--jq=",
    "--template=",
    "--header=",
    "--hostname=",
    "--raw-field=",
    "--field=",
    "--input=",
    "--method=",
    "--preview=",
)


def _is_gh_api_merge(remaining: list[str]) -> bool:
    pos: list[str] = []
    skip_next = False
    for tok in remaining:
        if skip_next:
            skip_next = False
        elif tok in _GH_API_VALUE_OPTS:
            skip_next = True
        elif tok.startswith(_GH_API_EQ_PREFIXES) or (
            tok.startswith(("-q", "-t", "-H", "-f", "-F", "-X", "-p")) and len(tok) > 2
        ):
            continue
        elif not tok.startswith("-"):
            pos.append(tok)
    return any("merge" in p.lower() for p in pos[1:])


def check_merge_or_deploy_cmd(cmd: str, args: list[str]) -> tuple[Decision, str]:
    """Require explicit user confirmation for PR merges and MiniPC edge deploys."""
    if cmd == "gh" and args:
        pos, remaining = _strip_gh_flags(args)
        if pos and pos[0] == "pr" and len(pos) >= 2 and pos[1] == "merge":
            return "ask", MERGE_DEPLOY_REASON
        if pos and pos[0] == "api" and _is_gh_api_merge(remaining):
            return "ask", MERGE_DEPLOY_REASON
    if cmd == "deploy_secondary.sh" or (
        (SHELL_BIN_RE.match(cmd) or cmd in {"source", "."})
        and any(PurePosixPath(tok).name == "deploy_secondary.sh" for tok in args if not tok.startswith("-"))
    ):
        return "ask", MERGE_DEPLOY_REASON
    if cmd == "ln":
        prefixes, err, _ = _load_active_freeze()
        if err is not None:
            return "deny", err
        if prefixes is not None:
            return (
                "ask",
                "Edit Freeze Gate: Explicit user approval is required before creating symlinks while frozen.",
            )
    return "allow", ""


_SHELL_ALL_ARGS_WRITE_CMDS = {"tee", "touch", "rm", "mv"}
_SHELL_COPY_WRITE_CMDS = {"cp", "install", "ln"}
_COPY_OPTS_WITH_ARG = {
    "-t",
    "--target-directory",
    "-S",
    "--suffix",
    "-m",
    "--mode",
    "-o",
    "--owner",
    "-g",
    "--group",
    "-Z",
    "--context",
}


def _positional_and_target_dirs(args: list[str], opts_with_arg: set[str]) -> tuple[list[str], list[str]]:
    positional: list[str] = []
    target_dirs: list[str] = []
    expect_opt: str | None = None
    after_ddash = False
    for tok in args:
        if expect_opt is not None:
            if expect_opt in {"-t", "--target-directory"}:
                target_dirs.append(tok)
            expect_opt = None
        elif after_ddash or not tok.startswith("-") or tok == "-":
            positional.append(tok)
        elif tok == "--":
            after_ddash = True
        elif tok.startswith("--target-directory="):
            target_dirs.append(tok.partition("=")[2])
        elif tok.startswith("-t") and len(tok) > 2:
            target_dirs.append(tok[2:])
        elif not tok.startswith("--") and "-t" in opts_with_arg and "t" in tok[1:]:
            _, _, rem = tok[1:].partition("t")
            if rem:
                target_dirs.append(rem)
            else:
                expect_opt = "-t"
        elif tok in opts_with_arg:
            expect_opt = tok
    return positional, target_dirs


def _sed_in_place_targets(args: list[str]) -> list[str]:
    in_place = has_script_opt = skip_next = after_ddash = False
    positional: list[str] = []
    for tok in args:
        if skip_next:
            skip_next = False
        elif after_ddash or not tok.startswith("-") or tok == "-":
            positional.append(tok)
        elif tok == "--":
            after_ddash = True
        elif tok in {"-e", "--expression", "-f", "--file"}:
            has_script_opt = True
            skip_next = True
        elif tok.startswith(("--expression=", "--file=")) or (
            not tok.startswith("--") and any(c in tok[1:] for c in ("e", "f"))
        ):
            has_script_opt = True
            if not tok.startswith("--") and "i" in tok[1:]:
                in_place = True
        elif tok.startswith("--in-place") or (not tok.startswith("--") and "i" in tok[1:]):
            in_place = True
    if not in_place:
        return []
    return positional if has_script_opt else positional[1:]


def extract_shell_write_targets(cmd: str, args: list[str], output_targets: list[str]) -> list[str]:
    """Return file paths written by output redirections or common shell file-mutation commands."""
    targets = [t for t in output_targets if t != "/dev/null" and not t.startswith("&")]
    if cmd in _SHELL_ALL_ARGS_WRITE_CMDS:
        pos, dirs = _positional_and_target_dirs(args, {"-t", "--target-directory", "-S", "--suffix"})
        targets.extend(pos)
        targets.extend(f"{d.rstrip('/')}/{PurePosixPath(p).name}" for d in dirs for p in pos)
    elif cmd == "truncate":
        pos, _ = _positional_and_target_dirs(args, {"-s", "--size", "-r", "--reference"})
        targets.extend(pos)
    elif cmd in _SHELL_COPY_WRITE_CMDS:
        pos, dirs = _positional_and_target_dirs(args, _COPY_OPTS_WITH_ARG)
        if dirs:
            targets.extend(f"{d.rstrip('/')}/{PurePosixPath(p).name}" for d in dirs for p in pos)
        elif pos:
            targets.append(pos[-1])
    elif cmd == "sed":
        targets.extend(_sed_in_place_targets(args))
    elif cmd == "dd":
        targets.extend(tok[3:] for tok in args if tok.startswith("of=") and len(tok) > 3)
    return targets


def _scan_short_shell_cluster(cmd: str, tok: str, *, has_more: bool) -> tuple[bool, str | None, int]:
    saw_c, optargs = False, 0
    for k in range(1, len(tok)):
        ch, rem = tok[k], tok[k + 1 :]
        if ch == "o" or (ch == "O" and cmd != "zsh"):
            if cmd == "zsh" and rem:
                break
            optargs += 1
        elif ch == "c" and tok[0] == "-":
            if rem and (not has_more or not rem.isalpha()):
                return True, rem, optargs
            saw_c = True
    return saw_c, None, optargs


def _step_shell_opt(cmd: str, args: list[str], j: int) -> tuple[int, bool, str | None, bool]:
    tok = args[j]
    if tok in ("--", "-"):
        return j + 1, False, None, True
    if tok in SHELL_LONG_ARG_OPTS or tok == "--command":
        if j + 2 > len(args):
            raise ScanError
        return (j + 2, tok == "--command", args[j + 1] if tok == "--command" else None, tok == "--command")
    if tok.startswith("--command="):
        return j + 1, True, tok.partition("=")[2], True
    if tok.startswith("--"):
        return j + 1, False, None, False
    if tok.startswith(("+", "-")) and len(tok) > 1:
        saw_c, inline, optargs = _scan_short_shell_cluster(cmd, tok, has_more=j + 1 < len(args))
        if j + 1 + optargs > len(args):
            raise ScanError
        return j + 1 + optargs, saw_c, inline, False
    return j, False, None, True


def _consume_fish_init_opt(args: list[str], j: int) -> tuple[int, str | None]:
    tok = args[j]
    if tok == "--init-command":
        if j + 1 >= len(args):
            raise ScanError
        return j + 2, args[j + 1]
    if tok.startswith("--init-command="):
        return j + 1, tok.partition("=")[2]
    if tok.startswith("-") and not tok.startswith("--") and "C" in tok[1:]:
        rem = tok[1:].partition("C")[2]
        if rem:
            return j + 1, rem
        if j + 1 >= len(args):
            raise ScanError
        return j + 2, args[j + 1]
    return j, None


def extract_shell_scripts(cmd: str, args: list[str]) -> list[str]:
    """Return inline scripts passed via -c/--command or fish -C/--init-command, raising ScanError if malformed."""
    scripts: list[str] = []
    saw_c, j = False, 0
    while j < len(args):
        if cmd == "fish":
            next_j, init_script = _consume_fish_init_opt(args, j)
            if init_script is not None:
                scripts.append(init_script)
                j = next_j
                continue
        j, flag_c, inline, done = _step_shell_opt(cmd, args, j)
        saw_c = saw_c or flag_c
        if inline is not None:
            scripts.append(inline)
            return scripts
        if done:
            break
    if saw_c:
        if j >= len(args):
            raise ScanError
        scripts.append(args[j])
    return scripts


def extract_echo_or_printf_payload(
    segment: str, tokenize_fn: Callable[[str], tuple[list[str], int, list[str], list[str]]]
) -> str | None:
    """Return literal script emitted by plain `echo` or single-arg `printf '%s[\\n]' <lit>`, else None."""
    tokens, idx, in_targets, herestrings = tokenize_fn(segment)
    if in_targets or herestrings or idx >= len(tokens):
        return None
    cmd = PurePosixPath(tokens[idx]).name
    args = tokens[idx + 1 :]
    if cmd == "echo":
        while args and args[0].startswith("-") and args[0] != "--" and set(args[0][1:]) <= set("neE"):
            if "e" in args[0][1:]:
                return None
            args = args[1:]
        payload = " ".join(args)
    elif cmd == "printf":
        if len(args) != 2 or args[0] not in {"%s", "%s\\n"} or "\\" in args[1]:
            return None
        payload = args[1]
    else:
        return None
    return None if DYNAMIC_SHELL_VAR_RE.search(payload) else payload


def _eval_stdin_scripts(
    stdin_bodies: list[str], eval_fn: Callable[[str, int], tuple[Decision, str]], depth: int, kind: str
) -> tuple[Decision, str]:
    outcomes: list[tuple[Decision, str]] = []
    for body in stdin_bodies:
        if DYNAMIC_SHELL_VAR_RE.search(body):
            return "deny", f"Safety gate failed closed: dynamic variable in shell {kind} is prohibited."
        outcomes.append(eval_fn(body, depth + 1))
    return combine_decisions(*outcomes)


def _eval_pipe_stdin(
    pos_idx: int,
    in_targets: list[str],
    segments: list[str],
    tokenize_fn: Callable[[str], tuple[list[str], int, list[str], list[str]]],
    eval_fn: Callable[[str, int], tuple[Decision, str]],
    depth: int,
) -> tuple[Decision, str]:
    if in_targets:
        return "deny", "Safety gate failed closed: redirected stdin into shell interpreter is prohibited."
    if pos_idx == 0:
        return "deny", "Safety gate failed closed: piped stdin into shell interpreter is prohibited."
    literal = extract_echo_or_printf_payload(segments[pos_idx - 1], tokenize_fn)
    if literal is None:
        return "deny", "Safety gate failed closed: piping non-literal stdout into a shell is prohibited."
    return eval_fn(literal, depth + 1)


def check_piped_or_herestring_shell(
    segments: list[str],
    pipe_targets: set[int],
    heredoc_stdin: dict[int, list[str]],
    tokenize_fn: Callable[[str], tuple[list[str], int, list[str], list[str]]],
    eval_fn: Callable[[str, int], tuple[Decision, str]],
    depth: int,
) -> tuple[Decision, str]:
    """Inspect shell interpreters fed via pipe (`| sh`), herestring (`<<<`), or heredoc (`<<EOF`)."""
    outcomes: list[tuple[Decision, str]] = []
    for pos_idx, seg in enumerate(segments):
        tokens, idx, in_targets, herestrings = tokenize_fn(seg)
        if idx >= len(tokens):
            continue
        cmd = "." if tokens[idx] == "." else PurePosixPath(tokens[idx]).name
        if not SHELL_BIN_RE.match(cmd):
            continue
        for kind, bodies in (("herestring", herestrings), ("heredoc", heredoc_stdin.get(pos_idx, []))):
            decision, reason = _eval_stdin_scripts(bodies, eval_fn, depth, kind)
            if decision == "deny":
                return decision, reason
            outcomes.append((decision, reason))
        if pos_idx in pipe_targets:
            decision, reason = _eval_pipe_stdin(pos_idx, in_targets, segments, tokenize_fn, eval_fn, depth)
            if decision == "deny":
                return decision, reason
            outcomes.append((decision, reason))
    return combine_decisions(*outcomes)


def build_freeze_payload(raw_paths: list[str], reason: str = "") -> tuple[dict[str, Any] | None, str]:
    """Validate repo-relative freeze prefixes and return a serializable config payload."""
    normalized: list[str] = []
    for raw in raw_paths:
        norm = normalize_freeze_prefix(raw)
        if norm is None:
            return None, f"ERROR: invalid repo-relative freeze path: {raw!r}"
        if norm not in normalized:
            normalized.append(norm)
    if not normalized:
        return None, "ERROR: provide at least one repo-relative path to freeze."
    return {"paths": normalized, "reason": reason.strip()}, ""


def _extract_cli_opt(argv: list[str], flag: str) -> tuple[str | None, list[str]]:
    if flag not in argv:
        return None, argv
    idx = argv.index(flag)
    val = argv[idx + 1] if idx + 1 < len(argv) else ""
    return val, argv[:idx] + argv[idx + 2 :]


def _run_freeze_cli(argv: list[str]) -> tuple[int, str]:
    override_str, rest = _extract_cli_opt(argv, "--freeze-file")
    if override_str == "":
        return 2, "ERROR: --freeze-file requires a path."
    explicit_file = Path(override_str) if override_str is not None else None

    if "--freeze-json" in rest:
        reason, tail = _extract_cli_opt(rest[rest.index("--freeze-json") + 1 :], "--reason")
        payload, err = build_freeze_payload(tail, reason or "")
        if payload is None:
            return 2, err
        return 0, json.dumps(payload, indent=2)

    prefixes, err, active_file = _load_active_freeze(explicit_file)
    if err is not None:
        return 1, err
    if prefixes is None:
        return 0, f"Freeze INACTIVE ({active_file} not present)"
    return 0, f"Freeze ACTIVE ({active_file}): {', '.join(prefixes)}"


if __name__ == "__main__":
    import sys

    lines_out: list[str] = []
    exit_code = 0
    if "--check-files" in sys.argv[1:]:
        lines_out = [
            p for raw in sys.stdin.read().splitlines() if (p := raw.strip()) and evaluate_file_edit(p)[0] != "allow"
        ]
    elif any(flag in sys.argv[1:] for flag in ("--freeze-json", "--freeze-status")):
        exit_code, msg = _run_freeze_cli(sys.argv[1:])
        lines_out = [msg]
    if lines_out:
        print("\n".join(lines_out))
    if exit_code:
        raise SystemExit(exit_code)
