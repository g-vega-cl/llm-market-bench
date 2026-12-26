"""Local GitHub Actions workflow dispatcher for Fedora timers and MiniPC fallback.

Replaces apps/cron-dispatcher (Cloudflare Worker).
- Fedora primary runs `--slot <name>` via systemd --user timers at the exact ET slot.
- MiniPC fallback runs `--loop` in Docker, waking every 20s and dispatching only if
  no GitHub Actions run has already started inside the slot window.
"""

from __future__ import annotations

import argparse
import logging
import os
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
from dotenv import load_dotenv

logger = logging.getLogger("workflow_dispatcher")

ET = ZoneInfo("America/New_York")
DEFAULT_REPO = "g-vega-cl/llm-market-bench"
DEFAULT_REF = "main"
DEFAULT_HEARTBEAT = Path("/tmp/workflow_dispatcher.heartbeat")
FALLBACK_START_OFFSET_MINUTES = 2
FALLBACK_MAX_OFFSET_MINUTES = 12
LOOP_INTERVAL_SECONDS = 20
DEDUP_LOOKBACK_MINUTES = 2
MAX_RETRIES = 3
RETRY_BASE_SECONDS = 1.0


@dataclass(frozen=True)
class DispatchSlot:
    name: str
    hour: int
    minute: int
    workflow_file: str
    inputs: dict[str, str] | None = None
    fallback_max_offset_minutes: int = FALLBACK_MAX_OFFSET_MINUTES

    def scheduled_time_et(self, ny_now: datetime) -> datetime:
        return ny_now.replace(hour=self.hour, minute=self.minute, second=0, microsecond=0)


SLOTS: tuple[DispatchSlot, ...] = (
    DispatchSlot(
        name="newsletter-open",
        hour=9,
        minute=17,
        workflow_file="generate-newsletter.yml",
        inputs={"session": "open"},
        fallback_max_offset_minutes=12,  # Refuses dispatch at >= 09:29 ET
    ),
    DispatchSlot(name="ingest-open", hour=9, minute=35, workflow_file="ingest.yml"),
    DispatchSlot(name="ingest-midday", hour=11, minute=35, workflow_file="ingest.yml"),
    DispatchSlot(name="ingest-close", hour=15, minute=30, workflow_file="ingest.yml"),
    DispatchSlot(
        name="newsletter-close",
        hour=17,
        minute=0,
        workflow_file="generate-newsletter.yml",
        inputs={"session": "close"},
    ),
)

SLOTS_BY_NAME: dict[str, DispatchSlot] = {slot.name: slot for slot in SLOTS}


def get_slot(name: str) -> DispatchSlot:
    if name not in SLOTS_BY_NAME:
        raise ValueError(f"Unknown slot '{name}'. Expected one of: {', '.join(SLOTS_BY_NAME)}")
    return SLOTS_BY_NAME[name]


def due_fallback_slots(now: datetime) -> list[DispatchSlot]:
    """Return Mon-Fri ET slots currently inside [slot + 2m, slot + max_offset)."""
    ny_now = now.astimezone(ET)
    if ny_now.weekday() >= 5:
        return []

    due: list[DispatchSlot] = []
    for slot in SLOTS:
        slot_time = slot.scheduled_time_et(ny_now)
        window_start = slot_time + timedelta(minutes=FALLBACK_START_OFFSET_MINUTES)
        window_end = slot_time + timedelta(minutes=slot.fallback_max_offset_minutes)
        if window_start <= ny_now < window_end:
            due.append(slot)
    return due


def _parse_github_timestamp(raw: str) -> datetime:
    normalized = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _github_headers(token: str) -> dict[str, str]:
    return {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "User-Agent": "llm-market-bench-local-dispatcher",
        "Content-Type": "application/json",
    }


def has_existing_run_in_window(
    client: httpx.Client,
    slot: DispatchSlot,
    now: datetime,
    *,
    token: str,
    repo: str = DEFAULT_REPO,
) -> bool:
    """Return True if a workflow run already exists inside [slot - 2m, slot + max_offset)."""
    ny_now = now.astimezone(ET)
    slot_time = slot.scheduled_time_et(ny_now)
    window_start_utc = (slot_time - timedelta(minutes=DEDUP_LOOKBACK_MINUTES)).astimezone(UTC)
    window_end_utc = (slot_time + timedelta(minutes=slot.fallback_max_offset_minutes)).astimezone(UTC)
    created_query = window_start_utc.strftime("%Y-%m-%dT%H:%M:%SZ")

    url = f"https://api.github.com/repos/{repo}/actions/workflows/{slot.workflow_file}/runs"
    response = client.get(
        url,
        headers=_github_headers(token),
        params={"created": f">={created_query}", "per_page": 20},
        timeout=15.0,
    )
    if not response.is_success:
        raise RuntimeError(f"Failed to check existing runs for {slot.workflow_file}: HTTP {response.status_code}")

    runs = response.json().get("workflow_runs", [])
    for run in runs:
        created_at = run.get("created_at")
        if not created_at:
            continue
        run_dt = _parse_github_timestamp(created_at)
        if window_start_utc <= run_dt < window_end_utc:
            return True
    return False


def dispatch_slot(
    slot: DispatchSlot,
    *,
    now: datetime | None = None,
    token: str,
    repo: str = DEFAULT_REPO,
    ref: str = DEFAULT_REF,
    dry_run: bool = False,
    client: httpx.Client | None = None,
    max_retries: int = MAX_RETRIES,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> str:
    """Check dedup window and dispatch the slot's GitHub workflow."""
    current = now or datetime.now(UTC)
    owns_client = client is None
    http_client = client or httpx.Client()
    try:
        if has_existing_run_in_window(http_client, slot, current, token=token, repo=repo):
            logger.info("Skipping %s (%s): run already exists in slot window", slot.name, slot.workflow_file)
            return "skipped_existing"

        if dry_run:
            logger.info("Dry-run: would dispatch %s (%s) inputs=%s", slot.name, slot.workflow_file, slot.inputs)
            return "dry_run"

        url = f"https://api.github.com/repos/{repo}/actions/workflows/{slot.workflow_file}/dispatches"
        payload: dict[str, object] = {"ref": ref}
        if slot.inputs:
            payload["inputs"] = slot.inputs

        last_error = ""
        for attempt in range(1, max_retries + 1):
            try:
                response = http_client.post(url, headers=_github_headers(token), json=payload, timeout=15.0)
                if response.is_success:
                    logger.info("Dispatched %s (%s) on attempt %d", slot.name, slot.workflow_file, attempt)
                    return "dispatched"
                last_error = f"HTTP {response.status_code}"
                logger.warning(
                    "Dispatch attempt %d/%d failed for %s (%s): %s",
                    attempt,
                    max_retries,
                    slot.name,
                    slot.workflow_file,
                    last_error,
                )
            except httpx.HTTPError as exc:
                last_error = str(exc)
                logger.warning(
                    "Dispatch attempt %d/%d error for %s (%s): %s",
                    attempt,
                    max_retries,
                    slot.name,
                    slot.workflow_file,
                    last_error,
                )
            if attempt < max_retries:
                sleep_fn(RETRY_BASE_SECONDS * attempt)

        raise RuntimeError(f"Failed to dispatch {slot.workflow_file} for slot {slot.name}: {last_error}")
    finally:
        if owns_client:
            http_client.close()


def resolve_token(*, allow_gh_cli: bool) -> str | None:
    """Resolve GITHUB_PAT_TOKEN (or GITHUB_PAT) from environment, falling back to `gh auth token` when allowed."""
    for key in ("GITHUB_PAT_TOKEN", "GITHUB_PAT"):
        env_token = os.getenv(key, "").strip()
        if env_token:
            return env_token
    if not allow_gh_cli:
        return None
    try:
        token = subprocess.check_output(["gh", "auth", "token"], text=True, stderr=subprocess.DEVNULL).strip()
        return token or None
    except (FileNotFoundError, subprocess.CalledProcessError):
        return None


def write_heartbeat(heartbeat_path: Path = DEFAULT_HEARTBEAT) -> None:
    heartbeat_path.parent.mkdir(parents=True, exist_ok=True)
    heartbeat_path.write_text(datetime.now(UTC).isoformat())


def run_loop_iteration(
    *,
    now: datetime,
    token: str | None,
    seen: set[tuple[str, str]],
    heartbeat_path: Path = DEFAULT_HEARTBEAT,
    dry_run: bool = False,
    client: httpx.Client | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> int:
    """Execute one fallback loop tick and refresh the heartbeat file."""
    write_heartbeat(heartbeat_path)
    if not token:
        return 0

    ny_date = now.astimezone(ET).strftime("%Y-%m-%d")
    dispatched_count = 0
    for slot in due_fallback_slots(now):
        key = (slot.name, ny_date)
        if key in seen:
            continue
        result = dispatch_slot(
            slot,
            now=now,
            token=token,
            dry_run=dry_run,
            client=client,
            sleep_fn=sleep_fn,
        )
        if result in {"dispatched", "skipped_existing", "dry_run"}:
            seen.add(key)
        if result == "dispatched":
            dispatched_count += 1
    return dispatched_count


def _run_loop(*, dry_run: bool, heartbeat_path: Path) -> None:
    seen: set[tuple[str, str]] = set()
    warned_missing_token = False
    logger.info("Starting workflow_dispatcher fallback loop (interval=%ds)", LOOP_INTERVAL_SECONDS)
    while True:
        token = resolve_token(allow_gh_cli=False)
        if not token and not warned_missing_token:
            logger.warning("GITHUB_PAT_TOKEN is unset; fallback loop will idle and update heartbeat until configured.")
            warned_missing_token = True
        elif token:
            warned_missing_token = False

        try:
            run_loop_iteration(
                now=datetime.now(UTC),
                token=token,
                seen=seen,
                heartbeat_path=heartbeat_path,
                dry_run=dry_run,
            )
        except Exception:
            logger.exception("Error during workflow_dispatcher loop iteration")
        time.sleep(LOOP_INTERVAL_SECONDS)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    env_path = Path(__file__).resolve().parent.parent / ".env"
    if env_path.exists():
        load_dotenv(env_path, override=False)

    parser = argparse.ArgumentParser(description="Local GitHub Actions workflow dispatcher")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--slot", choices=list(SLOTS_BY_NAME.keys()), help="Dispatch a single ET slot")
    mode.add_argument("--loop", action="store_true", help="Run continuous MiniPC fallback loop")
    parser.add_argument("--dry-run", action="store_true", help="Check dedup without dispatching")
    parser.add_argument("--heartbeat-path", type=Path, default=DEFAULT_HEARTBEAT, help="Heartbeat file for --loop")
    args = parser.parse_args(argv)

    if args.loop:
        _run_loop(dry_run=args.dry_run, heartbeat_path=args.heartbeat_path)
        return 0

    token = resolve_token(allow_gh_cli=True)
    if not token:
        logger.error("No GitHub token available (set GITHUB_PAT or authenticate with `gh auth login`).")
        return 1

    slot = get_slot(args.slot)
    result = dispatch_slot(slot, token=token, dry_run=args.dry_run)
    logger.info("Slot %s finished with result=%s", slot.name, result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
