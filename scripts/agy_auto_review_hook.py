#!/usr/bin/env python3
"""Antigravity Stop hook: automatic post-edit gate, skeptic-guarded review, and Red-lane swarm.

Runs on Antigravity `Stop` events (`terminationReason == "NO_TOOL_CALL"`):
1. Fast no-op (`{}`) in <50ms when `continuationActive` is true, no source files changed,
   or the current diff hash was already reviewed in this conversation.
2. Green-lane diffs: `forma gate` + single-shot default-to-pass `forma review` (with built-in
   Cold Skeptic on reject).
3. Red-lane diffs (>2 prod source files or high-risk paths): automatically escalates to
   `scripts/swarm_orchestrator.py review --workers 3` (proof-of-bug gate + Cold Skeptic).
4. Emits `{"decision": "continue", "reason": ...}` ONLY when a proven defect survives.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

_DEFAULT_HIGH_RISK_MARKERS: tuple[str, ...] = (
    "db/migrations/",
    "/execution/",
    "/trading/",
    "/autoresearch/",
    "packages/config/",
    "apps/web/src/routes/",
    ".github/workflows/",
    ".husky/",
    ".pi/extensions/",
    ".agents/hooks.json",
    ".agents/harness-policy.json",
    "harness_policy.py",
    "gate_policies.py",
    "agent_pre_tool_gate.py",
)
_POLICY_JSON = Path(__file__).resolve().parent.parent / ".agents" / "harness-policy.json"


def _load_policy_settings() -> tuple[tuple[str, ...], int]:
    try:
        raw = json.loads(_POLICY_JSON.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return _DEFAULT_HIGH_RISK_MARKERS, 2
    markers_raw = raw.get("high_risk_hook_markers") if isinstance(raw, dict) else None
    markers = (
        tuple(markers_raw)
        if isinstance(markers_raw, list) and markers_raw and all(isinstance(x, str) for x in markers_raw)
        else _DEFAULT_HIGH_RISK_MARKERS
    )
    max_raw = raw.get("max_low_risk_prod_files") if isinstance(raw, dict) else None
    max_prod = max_raw if isinstance(max_raw, int) and max_raw >= 1 else 2
    return markers, max_prod


HIGH_RISK_MARKERS, MAX_LOW_RISK_PROD_FILES = _load_policy_settings()

SOURCE_EXTS = frozenset({".py", ".ts", ".tsx", ".js", ".jsx", ".rs"})
EDIT_TOOL_NAMES = frozenset({"edit_file", "write_file", "multi_edit", "write", "edit", "patch"})
DEFAULT_FORMA_BIN = Path.home() / "Documents" / "Code" / "forma" / "target" / "release" / "forma"

# Worst-case sequential budget (10 + 55 + 135 = 200s) stays strictly inside the 240s Stop hook cap.
FORMA_GATE_TIMEOUT_S = 10
FORMA_REVIEW_INNER_TIMEOUT_S = 45
FORMA_REVIEW_SUBPROC_TIMEOUT_S = 55
RED_LANE_SWARM_INNER_TIMEOUT_S = 95
RED_LANE_SWARM_SUBPROC_TIMEOUT_S = 135


def _is_source_path(rel: str) -> bool:
    return Path(rel).suffix.lower() in SOURCE_EXTS


def _is_test_path(rel: str) -> bool:
    lower = rel.lower()
    name = Path(lower).name
    return (
        name.startswith("test_")
        or name.endswith(("_test.py", "_test.rs"))
        or ".test." in name
        or ".spec." in name
        or "/tests/" in lower
        or "/__tests__/" in lower
    )


def classify_blast_radius(files: list[str]) -> str:
    """Return 'red' for >2 prod source files or high-risk paths, else 'green'."""
    prod_count = 0
    for rel in files:
        lower = rel.lower()
        if any(marker in lower for marker in HIGH_RISK_MARKERS):
            return "red"
        if _is_source_path(rel) and not _is_test_path(rel):
            prod_count += 1
    return "red" if prod_count > MAX_LOW_RISK_PROD_FILES else "green"


def _extract_edited_paths_from_transcript(transcript_path: str | None) -> list[Path]:
    """Scan recent transcript tail for file paths edited in the current turn."""
    if not transcript_path:
        return []
    path = Path(transcript_path)
    if not path.is_file():
        return []
    try:
        raw = path.read_bytes()[-65_536:].decode("utf-8", errors="replace")
    except OSError:
        return []

    lines = raw.splitlines()
    start_idx = 0
    for idx, line in enumerate(lines):
        if '"USER_REQUEST"' in line or '"role":"user"' in line or '"role": "user"' in line:
            start_idx = idx

    found: list[Path] = []
    seen: set[str] = set()
    path_re = re.compile(r'"(?:Path|file_path|path|TargetFile)"\s*:\s*"(/[^"]+)"')
    for line in lines[start_idx:]:
        if not any(tool in line for tool in EDIT_TOOL_NAMES):
            continue
        for match in path_re.finditer(line):
            candidate = match.group(1)
            if candidate not in seen and _is_source_path(candidate):
                seen.add(candidate)
                found.append(Path(candidate))
    return found


def _git_toplevel(directory: Path) -> Path | None:
    proc = subprocess.run(
        ["git", "-C", str(directory), "rev-parse", "--show-toplevel"],
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )
    if proc.returncode != 0:
        return None
    out = proc.stdout.strip()
    return Path(out) if out else None


def resolve_target_repo(payload: dict[str, Any]) -> Path | None:
    """Resolve the git checkout (worktree or main workspace) edited in this turn."""
    transcript_raw = payload.get("transcriptPath")
    has_transcript = isinstance(transcript_raw, str) and Path(transcript_raw).is_file()
    if has_transcript:
        edited = _extract_edited_paths_from_transcript(transcript_raw)
        if not edited:
            return None
        for file_path in reversed(edited):
            if file_path.parent.exists():
                top = _git_toplevel(file_path.parent)
                if top is not None:
                    return top
        return None

    cwd_raw = payload.get("cwd")
    if isinstance(cwd_raw, str) and cwd_raw.strip():
        top = _git_toplevel(Path(cwd_raw))
        if top is not None:
            return top

    workspaces = payload.get("workspacePaths")
    if isinstance(workspaces, list) and workspaces:
        top = _git_toplevel(Path(str(workspaces[0])))
        if top is not None:
            return top
    return None


def collect_changed_source_files(repo_root: Path) -> list[str]:
    """Return modified/added source file paths relative to repo_root."""
    proc = subprocess.run(
        ["git", "-C", str(repo_root), "status", "--porcelain"],
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )
    if proc.returncode != 0:
        return []
    files: list[str] = []
    for line in proc.stdout.splitlines():
        if len(line) < 4:
            continue
        rel = line[3:].strip().rsplit(" -> ", 1)[-1].strip('"')
        if rel and _is_source_path(rel):
            files.append(rel)
    return sorted(set(files))


def compute_source_diff_hash(repo_root: Path, files: list[str]) -> str:
    """Hash git diff + untracked file contents for changed source files."""
    h = hashlib.sha256()
    diff_proc = subprocess.run(
        ["git", "-C", str(repo_root), "diff", "HEAD", "--", *files],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    h.update(diff_proc.stdout.encode("utf-8", errors="replace"))
    for rel in files:
        h.update(rel.encode("utf-8"))
        full = repo_root / rel
        if full.is_file():
            h.update(full.read_bytes()[:65_536])
    return h.hexdigest()[:24]


def _state_file(payload: dict[str, Any]) -> Path | None:
    art_dir = payload.get("artifactDirectoryPath")
    if not isinstance(art_dir, str) or not art_dir.strip():
        return None
    return Path(art_dir) / "scratch" / ".agy_auto_review_state.json"


def _load_state(path: Path | None) -> dict[str, str]:
    if path is None or not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _save_state(path: Path | None, state: dict[str, str]) -> None:
    if path is None:
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(state, indent=2), encoding="utf-8")
    except OSError:
        return


def default_review_receipt_path() -> Path:
    """Return shared path where swarm_orchestrator records PASS diff-hash receipts."""
    override = os.environ.get("SWARM_REVIEW_RECEIPT_PATH")
    if override and override.strip():
        return Path(override.strip())
    xdg_data = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg_data) if xdg_data and xdg_data.strip() else Path.home() / ".local" / "share"
    return base / "llm-market-bench" / "swarm-audit" / "review_receipts.json"


def _receipt_repo_key(repo_root: Path) -> str:
    try:
        return str(repo_root.resolve())
    except OSError:
        return str(repo_root)


def record_pass_review_receipt(
    repo_root: Path,
    diff_hash: str,
    *,
    receipt_path: Path | None = None,
) -> None:
    """Record a PASS Red-lane swarm review for (repo_root, diff_hash) so Stop hook skips duplicates."""
    if not diff_hash:
        return
    path = receipt_path or default_review_receipt_path()
    state = _load_state(path)
    state[_receipt_repo_key(repo_root)] = diff_hash
    _save_state(path, state)


def has_pass_review_receipt(
    repo_root: Path,
    diff_hash: str,
    *,
    receipt_path: Path | None = None,
) -> bool:
    """Return True if swarm_orchestrator already recorded a PASS review for (repo_root, diff_hash)."""
    if not diff_hash:
        return False
    path = receipt_path or default_review_receipt_path()
    state = _load_state(path)
    return state.get(_receipt_repo_key(repo_root)) == diff_hash


def _run_json_cmd(cmd: list[str], *, cwd: Path, timeout_s: float) -> dict[str, Any] | None:
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    raw = proc.stdout.strip()
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        return None


def parse_swarm_blocking(stdout: str) -> tuple[str, list[str]]:
    """Extract VERDICT and proven BLOCKING bullets from swarm_orchestrator output."""
    verdict = "UNVERIFIED"
    blocking: list[str] = []
    in_blocking = False
    for raw in stdout.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = re.match(r"^VERDICT:\s*(PASS|WARN|FAIL|UNVERIFIED)\b", line, re.IGNORECASE)
        if m:
            verdict = m.group(1).upper()
            in_blocking = False
            continue
        if re.match(r"^BLOCKING:\s*$", line, re.IGNORECASE):
            in_blocking = True
            continue
        if re.match(r"^(?:NON_BLOCKING|OUT_OF_SCOPE|UNVERIFIED):\s*$", line, re.IGNORECASE):
            in_blocking = False
            continue
        if in_blocking and line.startswith("- "):
            blocking.append(line[2:].strip())
    return verdict, blocking


def _run_red_lane_swarm(repo_root: Path, goal: str) -> list[str]:
    script = repo_root / "scripts" / "swarm_orchestrator.py"
    if not script.is_file():
        return []
    venv_py = repo_root / "apps" / "engine" / ".venv" / "bin" / "python3"
    python_bin = str(venv_py) if venv_py.is_file() else "python3"
    try:
        proc = subprocess.run(
            [
                python_bin,
                str(script),
                "review",
                "--goal",
                goal,
                "--workers",
                "3",
                "--timeout",
                str(RED_LANE_SWARM_INNER_TIMEOUT_S),
            ],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            timeout=RED_LANE_SWARM_SUBPROC_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    verdict, blocking = parse_swarm_blocking(proc.stdout or "")
    return blocking if verdict == "FAIL" else []


def _run_review_pipeline(
    repo_root: Path,
    goal: str,
    changed_files: list[str],
    binary: Path,
    *,
    diff_hash: str = "",
    receipt_path: Path | None = None,
) -> dict[str, Any]:
    blast_radius = classify_blast_radius(changed_files)

    if binary.is_file():
        gate = _run_json_cmd(
            [str(binary), "gate", str(repo_root), "--json"],
            cwd=repo_root,
            timeout_s=FORMA_GATE_TIMEOUT_S,
        )
        if gate and gate.get("verdict") == "needs_refactor" and gate.get("refactor_instruction"):
            return {"decision": "continue", "reason": str(gate["refactor_instruction"])}

        review = _run_json_cmd(
            [
                str(binary),
                "review",
                str(repo_root),
                "--timeout",
                str(FORMA_REVIEW_INNER_TIMEOUT_S),
                "--json",
                "--goal",
                goal,
            ],
            cwd=repo_root,
            timeout_s=FORMA_REVIEW_SUBPROC_TIMEOUT_S,
        )
        if review:
            if review.get("blast_radius") in ("green", "red"):
                blast_radius = str(review["blast_radius"])
            if review.get("verdict") == "reject" and review.get("refactor_instruction"):
                return {"decision": "continue", "reason": str(review["refactor_instruction"])}

    if blast_radius == "red":
        if has_pass_review_receipt(repo_root, diff_hash, receipt_path=receipt_path):
            return {}
        blocking = _run_red_lane_swarm(repo_root, goal)
        if blocking:
            bullets = "\n".join(f"- {item}" for item in blocking)
            return {
                "decision": "continue",
                "reason": (
                    "Automatic Red-lane review (proof-of-bug + cold skeptic) found proven BLOCKING defect(s):\n"
                    f"{bullets}\nFix each proven defect, re-run targeted tests, and verify cleanly."
                ),
            }

    return {}


def evaluate_stop_hook(
    payload: dict[str, Any],
    *,
    forma_bin: Path | None = None,
    receipt_path: Path | None = None,
) -> dict[str, Any]:
    """Evaluate an Antigravity Stop hook payload and return {} or continue instruction."""
    if os.environ.get("AGY_AUTO_REVIEW") == "0" or payload.get("continuationActive"):
        return {}
    if str(payload.get("terminationReason") or "NO_TOOL_CALL") != "NO_TOOL_CALL":
        return {}

    repo_root = resolve_target_repo(payload)
    if repo_root is None:
        return {}
    changed_files = collect_changed_source_files(repo_root)
    if not changed_files:
        return {}

    diff_hash = compute_source_diff_hash(repo_root, changed_files)
    state_path = _state_file(payload)
    state = _load_state(state_path)
    state_key = f"{payload.get('conversationId', '')}|{repo_root}"
    if state.get(state_key) == diff_hash:
        return {}
    state[state_key] = diff_hash
    _save_state(state_path, state)

    goal = str(payload.get("lastUserInput") or "Verify diff correctness and invariants").strip()[:300]
    binary = forma_bin or Path(os.environ.get("FORMA_BIN", str(DEFAULT_FORMA_BIN)))
    return _run_review_pipeline(
        repo_root,
        goal,
        changed_files,
        binary,
        diff_hash=diff_hash,
        receipt_path=receipt_path,
    )


def main() -> int:
    raw = sys.stdin.read().strip()
    if not raw:
        print("{}")
        return 0
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        print("{}")
        return 0
    if not isinstance(payload, dict):
        print("{}")
        return 0
    result = evaluate_stop_hook(payload)
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
