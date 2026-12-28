#!/usr/bin/env bash
# Idempotent Fedora user-space installer for:
# 1. Persistent supervised Pi + @llblab/pi-telegram bridge (systemd --user, Restart=always)
# 2. Boot + 30-minute worktree/lockfile janitor timer
# 3. Background QMD update/embed timer
# Note: Antigravity loads .agents/hooks.json and Pi loads .pi/extensions/bench-gate.ts per checkout/worktree,
# avoiding duplicate global extension registration.
set -euo pipefail

SCRIPT_REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MAIN_WORKTREE="$(git -C "$SCRIPT_REPO" worktree list --porcelain 2>/dev/null | awk '/^worktree / {print $2; exit}')"
if [ -n "${TARGET_REPO_ROOT:-}" ]; then
  REPO_ROOT="$TARGET_REPO_ROOT"
elif [ -n "$MAIN_WORKTREE" ] && [ -f "$MAIN_WORKTREE/scripts/worktree-janitor.sh" ]; then
  REPO_ROOT="$MAIN_WORKTREE"
else
  REPO_ROOT="$SCRIPT_REPO"
fi
UNIT_DIR="$HOME/.config/systemd/user"
mkdir -p "$UNIT_DIR"

# Remove any duplicate global bench-gate.ts link so Pi does not load .pi/extensions/bench-gate.ts twice
rm -f "$HOME/.pi/agent/extensions/bench-gate.ts"

# 1. Install janitor service + 30-minute timer
cat > "$UNIT_DIR/llm-bench-janitor.service" <<EOF
[Unit]
Description=LLM Market Bench stale git lockfile and worktree janitor

[Service]
Type=oneshot
WorkingDirectory=$REPO_ROOT
ExecStart=$REPO_ROOT/scripts/worktree-janitor.sh
EOF

cat > "$UNIT_DIR/llm-bench-janitor.timer" <<EOF
[Unit]
Description=Run LLM Market Bench worktree janitor on boot and every 30 minutes

[Timer]
OnBootSec=2min
OnUnitActiveSec=30min
Persistent=true

[Install]
WantedBy=timers.target
EOF

# 2. Install background QMD update/embed timer
cat > "$UNIT_DIR/llm-bench-qmd-garden.service" <<EOF
[Unit]
Description=LLM Market Bench background QMD index and embedding refresh

[Service]
Type=oneshot
WorkingDirectory=$REPO_ROOT
ExecStart=$REPO_ROOT/scripts/qmd-garden.sh
EOF

cat > "$UNIT_DIR/llm-bench-qmd-garden.timer" <<EOF
[Unit]
Description=Refresh QMD search index and embeddings every 2 hours

[Timer]
OnBootSec=5min
OnUnitActiveSec=2h
Persistent=true

[Install]
WantedBy=timers.target
EOF

# 3. Persistent supervised Pi + @llblab/pi-telegram tmux bridge (Restart=always; attach via `tmux attach -t pi-telegram`)
if [ -x "$HOME/.local/bin/pi" ] && command -v tmux >/dev/null 2>&1; then
  cat > "$UNIT_DIR/pi-telegram-bridge.service" <<EOF
[Unit]
Description=Persistent Pi + @llblab/pi-telegram Bridge (tmux session pi-telegram)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=$REPO_ROOT
Environment=PATH=$HOME/.local/bin:$HOME/.npm-global/bin:/usr/local/bin:/usr/bin:/bin
Environment=PI_GOAL_AUTO_CONFIRM=1
ExecStart=$REPO_ROOT/scripts/pi-telegram-daemon.sh supervise
ExecStop=$REPO_ROOT/scripts/pi-telegram-daemon.sh stop
Restart=always
RestartSec=5

[Install]
WantedBy=default.target
EOF
  echo "[fedora-setup] Wrote $UNIT_DIR/pi-telegram-bridge.service (Restart=always; attach via: tmux attach -t pi-telegram)"
else
  echo "[fedora-setup] Note: Install pi (~/.local/bin/pi) and tmux to enable pi-telegram-bridge.service"
fi

# 4. Audit database retention + backup (daily): trims call_logs past the retention window,
# writes a VACUUM INTO snapshot, rotates old snapshots, and truncates the WAL.
# The database path is passed explicitly: resolving it inside the unit depends on the
# systemd user manager's environment, which does not inherit a shell's XDG_DATA_HOME.
XDG_DATA_ROOT="${XDG_DATA_HOME:-$HOME/.local/share}"
PROXY_DATA_DIR="$XDG_DATA_ROOT/llm-market-bench/free-llm-proxy"
PYTHON_BIN="$REPO_ROOT/apps/engine/.venv/bin/python3"
[ -x "$PYTHON_BIN" ] || PYTHON_BIN="$(command -v python3)"
MAINTENANCE_SCRIPT="$REPO_ROOT/apps/free_llm_proxy/db_maintenance.py"
[ -f "$MAINTENANCE_SCRIPT" ] || echo "[fedora-setup] WARNING: $MAINTENANCE_SCRIPT not found; run this installer from the checkout that has it"
mkdir -p "$PROXY_DATA_DIR/backups"
cat > "$UNIT_DIR/llm-bench-proxy-db.service" <<EOF
[Unit]
Description=LLM Market Bench proxy audit database retention and backup

[Service]
Type=oneshot
WorkingDirectory=$REPO_ROOT
Environment=XDG_DATA_HOME=$XDG_DATA_ROOT
# Fail at enable/first-run rather than at 00:00 in the journal if the checkout moved.
ExecStartPre=/usr/bin/test -f "$MAINTENANCE_SCRIPT"
ExecStart="$PYTHON_BIN" "$MAINTENANCE_SCRIPT" --db="$PROXY_DATA_DIR/free_llm_proxy.db" --retention-days=30 --keep=7 --backup-dir="$PROXY_DATA_DIR/backups"
EOF

cat > "$UNIT_DIR/llm-bench-proxy-db.timer" <<EOF
[Unit]
Description=Trim and back up the proxy audit database daily

[Timer]
OnBootSec=10min
OnCalendar=daily
RandomizedDelaySec=5min
Persistent=true

[Install]
WantedBy=timers.target
EOF

# 5. Auto-Go Research Swarm local timers (daily post-ingest, post-close trust, Sunday autoresearch)
ENGINE_DIR="$REPO_ROOT/apps/engine"
cat > "$UNIT_DIR/llm-bench-swarm-daily.service" <<EOF
[Unit]
Description=LLM Market Bench Auto-Go Research Swarm daily portfolio run

[Service]
Type=oneshot
WorkingDirectory=$ENGINE_DIR
ExecStart="$PYTHON_BIN" "$ENGINE_DIR/main.py" swarm-daily
EOF

cat > "$UNIT_DIR/llm-bench-swarm-daily.timer" <<EOF
[Unit]
Description=Run Auto-Go Research Swarm daily portfolios Mon-Fri at 10:15 ET

[Timer]
OnCalendar=Mon..Fri *-*-* 10:15:00 America/New_York
Persistent=true

[Install]
WantedBy=timers.target
EOF

cat > "$UNIT_DIR/llm-bench-swarm-trust.service" <<EOF
[Unit]
Description=LLM Market Bench Auto-Go Research Swarm post-close shadow trust audit

[Service]
Type=oneshot
WorkingDirectory=$ENGINE_DIR
ExecStart="$PYTHON_BIN" "$ENGINE_DIR/main.py" swarm-trust
EOF

cat > "$UNIT_DIR/llm-bench-swarm-trust.timer" <<EOF
[Unit]
Description=Run Auto-Go Research Swarm shadow trust audit Mon-Fri at 16:40 ET

[Timer]
OnCalendar=Mon..Fri *-*-* 16:40:00 America/New_York
Persistent=true

[Install]
WantedBy=timers.target
EOF

cat > "$UNIT_DIR/llm-bench-swarm-autoresearch.service" <<EOF
[Unit]
Description=LLM Market Bench Auto-Go Research Swarm Sunday safety and staggered monthly evolution

[Service]
Type=oneshot
WorkingDirectory=$ENGINE_DIR
ExecStart="$PYTHON_BIN" "$ENGINE_DIR/main.py" swarm-autoresearch
EOF

cat > "$UNIT_DIR/llm-bench-swarm-autoresearch.timer" <<EOF
[Unit]
Description=Run Auto-Go Research Swarm autoresearch Sundays at 20:30 ET

[Timer]
OnCalendar=Sun *-*-* 20:30:00 America/New_York
Persistent=true

[Install]
WantedBy=timers.target
EOF

cat > "$UNIT_DIR/llm-bench-swarm-live.service" <<EOF
[Unit]
Description=LLM Market Bench Auto-Go Research Swarm 5m live SPY/BTC trader loop
After=network-online.target

[Service]
Type=simple
WorkingDirectory=$ENGINE_DIR
ExecStart="$PYTHON_BIN" "$ENGINE_DIR/main.py" swarm-live --swarm-loop --swarm-interval 300
Restart=on-failure
RestartSec=30

[Install]
WantedBy=default.target
EOF

cat > "$UNIT_DIR/llm-bench-swarm-predict.service" <<EOF
[Unit]
Description=LLM Market Bench Auto-Go Research Swarm pre-market predictors

[Service]
Type=oneshot
WorkingDirectory=$ENGINE_DIR
ExecStart="$PYTHON_BIN" "$ENGINE_DIR/main.py" swarm-predict
EOF

cat > "$UNIT_DIR/llm-bench-swarm-predict.timer" <<EOF
[Unit]
Description=Run Auto-Go Research Swarm predictors Mon-Fri at 08:45 ET

[Timer]
OnCalendar=Mon..Fri *-*-* 08:45:00 America/New_York
Persistent=true

[Install]
WantedBy=timers.target
EOF

cat > "$UNIT_DIR/llm-bench-swarm-predict-entry.service" <<EOF
[Unit]
Description=LLM Market Bench Auto-Go Research Swarm predictor open entries

[Service]
Type=oneshot
WorkingDirectory=$ENGINE_DIR
ExecStart="$PYTHON_BIN" "$ENGINE_DIR/main.py" swarm-predict-entry
EOF

cat > "$UNIT_DIR/llm-bench-swarm-predict-entry.timer" <<EOF
[Unit]
Description=Run Auto-Go Research Swarm predictor open entries Mon-Fri at 09:32 ET

[Timer]
OnCalendar=Mon..Fri *-*-* 09:32:00 America/New_York
Persistent=true

[Install]
WantedBy=timers.target
EOF

cat > "$UNIT_DIR/llm-bench-swarm-predict-exit.service" <<EOF
[Unit]
Description=LLM Market Bench Auto-Go Research Swarm predictor close settlement

[Service]
Type=oneshot
WorkingDirectory=$ENGINE_DIR
ExecStart="$PYTHON_BIN" "$ENGINE_DIR/main.py" swarm-predict-exit
EOF

cat > "$UNIT_DIR/llm-bench-swarm-predict-exit.timer" <<EOF
[Unit]
Description=Run Auto-Go Research Swarm predictor close settlement Mon-Fri at 15:52 ET

[Timer]
OnCalendar=Mon..Fri *-*-* 15:52:00 America/New_York
Persistent=true

[Install]
WantedBy=timers.target
EOF

if command -v systemctl >/dev/null 2>&1; then
  systemctl --user daemon-reload || true
  systemctl --user enable --now llm-bench-janitor.timer llm-bench-qmd-garden.timer llm-bench-proxy-db.timer llm-bench-swarm-daily.timer llm-bench-swarm-trust.timer llm-bench-swarm-autoresearch.timer llm-bench-swarm-live.service llm-bench-swarm-predict.timer llm-bench-swarm-predict-entry.timer llm-bench-swarm-predict-exit.timer || true
  if [ -f "$UNIT_DIR/pi-telegram-bridge.service" ]; then
    systemctl --user enable --now pi-telegram-bridge.service || true
  fi
fi

echo "[fedora-setup] User-space timers and supervised Pi Telegram unit installed."
