#!/usr/bin/env bash
# Shared helpers for the backup scripts. Sourced, never executed directly.
# shellcheck shell=bash

BACKUP_ROOT="${BACKUP_ROOT:-/mnt/docker-data/backups/market_bench_archive}"
MOUNT_TARGET="${MOUNT_TARGET:-/mnt/docker-data}"
STATE_FILE="${BACKUP_ROOT}/state.json"
HISTORY_FILE="${BACKUP_ROOT}/history.tsv"
DRILL_FILE="${BACKUP_ROOT}/drill.json"
GPG_RECIPIENT="${GPG_RECIPIENT:-backup@recovery}"
REPO_ROOT="${REPO_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
ENV_FILE="${ENV_FILE:-${REPO_ROOT}/apps/engine/.env}"
# Ops alerts (dump ok/failed, watchdog, drill) go to their own bot and chat. They
# never use TELEGRAM_TRADE_*: that token posts to the public trade feed, where a
# dump size and a failure reason read as product events. Kept out of the repo's
# .env so the edge deploy does not copy it to the MiniPC.
OPS_ENV_FILE="${OPS_ENV_FILE:-${HOME:-}/.config/benchify/ops.env}"
MIN_FREE_KB="${MIN_FREE_KB:-5242880}"   # 5 GiB headroom on the target mount

log() { printf '%s %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*" >&2; }
die() { local rc=$1; shift; log "FAIL: $*"; exit "$rc"; }

strip_quotes() {
    local v=$1
    v=${v%\"}; v=${v#\"}; v=${v%\'}; v=${v#\'}
    printf '%s' "$v"
}

env_value_from() {
    local key=$1 file=${2:-$ENV_FILE} value
    [ -r "$file" ] || return 1
    value=$(sed -n "s/^${key}=//p" "$file" | head -1 | tr -d '\r')
    [ -n "$value" ] || return 1
    strip_quotes "$value"
}

# notify <text> — one Telegram message on the ops channel, or a printed line when
# NOTIFY_DRY_RUN=1. Returns non-zero when the message was not delivered, so a
# caller can decide whether to record it as sent.
#
# Credentials come from TELEGRAM_OPS_* in OPS_ENV_FILE only. There is deliberately
# no fallback to the trade feed's credentials: an ops alert in a public channel is
# worse than a dropped one, and a silent fallback would recreate the leak.
notify() {
    local text=$1 token chat response message_id
    if [ "${NOTIFY_DRY_RUN:-0}" = "1" ]; then
        printf 'NOTIFY: %s\n' "$text"
        return 0
    fi
    token=$(env_value_from TELEGRAM_OPS_BOT_TOKEN "$OPS_ENV_FILE" || true)
    chat=$(env_value_from TELEGRAM_OPS_CHAT_ID "$OPS_ENV_FILE" || true)
    if [ -z "$token" ] || [ -z "$chat" ]; then
        log "notify: no TELEGRAM_OPS_* credentials in ${OPS_ENV_FILE}; message dropped"
        return 1
    fi
    if ! response=$(curl -fsS --max-time 10 "https://api.telegram.org/bot${token}/sendMessage" \
        --data-urlencode "chat_id=${chat}" \
        --data-urlencode "text=${text}"); then
        log "notify: telegram send failed"
        return 1
    fi
    # Keep the provider's message id: the only way to delete a post that landed on
    # the wrong channel is by id, and a helper that discards the response loses it.
    message_id=$(printf '%s' "$response" | jq -r '.result.message_id // empty' 2>/dev/null || true)
    if [ -n "$message_id" ]; then
        log "notify: delivered message_id=${message_id}"
    fi
    return 0
}

# Median of numeric stdin; prints nothing when there is no usable input.
median_stdin() {
    awk '$1 ~ /^[0-9]+$/ { print $1 }' | sort -n | awk '
        { a[NR] = $1 }
        END {
            if (NR == 0) exit 1
            if (NR % 2) print a[(NR + 1) / 2]
            else printf "%.0f\n", (a[NR / 2] + a[NR / 2 + 1]) / 2
        }'
}

# recent_median_bytes [n] — median size of the last n recorded dumps, excluding
# nothing; callers append only after a successful run.
recent_median_bytes() {
    local n=${1:-7}
    [ -r "$HISTORY_FILE" ] || return 1
    tail -n "$n" "$HISTORY_FILE" | cut -f2 | median_stdin
}

write_state() {
    # write_state <status> <bytes> <sha256> <object> <started> <finished> <reason>
    local status=$1 bytes=$2 sha=$3 object=$4 started=$5 finished=$6 reason=$7
    [ -d "$BACKUP_ROOT" ] || return 1
    jq -n \
        --arg status "$status" \
        --argjson bytes "${bytes:-0}" \
        --arg sha256 "$sha" \
        --arg object "$object" \
        --arg started_at "$started" \
        --arg finished_at "$finished" \
        --arg reason "$reason" \
        --arg key_id "${GPG_KEY_ID:-unknown}" \
        --arg pg_version "${PG_VERSION:-unknown}" \
        '{status:$status, bytes:$bytes, sha256:$sha256, object:$object,
          started_at:$started_at, finished_at:$finished_at, reason:$reason,
          key_id:$key_id, pg_version:$pg_version}' \
        > "${STATE_FILE}.tmp" && mv "${STATE_FILE}.tmp" "$STATE_FILE"
}

# write_drill <status> <reason> [actual_json_path]
#
# Best-effort diagnostic only. The drill's exit code is its verdict, so a state
# write that cannot land (missing BACKUP_ROOT, unwritable DRILL_FILE) must never
# abort the caller: `restore_drill.sh` runs under `set -e` and calls this bare,
# where a non-zero return used to exit 1 and skip both the ops notify and the
# documented 21/22 exit codes. Log and return 0 instead.
write_drill() {
    local status=$1 reason=$2 actual=${3:-} payload="null"
    if [ ! -d "$BACKUP_ROOT" ]; then
        log "write_drill: ${BACKUP_ROOT} is not a directory; drill state not written" || true
        return 0
    fi
    if [ -n "$actual" ] && [ -r "$actual" ]; then payload=$(cat "$actual"); fi
    if jq -n \
        --arg status "$status" \
        --arg reason "$reason" \
        --argjson finished_epoch "$(date +%s)" \
        --arg finished_at "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
        --arg object "${OBJECT:-}" \
        --arg image "${DRILL_IMAGE:-}" \
        --argjson actual "$payload" \
        '{status:$status, reason:$reason, finished_epoch:$finished_epoch,
          finished_at:$finished_at, object:$object, image:$image, actual:$actual}' \
        > "${DRILL_FILE}.tmp" && mv "${DRILL_FILE}.tmp" "$DRILL_FILE"; then
        return 0
    fi
    rm -f "${DRILL_FILE}.tmp" 2>/dev/null || true
    log "write_drill: could not write ${DRILL_FILE}" || true
    return 0
}
