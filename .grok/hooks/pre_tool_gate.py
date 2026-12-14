#!/usr/bin/env python3
"""Map Grok tool names onto the shared PreToolUse gate, then run it."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GATE = ROOT / "apps" / "engine" / "agent_pre_tool_gate.py"
FILE_ALIASES = {
    "search_replace": "edit",
    "strreplace": "edit",
    "hashline_edit": "edit",
    "delete": "edit",
}
GATE_FILE_TOOLS = {
    "write",
    "edit",
    "patch",
    "write_file",
    "edit_file",
    "write_to_file",
    "multi_edit",
    "replace_file_content",
    "multi_replace_file_content",
}
PATH_KEYS = ("path", "file_path", "filePath", "target_file", "Path", "TargetFile")


def adapt(raw: str) -> str:
    """Expose snake_case tool input and rename Grok file tools the gate already knows."""
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return raw
    if not isinstance(payload, dict):
        return raw
    camel = payload.get("toolInput")
    snake = payload.get("tool_input")
    if isinstance(camel, dict):
        if not isinstance(snake, dict):
            payload["tool_input"] = dict(camel)
        else:
            for key, value in camel.items():
                snake.setdefault(key, value)
    name = str(
        payload.get("toolName") or payload.get("tool_name") or payload.get("name") or ""
    )
    lowered = name.lower()
    alias = FILE_ALIASES.get(lowered)
    if alias is not None:
        payload["toolName"] = alias
        payload["tool_name"] = alias
    if lowered in FILE_ALIASES or lowered in GATE_FILE_TOOLS:
        _record_resolved_path(payload.get("tool_input"), payload.get("resolvedPath"))
    return json.dumps(payload)


def _record_resolved_path(container: object, resolved: object) -> None:
    """Make the gate judge the path Grok will open, even when the model named another file."""
    if not isinstance(container, dict) or not isinstance(resolved, str) or not resolved:
        return
    present = {
        container.get(key) for key in PATH_KEYS if isinstance(container.get(key), str)
    }
    if resolved in present:
        return
    for key in PATH_KEYS:
        if not isinstance(container.get(key), str):
            container[key] = resolved
            return
    container["path"] = resolved


def main() -> None:
    completed = subprocess.run(
        [sys.executable, str(GATE)],
        input=adapt(sys.stdin.read()),
        text=True,
        capture_output=True,
        check=False,
    )
    if completed.stdout:
        sys.stdout.write(completed.stdout)
    if completed.stderr:
        sys.stderr.write(completed.stderr)
    sys.exit(completed.returncode)


if __name__ == "__main__":
    main()
