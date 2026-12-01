#!/usr/bin/env bash
# Auto-document staged code changes in the wiki.
#
# Manual CLI helper to auto-document staged code changes in the wiki (not invoked by .husky/pre-commit).
# Only triggers when there are code changes (not just wiki/raw/doc changes).
#
# Exit non-zero if wiki generation fails during manual runs.

set -euo pipefail

REPO_ROOT="$(git rev-parse --show-toplevel)"
DIFF_FILE="$(mktemp /tmp/auto-wiki-diff.XXXXXX)"
WRITTEN_LIST="$(mktemp /tmp/auto-wiki-written.XXXXXX)"
PYTHON="${REPO_ROOT}/apps/engine/.venv/bin/python3"
SCRIPT="${REPO_ROOT}/apps/engine/auto_wiki.py"

cleanup() {
    rm -f "$DIFF_FILE" "$WRITTEN_LIST"
}
trap cleanup EXIT

# Only run if there are code changes (skip wiki-only, raw-only, docs-only commits)
STAGED_FILES="$(git diff --cached --name-only)"
if [ -z "$STAGED_FILES" ]; then
    exit 0
fi

# Check if ALL staged files are in wiki/, raw/, docs/, or scripts/auto-wiki
NON_DOC_FILES=$(echo "$STAGED_FILES" | grep -vE '^(wiki/|raw/|docs/|scripts/auto-wiki|\.husky/)' || true)
if [ -z "$NON_DOC_FILES" ]; then
    echo "[auto-wiki] skipping — only doc/wiki/config files changed"
    exit 0
fi

# Capture the staged diff
git diff --cached > "$DIFF_FILE"

if [ ! -s "$DIFF_FILE" ]; then
    echo "[auto-wiki] skipping — empty diff"
    exit 0
fi

if [ ! -x "$PYTHON" ]; then
    echo "[auto-wiki] skipping — python not found at $PYTHON"
    exit 0
fi

echo "[auto-wiki] analyzing staged changes..."

# Run the auto-wiki script — BLOCKING
"$PYTHON" "$SCRIPT" --diff-file "$DIFF_FILE" --written-files-out "$WRITTEN_LIST" || {
    echo "[auto-wiki] documentation generation failed (commit BLOCKED)"
    exit 1
}

# Run the pipeline compiler only when pipeline wiki docs changed
if git diff --name-only -- wiki/entities/pipeline.md | grep -q . || git diff --cached --name-only -- wiki/entities/pipeline.md | grep -q .; then
    COMPILE_SCRIPT="${REPO_ROOT}/apps/engine/scripts/compile_how_it_works.py"
    if [ -f "$COMPILE_SCRIPT" ]; then
        echo "[auto-wiki] compiling How It Works page..."
        if "$PYTHON" "$COMPILE_SCRIPT"; then
            echo "apps/web/src/config/how-it-works.json" >> "$WRITTEN_LIST"
        else
            echo "[auto-wiki] WARNING: How It Works compilation failed"
        fi
    fi
fi

# Re-stage only the files modified/created/deleted by auto-wiki (never sweep unrelated concurrent wiki edits)
if [ -s "$WRITTEN_LIST" ]; then
    echo "[auto-wiki] staging updated files..."
    while IFS= read -r file; do
        [ -n "$file" ] && git add -- "$file"
    done < <(sort -u "$WRITTEN_LIST")
fi
