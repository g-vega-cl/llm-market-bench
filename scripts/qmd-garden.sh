#!/usr/bin/env bash
# Background Supabase knowledge-db mirror sync, QMD index/embedding refresh, and read-only wiki audit.
# Runs via Fedora systemd --user timer outside git pre-commit and never mutates tracked files.
set -euo pipefail

CURRENT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MAIN_WORKTREE="$(git -C "$CURRENT_ROOT" worktree list --porcelain 2>/dev/null | awk '/^worktree / {print $2; exit}' || true)"
if [ -n "$MAIN_WORKTREE" ] && [ -x "$MAIN_WORKTREE/apps/engine/.venv/bin/python3" ]; then
  REPO_ROOT="$MAIN_WORKTREE"
else
  REPO_ROOT="$CURRENT_ROOT"
fi
cd "$REPO_ROOT"

if [ -x "$REPO_ROOT/apps/engine/.venv/bin/python3" ] && [ -f "$REPO_ROOT/apps/engine/sync_knowledge_db.py" ]; then
  echo "[qmd-garden] Syncing knowledge-db mirror from Supabase..."
  "$REPO_ROOT/apps/engine/.venv/bin/python3" "$REPO_ROOT/apps/engine/sync_knowledge_db.py" --no-qmd || \
    echo "[qmd-garden] knowledge-db sync skipped (offline or unconfigured); indexing local corpus."
fi

if [ -s "$HOME/.nvm/nvm.sh" ]; then
  export NVM_DIR="$HOME/.nvm"
  # shellcheck disable=SC1091
  . "$NVM_DIR/nvm.sh" >/dev/null 2>&1 || true
  nvm use 24 >/dev/null 2>&1 || true
fi
export PATH="$HOME/.npm-global/bin:$HOME/.local/bin:$PATH"

LOCK_FILE="${QMD_LOCK_FILE:-/tmp/llm-market-bench-git-history.lock}"
if command -v qmd >/dev/null 2>&1; then
  echo "[qmd-garden] Acquiring index lock ($LOCK_FILE) for qmd update and embed..."
  {
    if flock -w 60 9; then
      if [ -d "$REPO_ROOT/knowledge-db" ] && ! qmd collection list 2>/dev/null | grep -qE '(^|[[:space:]])knowledge-db([[:space:]]|$)'; then
        qmd collection add "$REPO_ROOT/knowledge-db" --name knowledge-db || true
      fi
      if [ -d "$REPO_ROOT/specs" ] && ! qmd collection list 2>/dev/null | grep -qE '(^|[[:space:]])specs([[:space:]]|$)'; then
        qmd collection add "$REPO_ROOT/specs" --name specs || true
      fi
      qmd update
      qmd embed || echo "[qmd-garden] qmd embed skipped (GPU busy); BM25 index is current."
    else
      echo "[qmd-garden] Index lock busy after 60s; skipping qmd refresh this cycle."
    fi
  } 9>"$LOCK_FILE"
fi

if [ -x "$REPO_ROOT/apps/engine/.venv/bin/python3" ]; then
  "$REPO_ROOT/apps/engine/.venv/bin/python3" "$REPO_ROOT/apps/engine/wiki_lint.py" --quiet || true
fi
