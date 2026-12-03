#!/usr/bin/env bash
# Behavioural probe for promote_to_primary.sh's gates.
#
# Structural string assertions cannot catch a gate that is textually present but semantically
# bypassable, so this runs the real script from a throwaway copy of docker/archive with a stub
# `docker` on PATH: no node, no database, no network, no mutation of the checkout.
#
# usage: promote_gate_probe.sh <repo-root>
set -uo pipefail

ROOT="${1:?usage: promote_gate_probe.sh <repo-root>}"
WORK="$(mktemp -d)"
trap 'rm -rf "${WORK}"' EXIT

mkdir -p "${WORK}/archive" "${WORK}/bin"
cp "${ROOT}/docker/archive/promote_to_primary.sh" \
   "${ROOT}/docker/archive/ensure_proxy_config.sh" \
   "${ROOT}/docker/archive/nginx.secondary.conf" \
   "${ROOT}/docker/archive/docker-compose.secondary.yml" "${WORK}/archive/"

# Stub: answers only the queries the gates make. STUB_RECEIVER is "status|lag_bytes|age_seconds".
cat >"${WORK}/bin/docker" <<'STUB'
#!/usr/bin/env bash
case "$1" in
inspect)
    for a in "$@"; do
        if [ "$a" = "--format" ]; then echo "true"; exit 0; fi
    done
    echo "[]"
    exit 0
    ;;
exec)
    q="${!#}"
    case "$q" in
    *pg_is_in_recovery*) printf '%s\n' "${STUB_IS_RECOVERY}" ;;
    *pg_stat_wal_receiver*) printf '%s\n' "${STUB_RECEIVER}" ;;
    esac
    exit 0
    ;;
esac
exit 0
STUB
chmod +x "${WORK}/bin/docker"
export PATH="${WORK}/bin:${PATH}"

before_md5="$(md5sum "${WORK}/archive/nginx.secondary.conf" | awk '{print $1}')"
pass=0
fail=0

run() { # name expected_exit expected_pattern [must_not_appear] -- args...
    local name="$1" want_rc="$2" want_pat="$3" must_not="$4"
    shift 4
    local out rc
    out="$(cd "${WORK}/archive" && bash ./promote_to_primary.sh "$@" 2>&1)"
    rc=$?
    if [[ "${rc}" != "${want_rc}" ]]; then
        printf 'FAIL %-34s expected rc=%s got rc=%s :: %s\n' "${name}" "${want_rc}" "${rc}" "$(printf '%s' "${out}" | tail -1)"
        fail=$((fail + 1))
        return
    fi
    if [[ -n "${want_pat}" ]] && ! printf '%s' "${out}" | grep -q -- "${want_pat}"; then
        printf 'FAIL %-34s rc ok, missing %q :: %s\n' "${name}" "${want_pat}" "$(printf '%s' "${out}" | tail -2)"
        fail=$((fail + 1))
        return
    fi
    if [[ -n "${must_not}" ]] && printf '%s' "${out}" | grep -q -- "${must_not}"; then
        printf 'FAIL %-34s unexpected %q in output\n' "${name}" "${must_not}"
        fail=$((fail + 1))
        return
    fi
    printf 'PASS %-34s\n' "${name}"
    pass=$((pass + 1))
}

export STUB_IS_RECOVERY=t

export STUB_RECEIVER='streaming|200000000|1'
run "lagging standby refused" 1 "replay lag 200000000 bytes" "" --check-only

export STUB_RECEIVER=''
run "no receiver refused" 1 "standby is not streaming" "" --check-only

export STUB_RECEIVER='streaming|0|1'
run "healthy standby passes" 0 "replication gate: PASS" "" --check-only

export STUB_RECEIVER='streaming|200000000|1'
PROMOTE_MAX_LAG_MB=512 run "threshold override honoured" 0 "replication gate: PASS" "" --check-only

# Boundary: exactly at the threshold passes, one byte over refuses. A MiB-floored comparison cannot
# tell these apart, which is the defect this pins.
export STUB_RECEIVER='streaming|33554432|1'
run "exactly at threshold passes" 0 "replication gate: PASS" "" --check-only
export STUB_RECEIVER='streaming|33554433|1'
run "one byte over threshold refused" 1 "refusing to promote" "" --check-only

# Octal-looking threshold: 08 must not silently disable the comparison.
export STUB_RECEIVER='streaming|200000000|1'
PROMOTE_MAX_LAG_MB=08 run "leading-zero threshold normalised" 1 "refusing to promote" "" --check-only

# A walreceiver that still says 'streaming' but has heard nothing for 5 minutes.
export STUB_RECEIVER='streaming|0|300'
run "stalled receiver refused" 1 "no WAL message from the primary for 300s" "" --check-only
PROMOTE_MAX_STALL_SEC=600 run "stall override honoured" 0 "replication gate: PASS" "" --check-only

# Dryer verdicts must not claim an unforced PASS.
export STUB_RECEIVER=''
run "forced drill labels itself" 0 "PASSed under --force-lag" "replication gate: PASS (" --check-only --force-lag

# Unreadable recovery state must never report PASS.
export STUB_IS_RECOVERY=''
export STUB_RECEIVER='streaming|0|1'
run "unknown recovery state refused" 1 "could not determine recovery state" "" --check-only

# A non-numeric threshold is a config error, not a silent pass.
PROMOTE_MAX_LAG_MB=lots run "junk threshold rejected" 2 "must be a whole number" "" --check-only

after_md5="$(md5sum "${WORK}/archive/nginx.secondary.conf" | awk '{print $1}')"
if [[ "${before_md5}" != "${after_md5}" || -f "${WORK}/archive/.promoted" ]]; then
    echo "FAIL --check-only mutated routing or wrote the sentinel"
    fail=$((fail + 1))
else
    echo "PASS check-only left routing and sentinel untouched"
    pass=$((pass + 1))
fi

echo "passed=${pass} failed=${fail}"
[[ "${fail}" -eq 0 ]]