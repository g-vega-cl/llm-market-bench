#!/usr/bin/env bash
# Strict verification script for LLM Market Bench
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)"
cd "$REPO_ROOT"

VENV_ROOT="$REPO_ROOT/apps/engine/.venv"
if [ ! -x "$VENV_ROOT/bin/python3" ]; then
  MAIN_WORKTREE="$(git -C "$REPO_ROOT" worktree list --porcelain 2>/dev/null | awk '/^worktree / {print $2; exit}' || true)"
  if [ -n "$MAIN_WORKTREE" ] && [ -x "$MAIN_WORKTREE/apps/engine/.venv/bin/python3" ]; then
    VENV_ROOT="$MAIN_WORKTREE/apps/engine/.venv"
  fi
fi
ENGINE_PY="$VENV_ROOT/bin/python3"
ENGINE_RUFF="$VENV_ROOT/bin/ruff"

RUN_ALL=true
FAST=false
ENGINE=false
WEB=false
HOTSPOTS_ONLY=false
SEQUENTIAL=false

while [[ $# -gt 0 ]]; do
  case "$1" in
    --fast)
      FAST=true
      RUN_ALL=false
      shift
      ;;
    --engine)
      ENGINE=true
      RUN_ALL=false
      shift
      ;;
    --web)
      WEB=true
      RUN_ALL=false
      shift
      ;;
    --hotspots)
      HOTSPOTS_ONLY=true
      RUN_ALL=false
      shift
      ;;
    --sequential)
      SEQUENTIAL=true
      shift
      ;;
    *)
      echo "Unknown argument: $1"
      echo "Usage: $0 [--fast] [--engine] [--web] [--hotspots] [--sequential]"
      exit 1
      ;;
  esac
done

if [ "$HOTSPOTS_ONLY" = true ]; then
  echo "--> Running Hotspot and Churn Forensics & refreshing wiki..."
  "$ENGINE_PY" apps/engine/hotspots.py --since "60 days ago" --top 15 --write-wiki
  exit 0
fi

if [ "$RUN_ALL" = true ]; then
  ENGINE=true
  WEB=true
fi

echo "=================================================="
echo "  Code Verification Suite"
echo "=================================================="

# Strict Wiki & Config Parity Linting + Reverse Code-to-Wiki Lookup (MANDATORY, read-only)
echo "--> Verifying strict Wiki integrity and config parity..."
"$ENGINE_PY" apps/engine/wiki_lint.py

BASE_REF="$(git merge-base HEAD main 2>/dev/null || echo HEAD)"
CHANGED_SRC=$(git diff --name-only "$BASE_REF" 2>/dev/null | grep -vE '^(wiki/|raw/)' || true)
if [ -n "$CHANGED_SRC" ]; then
  echo "--> Checking reverse code-to-wiki graph for impacted documentation..."
  # shellcheck disable=SC2086
  "$ENGINE_PY" apps/engine/wiki_lint.py --affected-by $CHANGED_SRC || true
fi

# Protected Red-Line Scorer & Diff-Size Coaching Gates (covers committed branch changes vs main, working tree, and untracked files)
REDLINE_TOUCHED=$({ git diff --name-only "$BASE_REF"; git ls-files --others --exclude-standard; } | sort -u | "$ENGINE_PY" apps/engine/gate_policies.py --check-files)
if [ -n "$REDLINE_TOUCHED" ] && [ "${ALLOW_REDLINE_EDIT:-0}" != "1" ]; then
  echo "ERROR [RED-LINE PROTECTED PATH]: Unapproved modification to protected file(s):" >&2
  echo "$REDLINE_TOUCHED" >&2
  echo "REMEDIATION: Revert protected edits or obtain explicit user sign-off and re-run with ALLOW_REDLINE_EDIT=1." >&2
  exit 1
fi

print_diff_footprint() {
  local stats p_add p_del p_net p_files t_add t_del t_files
  stats=$(git diff --numstat --no-renames "$BASE_REF" -- 'apps/' 'packages/' ':!*.lock' ':!*pnpm-lock*' 2>/dev/null | awk -F'\t' '
    {
      add = ($1 == "-" ? 0 : $1 + 0)
      del = ($2 == "-" ? 0 : $2 + 0)
      if ($3 ~ /(^|\/)(tests?|__tests__)\// || $3 ~ /(^|\/)test_[^/]+$/ || $3 ~ /(_test|\.test|\.spec)\.[^/]+$/) {
        ta += add; td += del; tf += 1
      } else {
        pa += add; pd += del; pf += 1
      }
    }
    END { printf "%d %d %d %d %d %d\n", pa + 0, pd + 0, pf + 0, ta + 0, td + 0, tf + 0 }
  ')
  read -r p_add p_del p_files t_add t_del t_files <<<"$stats"
  p_net=$((p_add - p_del))
  local net_str
  if [ "$p_net" -ge 0 ]; then net_str="+$p_net"; else net_str="$p_net"; fi
  echo "Diff footprint: prod +${p_add}/-${p_del} (net ${net_str}, ${p_files} files) | tests +${t_add}/-${t_del} (${t_files} files)"
  local non_test_lines=$((p_add + p_del))
  if [ "$non_test_lines" -gt 300 ]; then
    echo "WARNING [DIFF SIZE > 300 LINES]: $non_test_lines non-test lines changed. AI review recall drops sharply past 150-300 lines; ensure Cold Reviewer inspects 100% of touched files."
  fi
}
print_diff_footprint

# Re-index and embed QMD vector search if available (skip inside sandboxed ~/.config read-only sessions)
if [ -s "${HOME:-/nonexistent}/.nvm/nvm.sh" ]; then
  export NVM_DIR="$HOME/.nvm"
  # shellcheck disable=SC1091
  . "$NVM_DIR/nvm.sh" >/dev/null 2>&1 || true
  nvm use 24 >/dev/null 2>&1 || true
fi
export PATH="${HOME:-/nonexistent}/.npm-global/bin:${HOME:-/nonexistent}/.local/bin:$PATH"
QMD_LOCK_FILE="${QMD_LOCK_FILE:-/tmp/llm-market-bench-git-history.lock}"
if command -v qmd >/dev/null 2>&1 && [ -w "${HOME:-/nonexistent}/.config" ]; then
  echo "--> Updating QMD vector index and embeddings..."
  {
    if flock -w 60 9; then
      qmd update
      EMBED_OUT="$(mktemp /tmp/verify-qmd-embed.XXXXXX)"
      if ! qmd embed > "$EMBED_OUT" 2>&1; then
        if grep -iqE "cuda error|out of memory" "$EMBED_OUT"; then
          echo "--> Warning: qmd embed skipped due to GPU VRAM constraint; BM25 search remains fully updated."
        else
          cat "$EMBED_OUT" >&2
          rm -f "$EMBED_OUT"
          echo "ERROR: qmd embed failed with non-CUDA error!" >&2
          exit 1
        fi
      fi
      rm -f "$EMBED_OUT"
    else
      echo "--> Warning: QMD index lock busy after 60s; skipping qmd refresh."
    fi
  } 9>"$QMD_LOCK_FILE"
fi

# Database & Migration Integrity
if [ -d "db/migrations" ]; then
  echo "--> Verifying database migration grants and RLS integrity..."
  "$ENGINE_PY" -m pytest apps/engine/tests/test_migration_grants.py -q

  # Detect any modified or newly added migrations in working tree, staged, or branch diff vs main
  MIGRATIONS_TOUCHED=$(git diff --name-only "$BASE_REF" -- db/migrations/ 2>/dev/null || true)
  MIGRATIONS_DIRTY=$(git status --porcelain -- db/migrations/ 2>/dev/null || true)
  if [ -n "$MIGRATIONS_TOUCHED" ] || [ -n "$MIGRATIONS_DIRTY" ]; then
    echo "--> [DATABASE / REPLICA MANDATE] Database migrations detected in recent changes:"
    echo "    NOTE: Physical PostgreSQL streaming replication to the secondary MiniPC edge"
    echo "    (cv-minipc@minipc) does NOT propagate NOTIFY events (NOTIFY pgrst, 'reload schema')."
    echo "    Standby PostgREST does NOT auto-reload its schema cache without container restart."
    echo "    MANDATORY ACTION: Deploy to secondary edge and reload schema cache:"
    echo "      ./docker/archive/deploy_secondary.sh cv-minipc@minipc"
    echo "    Verify live read probe against ARCHIVE_DB_URL (https://benchify-archive-db.clvg.uk) with zero PGRST205 errors."
  fi
fi


# Static checks & Hotspots
if [ "$ENGINE" = true ] || [ "$FAST" = true ]; then
  echo "--> Running Ruff lint check..."
  "$ENGINE_RUFF" check apps/engine/
  "$ENGINE_RUFF" check apps/free_llm_proxy/

  echo "--> Running Ruff format check..."
  "$ENGINE_RUFF" format --check apps/engine/
  "$ENGINE_RUFF" format --check apps/free_llm_proxy/

  # Check McCabe cyclomatic complexity on modified Python files (branch + working-tree diff, excluding deletions)
  MODIFIED_PY=$(git diff --name-only --diff-filter=ACMR "$BASE_REF" -- 'apps/engine/**/*.py' 'apps/engine/*.py' 2>/dev/null || true)
  if [ -n "$MODIFIED_PY" ]; then
    echo "--> Auditing McCabe Cyclomatic Complexity (C901 <= 15) on modified Python files..."
    "$ENGINE_RUFF" check $MODIFIED_PY --select C901 --config "lint.mccabe.max-complexity = 15" || \
      echo "WARNING: High cyclomatic complexity (>15) detected in modified files. Review in Tier 7 (extract pure helpers or guard clauses)."

    echo "--> Checking for silent exception swallowing (suppress(Exception) or unlogged pass)..."
    PROD_PY=$(echo "$MODIFIED_PY" | grep -vE '(^|/)test_[^/]*\.py$|_test\.py$|/tests/' || true)
    if [ -n "$PROD_PY" ]; then
      if grep -nE "contextlib\.suppress\(Exception\)|suppress\(Exception\)" $PROD_PY 2>/dev/null; then
        echo "ERROR: contextlib.suppress(Exception) is forbidden in production engine code! Catch specific exceptions or log with logger.exception." >&2
        exit 1
      fi
    fi
  fi

  echo "--> Checking for shotgun surgery (production files blast radius)..."
  TOUCHED_PROD=$(git diff --name-only "$BASE_REF" -- 'apps/' 'packages/' 2>/dev/null | grep -vE '(^|/)tests?/|__tests__|(^|/)test_[^/]+$|(_test|\.test|\.spec)\.[^/]+$' || true)
  TOUCHED_COUNT=$(echo "$TOUCHED_PROD" | grep -c . || true)
  if [ "$TOUCHED_COUNT" -gt 10 ]; then
    echo "WARNING [SHOTGUN SURGERY]: Diff modifies $TOUCHED_COUNT production files (>10). Tier 7 review MUST audit for leaky abstractions or coupling debt."
  fi

  echo "--> Checking Engine import root hygiene (zero forbidden 'apps.engine' in production code)..."
  if git grep -nE "(from|import) apps\.engine\." apps/engine/analysis/ apps/engine/analytics/ apps/engine/anchoring/ apps/engine/attribution/ apps/engine/audit/ apps/engine/autoresearch/ apps/engine/cli/ apps/engine/core/ apps/engine/execution/ apps/engine/ingest/ apps/engine/local_autoresearch/ apps/engine/marketing/ apps/engine/memory/ apps/engine/notifications/ apps/engine/pipeline/ apps/engine/scripts/ apps/engine/tasks/ apps/engine/tools/ apps/engine/trading/ 2>/dev/null; then
    echo "ERROR: Engine production code must use module imports relative to apps/engine (e.g. 'from core.' or 'from local_autoresearch.', NOT 'from apps.engine.') to guarantee CI/CD parity!" >&2
    exit 1
  fi

  echo "--> Checking Bug Hotspots and Churn Forensics..."
  "$ENGINE_PY" apps/engine/hotspots.py --since "60 days ago" --top 10
fi

if [ "$WEB" = true ] || [ "$FAST" = true ]; then
  echo "--> Running Biome check..."
  pnpm biome check
fi

# Typechecks & Builds
if [ "$WEB" = true ] || [ "$FAST" = true ]; then
  echo "--> Running TypeScript typecheck..."
  (cd apps/web && pnpm run typecheck)

  if [ "$FAST" = false ]; then
    echo "--> Running Web build..."
    (cd apps/web && pnpm run build)

    # Geometry no source-level check can see: jsdom has no layout engine, so the
    # suite certifies the code and not the pixels. This serves the build, drives
    # the system chromium over CDP and asserts measured invariants (label size,
    # gutter, overflow) at five widths.
    echo "--> Auditing the rendered leaderboard at 320-1280px (CDP)..."
    node "$REPO_ROOT/scripts/render-audit.mjs" --serve apps/web
  fi
fi

# Tests & Coverage
if [ "$FAST" = false ]; then
  if [ "$ENGINE" = true ]; then
    if [ "$SEQUENTIAL" = true ]; then
      echo "--> Running Hermetic Engine tests sequentially (1 worker, minimal CPU/RAM)..."
      (cd apps/engine && "$ENGINE_PY" -m pytest --cov=. --cov-config=.coveragerc)
    else
      echo "--> Running Hermetic Engine tests with coverage (4 workers, matching CI working-directory: apps/engine)..."
      (cd apps/engine && "$ENGINE_PY" -m pytest -n 4 --cov=. --cov-config=.coveragerc)
    fi
    echo "--> Running Hermetic Free LLM Proxy tests..."
    (cd apps/free_llm_proxy && PYTHONPATH=../.. "$ENGINE_PY" -m pytest tests/ -q)
  fi

  if [ "$WEB" = true ]; then
    if [ "$SEQUENTIAL" = true ]; then
      echo "--> Running Web tests sequentially (1 worker, minimal CPU/RAM)..."
      (cd apps/web && pnpm test --maxWorkers=1 --coverage)
    else
      echo "--> Running Web tests with coverage (4 workers)..."
      (cd apps/web && pnpm test --maxWorkers=4 --coverage)
    fi
  fi
fi

echo "=================================================="
echo "✓ All verification checks passed cleanly."
echo "=================================================="
