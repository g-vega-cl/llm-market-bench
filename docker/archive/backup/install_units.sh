#!/usr/bin/env bash
# Install the backup units into the user systemd manager.
#
#   install_units.sh            # copy + daemon-reload, print what to enable
#   install_units.sh --enable   # copy, reload, enable all three timers now
#
# The units run from the main checkout, not a worktree, so the ExecStart paths
# below assume ~/Documents/Code/llm-market-bench.
set -euo pipefail

SELF_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
REPO_DIR="${REPO_DIR:-$HOME/Documents/Code/llm-market-bench}"
ENABLE=0

[ "${1:-}" = "--enable" ] && ENABLE=1

[ -x "${REPO_DIR}/scripts/backup_dump.sh" ] \
    || { echo "refusing: ${REPO_DIR}/scripts/backup_dump.sh is missing or not executable" >&2; exit 1; }

mkdir -p "$UNIT_DIR"
for unit in backup-dump.service backup-dump.timer backup-watch.service backup-watch.timer \
            backup-drill.service backup-drill.timer; do
    install -m 0644 "${SELF_DIR}/units/${unit}" "${UNIT_DIR}/${unit}"
done
systemctl --user daemon-reload

if [ "$ENABLE" = "1" ]; then
    systemctl --user enable --now backup-dump.timer backup-watch.timer backup-drill.timer
fi

systemctl --user list-timers 'backup-*' --no-pager || true
echo
echo "Timers installed. Enable with: systemctl --user enable --now backup-dump.timer backup-watch.timer backup-drill.timer"
echo "Proxy DB timer drop-in (00:01 -> 00:20) lives at: ${UNIT_DIR}/llm-bench-proxy-db.timer.d/override.conf"
