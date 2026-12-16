#!/usr/bin/env bash
# Behavioural probe for deploy_secondary.sh's pre-sync guards.
#
# `deploy_secondary.sh` syncs apps/engine/ and apps/free_llm_proxy/ with `--delete`. A checkout
# without the gitignored `.env` (a fresh worktree, a clean clone) therefore deletes the file on the
# edge host, and the "sync .env if present" steps then skip silently — the damage only shows up when
# compose refuses to start a container whose env_file vanished. It also rsyncs the working tree, not
# HEAD, so an uncommitted edit under any synced path rides to the edge and into the rebuilt image
# (a staged negative-short picks_legs.py did exactly that on 2026-12-16).
#
# This runs the real script against stubbed ssh/rsync/git:
#   A. remote has apps/engine/.env, this checkout does not  -> must refuse BEFORE any rsync
#   B. neither side has env files                            -> may proceed
#   C. both sides have them                                  -> proceeds, and every --delete sync
#                                                              carries --exclude .env
#   D. git reports a dirty file under a synced path          -> must refuse BEFORE any rsync
#   E. git cannot prove the checkout is a worktree           -> must refuse BEFORE any rsync
#
# usage: deploy_env_probe.sh <repo-root>
set -uo pipefail

ROOT="${1:?usage: deploy_env_probe.sh <repo-root>}"
WORK="$(mktemp -d)"
trap 'rm -rf "${WORK}"' EXIT

pass=0
fail=0
ok() { echo "PASS $1"; pass=$((pass + 1)); }
no() { echo "FAIL $1 :: $2"; fail=$((fail + 1)); }

setup_root() { # dir  (a minimal repo layout: the script is the only real file)
    mkdir -p "$1/docker/archive" "$1/apps/engine" "$1/apps/free_llm_proxy" "$1/packages/config"
    cp "${ROOT}/docker/archive/deploy_secondary.sh" "$1/docker/archive/"
    cp "${ROOT}/docker/archive/nginx.secondary.conf" "$1/docker/archive/" 2>/dev/null || true
}

setup_stubs() { # bindir
    mkdir -p "$1"
    cat >"$1/ssh" <<'STUB'
#!/usr/bin/env bash
cmd="${2:-}"
case "${cmd}" in
*"test -f"*".promoted"*) exit 1 ;;
*"test -f"*"apps/engine/.env"*) exit "${REMOTE_ENGINE_ENV:-1}" ;;
*"test -f"*"apps/free_llm_proxy/.env"*) exit "${REMOTE_PROXY_ENV:-1}" ;;
*) exit 0 ;;
esac
STUB
    cat >"$1/rsync" <<'STUB'
#!/usr/bin/env bash
printf '%s\n' "$*" >>"${RSYNC_LOG:-/dev/null}"
exit 0
STUB
    cat >"$1/git" <<'STUB'
#!/usr/bin/env bash
printf '%s\n' "$*" >>"${GIT_LOG:-/dev/null}"
if [[ "${GIT_NOT_REPO:-0}" == "1" ]]; then
    echo "fatal: not a git repository" >&2
    exit 128
fi
case "$*" in
*"status --porcelain"*) printf '%s' "${GIT_DIRTY:-}" ;;
*) : ;;
esac
exit 0
STUB
    chmod +x "$1/ssh" "$1/rsync" "$1/git"
}

run_case() { # name root expect_rc
    local name="$1" root="$2" want="$3" out rc
    out="$(cd "${root}" && bash docker/archive/deploy_secondary.sh cv-minipc@minipc 2>&1)"
    rc=$?
    printf '%s' "${out}" >"${WORK}/out.${name}"
    RUN_RC="${rc}"
    RUN_OUT="${out}"
    [[ "${rc}" == "${want}" ]]
}

STUBS="${WORK}/bin"
setup_stubs "${STUBS}"
export PATH="${STUBS}:${PATH}"
export RSYNC_LOG="${WORK}/rsync.log"

# A. remote-only env file must stop the run before anything is synced.
R="${WORK}/a"
setup_root "${R}"
: >"${RSYNC_LOG}"
if REMOTE_ENGINE_ENV=0 run_case a "${R}" 1; then
    if [[ -s "${RSYNC_LOG}" ]]; then
        no "refuses when the remote .env is remote-only" "rsync ran anyway: $(head -1 "${RSYNC_LOG}")"
    elif printf '%s' "${RUN_OUT}" | grep -q "would remove it"; then
        ok "refuses when the remote .env is remote-only (no rsync started)"
    else
        no "refuses when the remote .env is remote-only" "exited 1 without the explanatory message"
    fi
else
    no "refuses when the remote .env is remote-only" "expected rc=1, got ${RUN_RC}: $(printf '%s' "${RUN_OUT}" | tail -1)"
fi

# B. Neither side has env files: the deploy must not be blocked by the guard.
R="${WORK}/b"
setup_root "${R}"
: >"${RSYNC_LOG}"
if run_case b "${R}" 0; then
    ok "proceeds when neither side has an env file"
else
    no "proceeds when neither side has an env file" "expected rc=0, got ${RUN_RC}: $(printf '%s' "${RUN_OUT}" | tail -1)"
fi

# C. Both sides present: proceeds, and --delete syncs cannot remove them.
R="${WORK}/c"
setup_root "${R}"
printf 'X=1\n' >"${R}/apps/engine/.env"
printf 'Y=1\n' >"${R}/apps/free_llm_proxy/.env"
: >"${RSYNC_LOG}"
if REMOTE_ENGINE_ENV=0 REMOTE_PROXY_ENV=0 run_case c "${R}" 0; then
    ok "proceeds when both checkouts carry the env files"
else
    no "proceeds when both checkouts carry the env files" "expected rc=0, got ${RUN_RC}: $(printf '%s' "${RUN_OUT}" | tail -1)"
fi

# C is the only case that actually reaches the rsyncs, so assert its delete-syncs exclude .env
# before D/E truncate the log.
if [[ -s "${RSYNC_LOG}" ]]; then
    missing="$(grep -- '--delete' "${RSYNC_LOG}" | grep -cv -- "--exclude .env")"
    deletes="$(grep -c -- '--delete' "${RSYNC_LOG}")"
    if [[ "${deletes}" -eq 0 ]]; then
        no "every --delete sync excludes .env" "no --delete sync observed at all"
    elif [[ "${missing}" -eq 0 ]]; then
        ok "every --delete sync excludes .env (${deletes} checked)"
    else
        no "every --delete sync excludes .env" "${missing} of ${deletes} delete-syncs lack the exclude"
    fi
else
    no "every --delete sync excludes .env" "no rsync invocation was logged"
fi

# D. A dirty file under a synced path must stop the run before anything is synced.
R="${WORK}/d"
setup_root "${R}"
: >"${RSYNC_LOG}"
if GIT_DIRTY=$' M apps/engine/execution/picks_legs.py\n' run_case d "${R}" 1; then
    if [[ -s "${RSYNC_LOG}" ]]; then
        no "refuses a dirty working tree before any rsync" "rsync ran anyway: $(head -1 "${RSYNC_LOG}")"
    elif printf '%s' "${RUN_OUT}" | grep -q "dirty working tree" \
        && printf '%s' "${RUN_OUT}" | grep -q "apps/engine/execution/picks_legs.py"; then
        ok "refuses a dirty working tree before any rsync (names the dirty path)"
    else
        no "refuses a dirty working tree before any rsync" "exited 1 without naming the dirty path"
    fi
else
    no "refuses a dirty working tree before any rsync" "expected rc=1, got ${RUN_RC}: $(printf '%s' "${RUN_OUT}" | tail -1)"
fi

# E. A checkout where git cannot prove the synced paths are clean must not be trusted.
R="${WORK}/e"
setup_root "${R}"
: >"${RSYNC_LOG}"
if GIT_NOT_REPO=1 run_case e "${R}" 1; then
    if [[ -s "${RSYNC_LOG}" ]]; then
        no "refuses when git cannot prove the tree is clean" "rsync ran anyway: $(head -1 "${RSYNC_LOG}")"
    elif printf '%s' "${RUN_OUT}" | grep -q "cannot verify"; then
        ok "refuses when git cannot prove the tree is clean (no rsync started)"
    else
        no "refuses when git cannot prove the tree is clean" "exited 1 without the explanatory message"
    fi
else
    no "refuses when git cannot prove the tree is clean" "expected rc=1, got ${RUN_RC}: $(printf '%s' "${RUN_OUT}" | tail -1)"
fi

echo "passed=${pass} failed=${fail}"
[[ "${fail}" -eq 0 ]]
