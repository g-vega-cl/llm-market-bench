#!/usr/bin/env bash
# Nightly encrypted dump of market_bench_archive onto the external drive.
#
# Pipeline: docker exec pg_dump -Fc -Z0 | zstd -19 | gpg --encrypt > <tmp>
# Exit codes: 0 ok, 10 verification, 11 dump, 12 key, 13 mount, 14 space.
set -euo pipefail

SELF_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=lib/backup_common.sh
source "${SELF_DIR}/lib/backup_common.sh"

DUMP_CMD=${DUMP_CMD:-"docker exec -u postgres market-bench-archive-db pg_dump -Fc -Z0 market_bench_archive"}
MOUNT_CHECK_CMD=${MOUNT_CHECK_CMD:-"findmnt -M ${MOUNT_TARGET}"}
RETRY_DELAYS=${RETRY_DELAYS:-"5 15"}
SIZE_BAND_LOW=${SIZE_BAND_LOW:-0.8}
SIZE_BAND_HIGH=${SIZE_BAND_HIGH:-1.5}
DRY_RUN=0
PUBLISHED=""

while [ $# -gt 0 ]; do
    case "$1" in
        --dry-run) DRY_RUN=1 ;;
        -h|--help) sed -n '2,6p' "$0"; exit 0 ;;
        *) die 2 "unknown argument: $1" ;;
    esac
    shift
done

REASON=""

preflight() {
    if ! sh -c "$MOUNT_CHECK_CMD" >/dev/null 2>&1; then
        notify "backup FAILED - ${MOUNT_TARGET} is not mounted"
        die 13 "target is not a mount point: ${MOUNT_TARGET}"
    fi
    if [ ! -d "$BACKUP_ROOT" ]; then
        notify "backup FAILED - ${BACKUP_ROOT} is missing on the drive"
        die 13 "backup directory missing: ${BACKUP_ROOT} (create it on the drive)"
    fi
    local free_kb
    free_kb=$(df -Pk "$MOUNT_TARGET" | awk 'NR==2 {print $4}')
    if [ "${free_kb:-0}" -lt "$MIN_FREE_KB" ]; then
        notify "backup FAILED - only ${free_kb} KiB free on ${MOUNT_TARGET}"
        die 14 "only ${free_kb} KiB free on ${MOUNT_TARGET}"
    fi
    if ! gpg --batch --list-keys "$GPG_RECIPIENT" >/dev/null 2>&1; then
        notify "backup FAILED - no public key for ${GPG_RECIPIENT}"
        die 12 "no public key for ${GPG_RECIPIENT} in this keyring"
    fi
}

gpg_key_id() {
    gpg --batch --list-keys --with-colons "$GPG_RECIPIENT" 2>/dev/null \
        | awk -F: '$1 == "pub" {print $5; exit}'
}

# One attempt. 0 on success (PUBLISHED set), non-zero with REASON set otherwise.
attempt() {
    local stamp_dir stamp_iso tmp bytes sha final reread median low high
    stamp_dir=$(date -u +%Y%m%dT%H%M%SZ)
    stamp_iso=$(date -u +%Y-%m-%dT%H:%M:%SZ)

    tmp=$(mktemp "${BACKUP_ROOT}/.partial.XXXXXX")

    if ! { sh -c "$DUMP_CMD" | zstd -19 -T0 -q | gpg --batch --no-tty --trust-model always \
            --encrypt --recipient "$GPG_RECIPIENT"; } > "$tmp"; then
        rm -f "$tmp"
        REASON="dump pipeline failed"
        return 11
    fi

    bytes=$(stat -c %s "$tmp")
    if [ "$bytes" -eq 0 ]; then
        rm -f "$tmp"
        REASON="dump produced an empty file"
        return 11
    fi
    if ! gpg --batch --list-packets "$tmp" 2>/dev/null | grep -q '^:pubkey enc packet:'; then
        rm -f "$tmp"
        REASON="dump is not a gpg-encrypted stream"
        return 10
    fi

    sha=$(sha256sum "$tmp" | cut -d' ' -f1)

    # Size band only once there is enough history for a median worth using.
    if median=$(recent_median_bytes 7); then
        low=$(awk -v m="$median" -v f="$SIZE_BAND_LOW" 'BEGIN {printf "%.0f", m * f}')
        high=$(awk -v m="$median" -v f="$SIZE_BAND_HIGH" 'BEGIN {printf "%.0f", m * f}')
        if [ "$bytes" -lt "$low" ] || [ "$bytes" -gt "$high" ]; then
            rm -f "$tmp"
            REASON="size ${bytes} outside band ${low}-${high} (median ${median})"
            return 10
        fi
    fi

    final="${BACKUP_ROOT}/market_bench_archive-${stamp_dir}.dump.zst.gpg"
    if [ "$DRY_RUN" = "1" ]; then
        printf 'WOULD PUBLISH %s (%s bytes, sha256 %s)\n' "$final" "$bytes" "$sha"
        rm -f "$tmp"
        PUBLISHED="$final"
        return 0
    fi

    mv "$tmp" "$final"
    sync "$final"
    reread=$(sha256sum "$final" | cut -d' ' -f1)
    if [ "$reread" != "$sha" ]; then
        rm -f "$final"
        REASON="read-back hash mismatch"
        return 10
    fi

    write_state ok "$bytes" "$sha" "$(basename "$final")" "$stamp_iso" \
        "$(date -u +%Y-%m-%dT%H:%M:%SZ)" ""
    printf '%s\t%s\n' "$stamp_iso" "$bytes" >> "$HISTORY_FILE"
    printf '%s\t%s\n' "$(basename "$final")" "$sha" >> "${HISTORY_FILE%.tsv}.sha"
    PUBLISHED="$final"
    log "ok: ${final} (${bytes} bytes)"
}

main() {
    preflight
    GPG_KEY_ID=$(gpg_key_id)
    PG_VERSION=$(docker exec market-bench-archive-db psql -U postgres -d market_bench_archive \
        -tAc 'show server_version' 2>/dev/null | tr -d '[:space:]' || true)
    export GPG_KEY_ID PG_VERSION

    local max_attempts attempt_no=1 rc=1 delay
    max_attempts=$(( $(wc -w <<<"$RETRY_DELAYS") + 1 ))

    while : ; do
        rc=0
        attempt || rc=$?
        if [ "$rc" -eq 0 ]; then
            notify "backup ok - $(basename "$PUBLISHED") $(numfmt --to=iec --suffix=B "$(stat -c %s "$PUBLISHED" 2>/dev/null || echo 0)" 2>/dev/null || true)"
            return 0
        fi
        log "attempt ${attempt_no}/${max_attempts} failed: ${REASON}"
        [ "$attempt_no" -ge "$max_attempts" ] && break
        delay=$(cut -d' ' -f"$attempt_no" <<<"$RETRY_DELAYS")
        [ "${delay:-0}" != "0" ] && sleep "$delay"
        attempt_no=$((attempt_no + 1))
    done

    local now
    now=$(date -u +%Y-%m-%dT%H:%M:%SZ)
    write_state fail 0 "" "" "$now" "$now" "$REASON"
    notify "backup FAILED - ${REASON}"
    die "$rc" "all attempts failed: ${REASON}"
}

main
