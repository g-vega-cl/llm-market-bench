#!/usr/bin/env bash
# Bootstrap an isolated git worktree under .worktrees/<slug> with .venv symlink and pnpm workspace links.
set -euo pipefail

usage() {
  echo "Usage: $0 <slug> [--branch <name>] [--base <ref>] [--skip-pnpm]" >&2
  exit 1
}

[ $# -lt 1 ] && usage
SLUG="$1"
shift

if [ -z "$SLUG" ] || [[ "$SLUG" == /* ]] || [[ "$SLUG" == *".."* ]] || [[ "$SLUG" =~ [[:space:]] ]]; then
  echo "ERROR: Invalid worktree slug: '$SLUG'" >&2
  exit 1
fi

BRANCH="feat/$SLUG"
BASE_REF="HEAD"
SKIP_PNPM=false

while [ $# -gt 0 ]; do
  case "$1" in
    --branch)
      [ $# -lt 2 ] && usage
      BRANCH="$2"
      shift 2
      ;;
    --base)
      [ $# -lt 2 ] && usage
      BASE_REF="$2"
      shift 2
      ;;
    --skip-pnpm)
      SKIP_PNPM=true
      shift
      ;;
    *)
      usage
      ;;
  esac
done

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WT_DIR="$REPO_ROOT/.worktrees/$SLUG"

if [ -e "$WT_DIR" ]; then
  echo "ERROR: Worktree path already exists: $WT_DIR" >&2
  exit 1
fi

mkdir -p "$REPO_ROOT/.worktrees"
git -C "$REPO_ROOT" worktree add -b "$BRANCH" "$WT_DIR" "$BASE_REF"

if [ -d "$REPO_ROOT/apps/engine/.venv" ] && [ -d "$WT_DIR/apps/engine" ]; then
  ln -sfn "$REPO_ROOT/apps/engine/.venv" "$WT_DIR/apps/engine/.venv"
fi

if [ "$SKIP_PNPM" = false ] && command -v pnpm >/dev/null 2>&1; then
  pnpm --dir "$WT_DIR" install --frozen-lockfile --prefer-offline
fi

echo "Worktree ready: $WT_DIR (branch: $BRANCH)"
