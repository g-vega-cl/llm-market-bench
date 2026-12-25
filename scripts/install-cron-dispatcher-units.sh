#!/usr/bin/env bash
# Install (or refresh) local GitHub Actions workflow dispatch timers as systemd user units.
#
# Replaces the retired Cloudflare Worker cron dispatcher with 5 Mon-Fri America/New_York
# timers on Fedora. MiniPC runs the same module in `--loop` fallback mode.
set -euo pipefail

SCRIPT_REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MAIN_WORKTREE="$(git -C "$SCRIPT_REPO" worktree list --porcelain 2>/dev/null | awk '/^worktree / {print $2; exit}')"
REPO_ROOT="${TARGET_REPO_ROOT:-${MAIN_WORKTREE:-$SCRIPT_REPO}}"
UNIT_DIR="$HOME/.config/systemd/user"
PYTHON="$REPO_ROOT/apps/engine/.venv/bin/python3"
ENGINE_DIR="$REPO_ROOT/apps/engine"
SCRIPT="$ENGINE_DIR/scripts/workflow_dispatcher.py"
ENABLE=true

for arg in "$@"; do
  case "$arg" in
    --no-enable) ENABLE=false ;;
    *) echo "unknown argument: $arg" >&2; exit 2 ;;
  esac
done

if [ ! -x "$PYTHON" ]; then
  echo "missing engine venv: $PYTHON" >&2
  exit 1
fi
if [ ! -f "$SCRIPT" ]; then
  echo "missing dispatcher script: $SCRIPT (land the branch first)" >&2
  exit 1
fi

mkdir -p "$UNIT_DIR"

install_slot() {
  local slot="$1"
  local schedule="$2"
  local description="$3"
  local unit="llm-bench-dispatch-${slot}"

  cat > "$UNIT_DIR/${unit}.service" <<EOF
[Unit]
Description=${description}

[Service]
Type=oneshot
WorkingDirectory=${ENGINE_DIR}
ExecStart=${PYTHON} -m scripts.workflow_dispatcher --slot ${slot}
TimeoutStartSec=120
Nice=10
EOF

  cat > "$UNIT_DIR/${unit}.timer" <<EOF
[Unit]
Description=${description} timer

[Timer]
OnCalendar=${schedule}
AccuracySec=10s
Persistent=false
Unit=${unit}.service

[Install]
WantedBy=timers.target
EOF
}

install_slot "newsletter-open"  "Mon..Fri *-*-* 09:17:00 America/New_York" "Dispatch market-open newsletter (chains daily-predictor)"
install_slot "ingest-open"      "Mon..Fri *-*-* 09:35:00 America/New_York" "Dispatch 09:35 ET ingestion workflow"
install_slot "ingest-midday"    "Mon..Fri *-*-* 11:35:00 America/New_York" "Dispatch 11:35 ET ingestion workflow"
install_slot "ingest-close"     "Mon..Fri *-*-* 15:30:00 America/New_York" "Dispatch 15:30 ET ingestion workflow"
install_slot "newsletter-close" "Mon..Fri *-*-* 17:00:00 America/New_York" "Dispatch market-close newsletter (chains evaluate-daily-predictions)"

systemctl --user daemon-reload

if [ "$ENABLE" = true ]; then
  systemctl --user enable --now \
    llm-bench-dispatch-newsletter-open.timer \
    llm-bench-dispatch-ingest-open.timer \
    llm-bench-dispatch-ingest-midday.timer \
    llm-bench-dispatch-ingest-close.timer \
    llm-bench-dispatch-newsletter-close.timer
  systemctl --user list-timers 'llm-bench-dispatch-*' --no-pager
else
  echo "units written to $UNIT_DIR (not enabled)"
fi
