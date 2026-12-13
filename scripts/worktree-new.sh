#!/usr/bin/env bash
# Bootstrap an isolated git worktree under .worktrees/<slug> with .venv symlink and pnpm workspace links.
set -euo pipefail

usage() {
  echo "Usage: $0 <slug> [--branch <name>] [--base <ref>] [--skip-pnpm]" >&2
}

if [ $# -lt 1 ]; then
  usage
  exit 1
fi

if [ "$1" = "-h" ] || [ "$1" = "--help" ]; then
  usage
  exit 0
fi

SLUG="$1"
shift

if [[ ! "$SLUG" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] || [ "$SLUG" = "." ] || [[ "$SLUG" == *".."* ]]; then
  echo "ERROR: Invalid worktree slug '$SLUG' (use [A-Za-z0-9][A-Za-z0-9._-]* without '..')" >&2
  exit 1
fi

BRANCH="feat/$SLUG"
BASE_REF="HEAD"
SKIP_PNPM=false

while [ $# -gt 0 ]; do
  case "$1" in
    -h|--help)
      usage
      exit 0
      ;;
    --branch)
      [ $# -lt 2 ] && { usage; exit 1; }
      BRANCH="$2"
      shift 2
      ;;
    --base)
      [ $# -lt 2 ] && { usage; exit 1; }
      BASE_REF="$2"
      shift 2
      ;;
    --skip-pnpm)
      SKIP_PNPM=true
      shift
      ;;
    *)
      usage
      exit 1
      ;;
  esac
done

if [[ "$BRANCH" == -* ]] || [[ "$BASE_REF" == -* ]]; then
  echo "ERROR: --branch and --base cannot start with '-'" >&2
  exit 1
fi

if [ "$SKIP_PNPM" = false ]; then
  if ! command -v pnpm >/dev/null 2>&1 && [ -s "${HOME:-/nonexistent}/.nvm/nvm.sh" ]; then
    export NVM_DIR="$HOME/.nvm"
    # shellcheck disable=SC1091
    . "$NVM_DIR/nvm.sh" >/dev/null 2>&1 || true
    nvm use 24 >/dev/null 2>&1 || true
  fi
  if ! command -v pnpm >/dev/null 2>&1; then
    echo "ERROR: pnpm not found in PATH (pass --skip-pnpm to skip JS workspace install)" >&2
    exit 1
  fi
fi

SCRIPT_REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MAIN_WORKTREE="$(git -C "$SCRIPT_REPO_ROOT" worktree list --porcelain 2>/dev/null | awk '/^worktree / {print $2; exit}' || true)"
REPO_ROOT="${MAIN_WORKTREE:-$SCRIPT_REPO_ROOT}"
WT_DIR="$REPO_ROOT/.worktrees/$SLUG"

if [ -e "$WT_DIR" ]; then
  echo "ERROR: Worktree path already exists: $WT_DIR" >&2
  exit 1
fi

CREATED_WORKTREE=false
COMPLETED=false
cleanup_on_exit() {
  if [ "$CREATED_WORKTREE" = true ] && [ "$COMPLETED" = false ]; then
    git -C "$REPO_ROOT" worktree remove --force "$WT_DIR" >/dev/null 2>&1 || rm -rf "$WT_DIR"
    git -C "$REPO_ROOT" branch -D "$BRANCH" >/dev/null 2>&1 || true
  fi
}
trap cleanup_on_exit EXIT

mkdir -p "$REPO_ROOT/.worktrees"
git -C "$REPO_ROOT" worktree add -b "$BRANCH" "$WT_DIR" "$BASE_REF"
CREATED_WORKTREE=true

if [ -d "$REPO_ROOT/apps/engine/.venv" ] && [ -d "$WT_DIR/apps/engine" ]; then
  ln -sfn "$REPO_ROOT/apps/engine/.venv" "$WT_DIR/apps/engine/.venv"
fi

if [ -d "$REPO_ROOT/.husky/_" ] && [ -d "$WT_DIR/.husky" ]; then
  ln -sfn "$REPO_ROOT/.husky/_" "$WT_DIR/.husky/_"
fi

if [ "$SKIP_PNPM" = false ]; then
  pnpm --dir "$WT_DIR" install --frozen-lockfile --prefer-offline
fi

COMPLETED=true
echo "Worktree ready: $WT_DIR (branch: $BRANCH)"
