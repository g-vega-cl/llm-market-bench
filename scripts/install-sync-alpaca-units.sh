#!/usr/bin/env bash
# Install (or refresh) the local Alpaca order-sync timer as a systemd user unit.
#
# Replaces the GitHub `schedule:` trigger in `.github/workflows/sync-alpaca.yml`.
# That cron ran zero times on 2026-12-14 while the session was open, so the eleven
# sector fills read SUBMITTED on the site until a manual dispatch repaired them.
#
#   Every 15 min, 24/7 (America/New_York)   sync_alpaca_orders.py
#
# 24/7 coverage is required by the dual live Bitcoin traders, which submit Alpaca
# GTC crypto orders around the clock and on weekends. The timer previously ran only
# Mon-Fri 09:00-16:45 ET for equities; a Friday-evening BTC receipt stayed SUBMITTED
# in order_attestations until Monday's first sync. Persistent=true re-runs a slot
# missed while the host was asleep, and the script already sweeps 96 h of orders, so
# a catch-up run is a no-op. flock serialises local runs only: a GitHub dispatch runs
# on another host and cannot take this lock.
set -euo pipefail

SCRIPT_REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MAIN_WORKTREE="$(git -C "$SCRIPT_REPO" worktree list --porcelain 2>/dev/null | awk '/^worktree / {print $2; exit}')"
REPO_ROOT="${TARGET_REPO_ROOT:-${MAIN_WORKTREE:-$SCRIPT_REPO}}"
UNIT_DIR="$HOME/.config/systemd/user"
PYTHON="$REPO_ROOT/apps/engine/.venv/bin/python3"
LAUNCHER="$REPO_ROOT/scripts/run_engine_task.py"
TARGET="apps/engine/scripts/sync_alpaca_orders.py"
LOCK="/tmp/llm-bench-sync-alpaca.lock"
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
if [ ! -f "$LAUNCHER" ] || [ ! -f "$REPO_ROOT/$TARGET" ]; then
  echo "missing launcher or target (land the branch first)" >&2
  exit 1
fi

mkdir -p "$UNIT_DIR"

cat > "$UNIT_DIR/llm-bench-sync-alpaca.service" <<EOF
[Unit]
Description=Local Alpaca order-status sync (fills reach the archive DB without GitHub)

[Service]
Type=oneshot
WorkingDirectory=$REPO_ROOT
ExecStart=/usr/bin/flock -w 120 $LOCK $PYTHON $LAUNCHER --local-db $TARGET
# The refresh polls both accounts and stamps the recent trades; a 300 s ceiling killed
# the run before the second account on 2026-12-14. Batched upserts cut it far below
# this; the ceiling is only headroom.
TimeoutStartSec=600
Nice=10
EOF

cat > "$UNIT_DIR/llm-bench-sync-alpaca.timer" <<EOF
[Unit]
Description=Alpaca order-status sync, every 15 min, 24/7

[Timer]
OnCalendar=*-*-* *:00/15:00 America/New_York
AccuracySec=30s
Persistent=true
Unit=llm-bench-sync-alpaca.service

[Install]
WantedBy=timers.target
EOF

systemctl --user daemon-reload

if [ "$ENABLE" = true ]; then
  systemctl --user enable --now llm-bench-sync-alpaca.timer
  systemctl --user list-timers 'llm-bench-sync-alpaca*' --no-pager
else
  echo "units written to $UNIT_DIR (not enabled)"
fi
