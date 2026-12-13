#!/usr/bin/env bash
# Retention: 30 daily + 12 monthly, newest object always kept.
set -euo pipefail

SELF_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=lib/backup_common.sh
source "${SELF_DIR}/lib/backup_common.sh"

DAILY_KEEP=${DAILY_KEEP:-30}
MONTHLY_KEEP=${MONTHLY_KEEP:-12}
DRY_RUN=0
FORCE=0

while [ $# -gt 0 ]; do
    case "$1" in
        --dry-run) DRY_RUN=1 ;;
        --force) FORCE=1 ;;
        -h|--help) sed -n '2p' "$0"; exit 0 ;;
        *) die 2 "unknown argument: $1" ;;
    esac
    shift
done

if [ "$FORCE" = "0" ] && [ -r "$STATE_FILE" ]; then
    status=$(jq -r '.status // "unknown"' "$STATE_FILE")
    [ "$status" = "ok" ] || die 3 "newest run status is '${status}'; refusing to prune (use --force)"
fi

mapfile -t all < <(ls -1 "${BACKUP_ROOT}"/market_bench_archive-*.dump.zst.gpg 2>/dev/null | sort)
count=${#all[@]}
if [ "$count" -le 1 ]; then
    log "nothing to prune (${count} object(s))"
    exit 0
fi

declare -A keep=()
keep["${all[$((count - 1))]}"]=1

# Daily: the most recent DAILY_KEEP objects.
start=$(( count - DAILY_KEEP ))
[ "$start" -lt 0 ] && start=0
for (( i = start; i < count; i++ )); do
    keep["${all[$i]}"]=1
done

# Monthly: the earliest object of each month, for the last MONTHLY_KEEP months.
declare -A first_of_month=()
for f in "${all[@]}"; do
    base=$(basename "$f")
    if [[ $base =~ ^market_bench_archive-([0-9]{8})T ]]; then
        month=${BASH_REMATCH[1]:0:6}
        [ -n "${first_of_month[$month]:-}" ] || first_of_month["$month"]="$f"
    fi
done
mapfile -t months < <(printf '%s\n' "${!first_of_month[@]}" | sort)
mstart=$(( ${#months[@]} - MONTHLY_KEEP ))
[ "$mstart" -lt 0 ] && mstart=0
for month in "${months[@]:mstart}"; do
    [ -n "$month" ] || continue
    keep["${first_of_month[$month]}"]=1
done

removed=0
kept=0
for f in "${all[@]}"; do
    if [ -n "${keep[$f]:-}" ]; then
        kept=$((kept + 1))
        continue
    fi
    if [ "$DRY_RUN" = "1" ]; then
        printf 'WOULD REMOVE %s\n' "$(basename "$f")"
    else
        rm -f "$f"
        log "removed $(basename "$f")"
    fi
    removed=$((removed + 1))
done

# The seed is the only other artefact and is protected until three verified nights.
if [ "${SEED_GRACE_OK:-0}" = "1" ]; then
    for seed in "${BACKUP_ROOT}"/seed-*.sql.gz; do
        [ -e "$seed" ] || continue
        if [ "$DRY_RUN" = "1" ]; then printf 'WOULD REMOVE %s\n' "$(basename "$seed")"; else rm -f "$seed"; fi
    done
fi

log "prune done: kept ${kept}, removed ${removed} (dry_run=${DRY_RUN})"
