#!/usr/bin/env bash
# Install (or refresh) the local predictor lane timers as systemd user units.
#
# Three weekly lanes replace the GitHub `schedule:` triggers:
#   Sun 19:00 ET  sector       evaluate_predictions -> predictor_autoresearch -> sector_predictor
#   Sun 19:30 ET  daily-ar     main.py daily-autoresearch -> main.py stock-picker-autoresearch
#   Sun 20:00 ET  autoresearch main.py autoresearch -> python -m marketing.cli --event weekly_digest
#
# Persistent=true re-runs a slot missed while the host was down. The units point at
# the main checkout, so land the branch before enabling them.
set -euo pipefail

SCRIPT_REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MAIN_WORKTREE="$(git -C "$SCRIPT_REPO" worktree list --porcelain 2>/dev/null | awk '/^worktree / {print $2; exit}')"
REPO_ROOT="${TARGET_REPO_ROOT:-${MAIN_WORKTREE:-$SCRIPT_REPO}}"
UNIT_DIR="$HOME/.config/systemd/user"
PYTHON="$REPO_ROOT/apps/engine/.venv/bin/python3"
RUNNER="$REPO_ROOT/scripts/predictor_lane_runner.py"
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
if [ ! -f "$RUNNER" ]; then
  echo "missing runner: $RUNNER (land the branch first)" >&2
  exit 1
fi

mkdir -p "$UNIT_DIR"

write_unit() {
  local lane="$1" calendar="$2" description="$3"
  cat > "$UNIT_DIR/llm-bench-predictor-$lane.service" <<EOF
[Unit]
Description=Local predictor lane ($lane): $description

[Service]
Type=oneshot
WorkingDirectory=$REPO_ROOT
ExecStart=$PYTHON $RUNNER --lane $lane
# The lane, not a single step, owns the budget: three sequential model-heavy
# steps can legitimately exceed 45 minutes (the old GitHub cap cut them).
TimeoutStartSec=5400
Nice=10
EOF

  cat > "$UNIT_DIR/llm-bench-predictor-$lane.timer" <<EOF
[Unit]
Description=Weekly predictor lane ($lane), $calendar

[Timer]
OnCalendar=$calendar
Persistent=true
Unit=llm-bench-predictor-$lane.service

[Install]
WantedBy=timers.target
EOF
}

write_unit sector "Sun 19:00 America/New_York" "evaluate, autoresearch, generate sector predictions"
write_unit daily-ar "Sun 19:30 America/New_York" "weekly daily-predictor prompt autoresearch"
write_unit autoresearch "Sun 20:00 America/New_York" "weekly autoresearch cycle"

systemctl --user daemon-reload

if [ "$ENABLE" = true ]; then
  for lane in sector daily-ar autoresearch; do
    systemctl --user enable --now "llm-bench-predictor-$lane.timer"
  done
  systemctl --user list-timers 'llm-bench-predictor-*' --no-pager
else
  echo "units written to $UNIT_DIR (not enabled)"
fi
