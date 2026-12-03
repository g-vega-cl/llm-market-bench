#!/usr/bin/env bash
# Behavioural probe for the deploy-contention protocol.
#
# The watcher records a SHA as attempted *before* it invokes the deployer, so a deployer that exits
# non-zero on lock contention makes the watcher treat that commit as a failed build and skip it until
# the next push. The contract is therefore: contention exits 75 (EX_TEMPFAIL) and the watcher rewinds.
# This holds each deployer's own lock, runs the real script, and asserts the exit code.
#
# usage: deploy_lock_probe.sh <repo-root>
set -uo pipefail

ROOT="${1:?usage: deploy_lock_probe.sh <repo-root>}"
WORK="$(mktemp -d)"
trap 'rm -rf "${WORK}"' EXIT

mkdir -p "${WORK}/bin"
# Any path reached after the lock would need these; contention must happen before them.
printf '#!/usr/bin/env bash\nexit 0\n' >"${WORK}/bin/docker"
printf '#!/usr/bin/env bash\nexit 0\n' >"${WORK}/bin/git"
chmod +x "${WORK}/bin/docker" "${WORK}/bin/git"
export PATH="${WORK}/bin:${PATH}"

pass=0
fail=0

check() { # name script lock-token
    local name="$1" script="$2" token="$3"
    local lock="${TMPDIR:-/tmp}/${token}.$(hostname -s).lock"
    local rc
    : >"${lock}"
    flock -x "${lock}" bash "${ROOT}/docker/archive/${script}" >"${WORK}/out.${token}" 2>&1
    rc=$?
    if [[ "${rc}" -eq 75 ]]; then
        printf 'PASS %-22s exits 75 on contention\n' "${name}"
        pass=$((pass + 1))
    else
        printf 'FAIL %-22s expected 75, got %s :: %s\n' "${name}" "${rc}" "$(tail -1 "${WORK}/out.${token}")"
        fail=$((fail + 1))
    fi
    rm -f "${lock}"
}

check "deploy_web.sh" deploy_web.sh benchify-deploy-web
check "deploy_secondary.sh" deploy_secondary.sh benchify-deploy-secondary
check "promote_to_primary.sh" promote_to_primary.sh benchify-promote-primary

# The rebind helper uses the same vocabulary (75), but it waits up to 300 s for its own lock, so
# asserting that by blocking would cost five minutes per run; test_secondary_cluster_config.py
# asserts the code path instead.

echo "passed=${pass} failed=${fail}"
[[ "${fail}" -eq 0 ]]