"""Headless pi -p worker runner, ephemeral git worktree lifecycle, and scratch copies."""

from __future__ import annotations

import concurrent.futures
import json
import logging
import shutil
import subprocess
import tempfile
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from swarm_audit import WorkerResult, WorkerStatus

logger = logging.getLogger(__name__)

_POLICY_JSON = Path(__file__).resolve().parent.parent / ".agents" / "harness-policy.json"


def _load_default_reviewer_model() -> str:
    try:
        raw = json.loads(_POLICY_JSON.read_text(encoding="utf-8"))
        model = raw.get("default_reviewer_model") if isinstance(raw, dict) else None
        if isinstance(model, str) and model.strip():
            return model.strip()
    except (OSError, json.JSONDecodeError):
        return "auto"
    return "auto"


PI_BIN = "pi"
DEFAULT_MODEL = _load_default_reviewer_model()


def build_pi_command(
    prompt: str,
    *,
    model: str = DEFAULT_MODEL,
    tools: str | None = None,
    system_prompt_file: Path | None = None,
) -> list[str]:
    """Build a safe argv list for a headless ephemeral pi worker."""
    cmd = [PI_BIN, "-p", "--mode", "json", "--no-session", "--model", model]
    if tools:
        cmd.extend(["--tools", tools])
    if system_prompt_file is not None:
        cmd.extend(["--append-system-prompt", str(system_prompt_file)])
    cmd.append(prompt)
    return cmd


def _extract_text_from_content(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = [str(item.get("text", "")) for item in content if isinstance(item, dict) and item.get("type") == "text"]
        return "\n".join(p for p in parts if p)
    return ""


def parse_pi_json_output(stdout: str) -> tuple[str, int, int]:
    """Extract final assistant text and token counts from pi --mode json output."""
    last_text = ""
    input_tokens = 0
    output_tokens = 0
    parsed_any = False

    for raw_line in stdout.splitlines():
        line = raw_line.strip()
        if not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        parsed_any = True
        msg = event.get("message") if isinstance(event, dict) else None
        if isinstance(msg, dict) and msg.get("role") == "assistant":
            text = _extract_text_from_content(msg.get("content"))
            if text:
                last_text = text
            usage = msg.get("usage")
            if isinstance(usage, dict):
                input_tokens += int(usage.get("input") or usage.get("input_tokens") or 0)
                output_tokens += int(usage.get("output") or usage.get("output_tokens") or 0)

    if not parsed_any:
        return stdout.strip(), 0, 0
    return last_text.strip(), input_tokens, output_tokens


def run_pi_worker(
    worker_id: int,
    prompt: str,
    *,
    cwd: Path,
    timeout_s: float,
    model: str = DEFAULT_MODEL,
    tools: str | None = None,
    system_prompt_file: Path | None = None,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> WorkerResult:
    """Execute one headless pi worker with explicit wall-clock timeout."""
    cmd = build_pi_command(prompt, model=model, tools=tools, system_prompt_file=system_prompt_file)
    start = time.monotonic()
    is_baseline = worker_id == 1

    try:
        proc = runner(
            cmd,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
        )
    except subprocess.TimeoutExpired:
        duration_s = round(time.monotonic() - start, 3)
        return WorkerResult(
            worker_id=worker_id,
            is_baseline=is_baseline,
            status=WorkerStatus.TIMEOUT,
            duration_s=duration_s,
            input_tokens=0,
            output_tokens=0,
            raw_text="",
            error=f"timeout after {timeout_s}s",
        )
    except OSError as exc:
        logger.exception("Failed to spawn pi worker %s", worker_id)
        duration_s = round(time.monotonic() - start, 3)
        return WorkerResult(
            worker_id=worker_id,
            is_baseline=is_baseline,
            status=WorkerStatus.ERROR,
            duration_s=duration_s,
            input_tokens=0,
            output_tokens=0,
            raw_text="",
            error=str(exc),
        )

    duration_s = round(time.monotonic() - start, 3)
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()[:300]
        return WorkerResult(
            worker_id=worker_id,
            is_baseline=is_baseline,
            status=WorkerStatus.ERROR,
            duration_s=duration_s,
            input_tokens=0,
            output_tokens=0,
            raw_text="",
            error=err,
        )

    text, inp, out = parse_pi_json_output(proc.stdout or "")
    status = WorkerStatus.OK if text else WorkerStatus.PARSE_ERROR
    error = "" if text else "empty assistant output"
    return WorkerResult(
        worker_id=worker_id,
        is_baseline=is_baseline,
        status=status,
        duration_s=duration_s,
        input_tokens=inp,
        output_tokens=out,
        raw_text=text,
        error=error,
    )


def run_parallel(
    worker_fns: list[Callable[[], WorkerResult]],
    max_workers: int | None = None,
) -> list[WorkerResult]:
    """Run worker callables concurrently and return results ordered by worker_id."""
    if not worker_fns:
        return []
    workers = max_workers or len(worker_fns)
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(fn) for fn in worker_fns]
        results = [fut.result() for fut in futures]
    return sorted(results, key=lambda r: r.worker_id)


@contextmanager
def ephemeral_worktree(
    repo_root: Path,
    base_ref: str = "HEAD",
    prefix: str = "swarm-wt-",
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> Iterator[Path]:
    """Create a detached ephemeral git worktree outside the repo and always remove it."""
    wt_dir = Path(tempfile.mkdtemp(prefix=prefix))
    try:
        proc = runner(
            ["git", "-C", str(repo_root), "worktree", "add", "--detach", str(wt_dir), base_ref],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"git worktree add failed: {(proc.stderr or proc.stdout).strip()}")
        yield wt_dir
    finally:
        try:
            runner(
                ["git", "-C", str(repo_root), "worktree", "remove", "--force", str(wt_dir)],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
        except OSError:
            logger.exception("Failed to remove ephemeral worktree %s", wt_dir)
        shutil.rmtree(wt_dir, ignore_errors=True)


@contextmanager
def scratch_repo_copy(repo_root: Path, prefix: str = "swarm-probe-") -> Iterator[Path]:
    """Copy apps/engine and packages/config outside the repo per mutation-harness.md."""
    dest = Path(tempfile.mkdtemp(prefix=prefix))
    try:
        ignore = shutil.ignore_patterns(".venv", "__pycache__", ".pytest_cache", "node_modules", ".env")
        for rel in ("apps/engine", "packages/config"):
            src = repo_root / rel
            if src.exists():
                shutil.copytree(src, dest / rel, ignore=ignore)
        yield dest
    finally:
        shutil.rmtree(dest, ignore_errors=True)


def run_referee(
    cwd: Path,
    command: list[str],
    timeout_s: float = 180.0,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> tuple[bool, str]:
    """Run a deterministic verification command inside an isolated directory."""
    try:
        proc = runner(
            command,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return False, f"referee timeout after {timeout_s}s"
    except OSError as exc:
        logger.exception("Failed to run referee command %s", command)
        return False, str(exc)
    output = (proc.stdout + "\n" + proc.stderr).strip()
    return proc.returncode == 0, output[-1000:]
