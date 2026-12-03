#!/usr/bin/env bash
# Behavioural probe for deploy_secondary.sh's env-file guard.
#
# `deploy_secondary.sh` syncs apps/engine/ and apps/free_llm_proxy/ with `--delete`. A checkout
# without the gitignored `.env` (a fresh worktree, a clean clone) therefore deletes the file on the
# edge host, and the "sync .env if present" steps then skip silently — the damage only shows up when
# compose refuses to start a container whose env_file vanished.
#
# This runs the real script against stubbed ssh/rsync:
#   A. remote has apps/engine/.env, this checkout does not  -> must refuse BEFORE any rsync
#   B. neither side has env files                            -> may proceed
#   C. both sides have them                                  -> proceeds, and every --delete sync
#                                                              carries --exclude .env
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
    chmod +x "$1/ssh" "$1/rsync"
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

echo "passed=${pass} failed=${fail}"
[[ "${fail}" -eq 0 ]]
