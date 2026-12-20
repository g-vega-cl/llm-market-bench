#!/usr/bin/env bash
# Staleness check for the nightly dump. Runs at 09:00; exits non-zero when it alerts.
set -euo pipefail

SELF_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=lib/backup_common.sh
source "${SELF_DIR}/lib/backup_common.sh"

STAMP_HOURS_AGO=""
DRY_RUN=0
MAX_AGE_HOURS=${MAX_AGE_HOURS:-26}
MAX_DRILL_DAYS=${MAX_DRILL_DAYS:-8}
DEDUPE_HOURS=${DEDUPE_HOURS:-6}
ALERT_DIR="${ALERT_DIR:-${XDG_STATE_HOME:-$HOME/.local/state}/benchify-backup-alerts}"

while [ $# -gt 0 ]; do
    case "$1" in
        --stamp-hours-ago) STAMP_HOURS_AGO=${2:-}; shift ;;
        --dry-run) DRY_RUN=1 ;;
        -h|--help) sed -n '2,3p' "$0"; exit 0 ;;
        *) die 2 "unknown argument: $1" ;;
    esac
    shift
done

[ "$DRY_RUN" = "1" ] && export NOTIFY_DRY_RUN=1
mkdir -p "$ALERT_DIR"

FIRED=()
MESSAGES=()

record() {
    local condition=$1 message=$2 stamp_file="${ALERT_DIR}/${1}.last" now last
    now=$(date +%s)
    last=0
    [ -r "$stamp_file" ] && last=$(cat "$stamp_file" 2>/dev/null || echo 0)
    if [ $((now - last)) -lt $((DEDUPE_HOURS * 3600)) ]; then
        log "suppressed (deduped): ${condition}"
        return 0
    fi
    FIRED+=("$condition")
    MESSAGES+=("$message")
    log "ALERT ${condition}: ${message}"
}

# 1. Is there an object at all?
newest=""
if [ -d "$BACKUP_ROOT" ]; then
    newest=$(ls -1t "${BACKUP_ROOT}"/market_bench_archive-*.dump.zst.gpg 2>/dev/null | head -1 || true)
fi
if [ -z "$newest" ]; then
    record missing "no dump object exists in ${BACKUP_ROOT}"
else
    # 2. Age.
    if [ -n "$STAMP_HOURS_AGO" ]; then
        age_hours=$STAMP_HOURS_AGO
    else
        mtime=$(stat -c %Y "$newest")
        age_hours=$(( ( $(date +%s) - mtime ) / 3600 ))
    fi
    if [ "$age_hours" -gt "$MAX_AGE_HOURS" ]; then
        record stale "newest dump is ${age_hours}h old (limit ${MAX_AGE_HOURS}h): $(basename "$newest")"
    fi

    # 3. Does the file still match what the run recorded?
    if [ -r "$STATE_FILE" ]; then
        if ! jq -e 'type == "object"' "$STATE_FILE" >/dev/null 2>&1; then
            record state_corrupt "state.json is corrupt or invalid JSON in ${BACKUP_ROOT}"
        else
            recorded_object=$(jq -r '.object // ""' "$STATE_FILE")
            recorded_sha=$(jq -r '.sha256 // ""' "$STATE_FILE")
            recorded_status=$(jq -r '.status // ""' "$STATE_FILE")
            if [ "$recorded_status" = "ok" ] && [ "$recorded_object" = "$(basename "$newest")" ]; then
                actual_sha=$(sha256sum "$newest" | cut -d' ' -f1)
                if [ "$actual_sha" != "$recorded_sha" ]; then
                    record hash "sha256 mismatch on $(basename "$newest"): recorded ${recorded_sha:0:12}, now ${actual_sha:0:12}"
                fi
            elif [ "$recorded_status" != "ok" ]; then
                # A fresh object can exist while the last run failed: the previous
                # night's file is still under 26 h old. Without this branch the check
                # answers "did it happen" with the file instead of the record.
                record failed "last run recorded status=${recorded_status}: $(jq -r '.reason // "unknown"' "$STATE_FILE")"
            else
                record state_mismatch "newest dump $(basename "$newest") does not match state.json object ${recorded_object:-none}"
            fi
        fi
    else
        record state "state.json missing in ${BACKUP_ROOT}"
    fi
fi

# 4. Drill freshness and result.
if [ -r "$DRILL_FILE" ]; then
    if ! jq -e 'type == "object"' "$DRILL_FILE" >/dev/null 2>&1; then
        record drill_corrupt "drill.json is corrupt or invalid JSON in ${BACKUP_ROOT}"
    else
        drill_status=$(jq -r '.status // "unknown"' "$DRILL_FILE")
        drill_epoch=$(jq -r '.finished_epoch // 0' "$DRILL_FILE")
        if ! [[ "$drill_epoch" =~ ^[0-9]+$ ]]; then
            record drill_corrupt "drill.json has invalid finished_epoch in ${BACKUP_ROOT}"
        else
            drill_age_days=$(( ( $(date +%s) - drill_epoch ) / 86400 ))
            if [ "$drill_status" != "ok" ]; then
                record drill_failed "last restore drill failed: $(jq -r '.reason // "unknown"' "$DRILL_FILE")"
            elif [ "$drill_age_days" -gt "$MAX_DRILL_DAYS" ]; then
                record drill_stale "last successful restore drill was ${drill_age_days}d ago"
            fi
        fi
    fi
else
    record drill_missing "no drill.json — no restore has ever been verified"
fi

if [ ${#FIRED[@]} -eq 0 ]; then
    log "ok: newest $(basename "${newest:-none}"), drill $([ -r "$DRILL_FILE" ] && jq -r '.status' "$DRILL_FILE" || echo "none")"
    exit 0
fi

printf 'backup check FAILED: %s\n' "$(IFS='; '; echo "${MESSAGES[*]}")" >&2
# Record the condition only after the message actually left the machine; a
# dropped alert must be retried, not suppressed for the dedupe window.
if notify "BACKUP CHECK FAILED
$(printf '%s\n' "${MESSAGES[@]}")"; then
    if [ "$DRY_RUN" = "0" ]; then
        now=$(date +%s)
        for condition in "${FIRED[@]}"; do
            printf '%s\n' "$now" > "${ALERT_DIR}/${condition}.last"
        done
    fi
else
    log "alert not delivered; not recorded as sent"
fi
exit 1
