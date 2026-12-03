#!/usr/bin/env bash
set -euo pipefail

# watch_web_deploy.sh
# Polls origin/main in an isolated clean clone and triggers deploy_web.sh
# whenever web-related files change. Safe for public repos (no external runner).

export PATH="${HOME}/.nvm/versions/node/v24.22.1/bin:${HOME}/.local/bin:/usr/local/bin:/usr/bin:/bin:${PATH}"

REPO_URL="${BENCHIFY_REPO_URL:-https://github.com/g-vega-cl/llm-market-bench.git}"
DEPLOY_REPO="${BENCHIFY_DEPLOY_REPO:-${HOME}/.local/share/benchify-deploy-repo}"
STATE_DIR="${HOME}/.config/benchify"
STATE_FILE="${STATE_DIR}/last-attempted-web-sha"
LOCK_FILE="/tmp/benchify-web-deploy.lock"

mkdir -p "${STATE_DIR}"

# The commit the running container reports, or empty when it carries no stamp.
running_commit() {
    docker inspect market-bench-web-app \
        --format '{{range .Config.Env}}{{println .}}{{end}}' 2>/dev/null |
        sed -n 's/^APP_COMMIT=//p' | head -n 1
}

# Lets the gate be exercised without waiting for a real build to fail.
if [[ "${1:-}" == "--verify-only" ]]; then
    expected="${2:?usage: $0 --verify-only <sha>}"
    actual="$(running_commit)"
    echo "expected ${expected}"
    echo "running  ${actual:-<unstamped>}"
    [[ "${actual}" == "${expected}" ]] || exit 1
    exit 0
fi

exec 9>"${LOCK_FILE}"
if ! flock -n 9; then
    exit 0
fi

if [[ ! -d "${DEPLOY_REPO}/.git" ]]; then
    mkdir -p "$(dirname "${DEPLOY_REPO}")"
    git clone --branch main --single-branch "${REPO_URL}" "${DEPLOY_REPO}"
fi

cd "${DEPLOY_REPO}"
git fetch --quiet origin main
REMOTE_SHA="$(git rev-parse origin/main)"

if [[ ! -f "${STATE_FILE}" ]]; then
    echo "${REMOTE_SHA}" > "${STATE_FILE}"
    echo "[watch_web_deploy] Initialized state at ${REMOTE_SHA}; waiting for next push."
    exit 0
fi

LAST_SHA="$(cat "${STATE_FILE}")"
if [[ "${REMOTE_SHA}" == "${LAST_SHA}" ]]; then
    exit 0
fi

# Skip builds unless web, shared TS packages, or web Docker/compose files changed.
if git diff --quiet "${LAST_SHA}" "${REMOTE_SHA}" -- \
    apps/web \
    packages/config \
    packages/database \
    packages/ui-design-system \
    docker/archive/Dockerfile.web \
    docker/archive/nginx.web.conf \
    docker/archive/nginx.web.secondary.conf \
    docker/archive/docker-compose.yml \
    docker/archive/docker-compose.secondary.yml \
    docker/archive/deploy_web.sh \
    docker/archive/ensure_proxy_config.sh \
    package.json \
    pnpm-lock.yaml \
    pnpm-workspace.yaml \
    .dockerignore; then
    echo "${REMOTE_SHA}" > "${STATE_FILE}"
    echo "[watch_web_deploy] ${REMOTE_SHA} has no web changes; skipped deploy."
    exit 0
fi

echo "[watch_web_deploy] Detected web changes (${LAST_SHA:0:8}..${REMOTE_SHA:0:8}); deploying..."
# Record attempt before running so a failing commit does not loop every 60s.
echo "${REMOTE_SHA}" > "${STATE_FILE}"

# The attempt is presumed failed until the running container proves otherwise.
# The state file records what was tried; this file records what is actually
# serving. Writing it first is the point: a build that dies mid-flight still
# leaves "failed" behind instead of the last success looking like this one.
STATUS_FILE="${STATE_DIR}/last-web-deploy"
status() { printf '%s %s %s\n' "${REMOTE_SHA}" "$1" "$(date -Is)" > "${STATUS_FILE}"; }
status failed

git reset --hard "${REMOTE_SHA}"
if ! pnpm install --frozen-lockfile; then
    echo "[watch_web_deploy] FAILED ${REMOTE_SHA:0:8}: pnpm install failed."
    exit 1
fi
deploy_rc=0
WEB_ENV_FILE="${STATE_DIR}/web.env" ARCHIVE_ENV_FILE="${STATE_DIR}/archive.env" \
    ./docker/archive/deploy_web.sh || deploy_rc=$?
if [[ "${deploy_rc}" -eq 75 ]]; then
    # Another deploy held the lock. Rewind the state file so this SHA is retried instead of being
    # treated as attempted: recording it as attempted would make the next poll see equal SHAs and
    # drop the commit until the next push.
    echo "${LAST_SHA}" > "${STATE_FILE}"
    status retry
    echo "[watch_web_deploy] deploy_web.sh is busy (another deploy holds the lock); will retry ${REMOTE_SHA:0:8} on the next poll."
    exit 0
fi
if [[ "${deploy_rc}" -ne 0 ]]; then
    echo "[watch_web_deploy] FAILED ${REMOTE_SHA:0:8}: build or deploy failed (rc=${deploy_rc}). Live site still serves the previous commit."
    exit 1
fi

# A build that exits 0 has still not proven anything about what is serving:
# comparison of the stamped commit is the only claim worth making.
RUNNING_COMMIT="$(running_commit)"
if [[ "${RUNNING_COMMIT}" != "${REMOTE_SHA}" ]]; then
    echo "[watch_web_deploy] FAILED ${REMOTE_SHA:0:8}: container reports APP_COMMIT=${RUNNING_COMMIT:-<unstamped>}."
    exit 1
fi

status ok
echo "[watch_web_deploy] Deployed ${REMOTE_SHA:0:8} successfully (APP_COMMIT verified)."
