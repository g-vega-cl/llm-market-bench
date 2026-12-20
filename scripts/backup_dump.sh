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
RETRY_DELAYS=${RETRY_DELAYS-"5 15"}
SIZE_BAND_LOW=${SIZE_BAND_LOW:-0.8}
SIZE_BAND_HIGH=${SIZE_BAND_HIGH:-1.5}
REQUIRE_BASELINE=${REQUIRE_BASELINE:-1}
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
TMP_FILES=()

cleanup_temps() {
    if [ "${#TMP_FILES[@]}" -gt 0 ]; then
        rm -f "${TMP_FILES[@]}"
    fi
    TMP_FILES=()
}
trap cleanup_temps EXIT

preflight() {
    if ! sh -c "$MOUNT_CHECK_CMD" >/dev/null 2>&1; then
        notify "backup FAILED - ${MOUNT_TARGET} is not mounted" || true
        die 13 "target is not a mount point: ${MOUNT_TARGET}"
    fi
    if [ ! -d "$BACKUP_ROOT" ]; then
        notify "backup FAILED - ${BACKUP_ROOT} is missing on the drive" || true
        die 13 "backup directory missing: ${BACKUP_ROOT} (create it on the drive)"
    fi
    local free_kb
    free_kb=$(df -Pk "$MOUNT_TARGET" | awk 'NR==2 {print $4}')
    if [ "${free_kb:-0}" -lt "$MIN_FREE_KB" ]; then
        notify "backup FAILED - only ${free_kb} KiB free on ${MOUNT_TARGET}" || true
        die 14 "only ${free_kb} KiB free on ${MOUNT_TARGET}"
    fi
    if ! gpg --batch --list-keys "$GPG_RECIPIENT" >/dev/null 2>&1; then
        notify "backup FAILED - no public key for ${GPG_RECIPIENT}" || true
        die 12 "no public key for ${GPG_RECIPIENT} in this keyring"
    fi
}

gpg_key_id() {
    gpg --batch --list-keys --with-colons "$GPG_RECIPIENT" 2>/dev/null \
        | awk -F: '$1 == "pub" {print $5; exit}'
}

# The key id that gpg will actually encrypt to: the encryption subkey when there
# is one, else a primary key that carries the encrypt capability.
gpg_encryption_key_id() {
    local sub
    sub=$(gpg --batch --list-keys --with-colons "$GPG_RECIPIENT" 2>/dev/null \
        | awk -F: '$1 == "sub" && $12 ~ /e/ {print $5; exit}')
    if [ -n "$sub" ]; then printf '%s' "$sub"; return 0; fi
    gpg --batch --list-keys --with-colons "$GPG_RECIPIENT" 2>/dev/null \
        | awk -F: '$1 == "pub" && $12 ~ /e/ {print $5; exit}'
}

# One attempt. 0 on success (PUBLISHED set), non-zero with REASON set otherwise.
attempt() {
    local stamp_dir stamp_iso tmp bytes sha final reread median low high
    local packets keyid expected_id existed
    stamp_dir=$(date -u +%Y%m%dT%H%M%SZ)
    stamp_iso=$(date -u +%Y-%m-%dT%H:%M:%SZ)

    tmp=$(mktemp "${BACKUP_ROOT}/.partial.XXXXXX")
    TMP_FILES+=("$tmp")

    if ! { sh -c "$DUMP_CMD" | zstd -19 -T0 -q | gpg --batch --no-tty --trust-model always \
            --encrypt --recipient "$GPG_RECIPIENT"; } > "$tmp"; then
        REASON="dump pipeline failed"
        return 11
    fi

    bytes=$(stat -c %s "$tmp")
    if [ "$bytes" -eq 0 ]; then
        REASON="dump produced an empty file"
        return 11
    fi

    # gpg always emits ~170 bytes of framing, so a zero-byte test proves nothing.
    # Count recipients and compare the key id, then look at the plaintext header.
    packets=$(gpg --batch --list-packets "$tmp" 2>/dev/null | grep -c '^:pubkey enc packet:' || true)
    keyid=$(gpg --batch --list-packets "$tmp" 2>/dev/null \
        | sed -n 's/^:pubkey enc packet:.*keyid \([0-9A-F]\{16\}\).*/\1/p' | head -1)
    expected_id=${GPG_ENC_KEY_ID:-}
    if [ "${packets:-0}" -ne 1 ] || { [ -n "$expected_id" ] && [ "$keyid" != "$expected_id" ]; }; then
        REASON="ciphertext addressed to ${packets:-0} key(s) (${keyid:-none}), expected 1 to ${expected_id:-unknown}"
        return 10
    fi
    # Read the header through a substitution: `head` closes the pipe early, and
    # pipefail would otherwise turn a good dump into a failed check.
    header=$(gpg --batch --quiet --decrypt "$tmp" 2>/dev/null | zstd -dc 2>/dev/null | head -c 5 || true)
    if [ "$header" != "PGDMP" ]; then
        REASON="plaintext is not a PostgreSQL archive (no PGDMP header)"
        return 10
    fi

    sha=$(sha256sum "$tmp" | cut -d' ' -f1)

    # A size band is only meaningful against a baseline. When objects already
    # exist, a missing or unparsable history is itself the anomaly.
    existed=0
    compgen -G "${BACKUP_ROOT}/market_bench_archive-*.dump.zst.gpg" >/dev/null && existed=1
    if median=$(recent_median_bytes 7); then
        low=$(awk -v m="$median" -v f="$SIZE_BAND_LOW" 'BEGIN {printf "%.0f", m * f}')
        high=$(awk -v m="$median" -v f="$SIZE_BAND_HIGH" 'BEGIN {printf "%.0f", m * f}')
        if [ "$bytes" -lt "$low" ] || [ "$bytes" -gt "$high" ]; then
            REASON="size ${bytes} outside band ${low}-${high} (median ${median})"
            return 10
        fi
    elif [ "$existed" -eq 1 ] && [ "$REQUIRE_BASELINE" = "1" ]; then
        REASON="no usable size baseline in ${HISTORY_FILE} while objects exist"
        return 10
    fi

    final="${BACKUP_ROOT}/market_bench_archive-${stamp_dir}.dump.zst.gpg"
    if [ "$DRY_RUN" = "1" ]; then
        printf 'WOULD PUBLISH %s (%s bytes, sha256 %s)\n' "$final" "$bytes" "$sha"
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

    if ! write_state ok "$bytes" "$sha" "$(basename "$final")" "$stamp_iso" \
            "$(date -u +%Y-%m-%dT%H:%M:%SZ)" ""; then
        rm -f "$final"
        REASON="published but could not record state"
        return 10
    fi
    if ! { printf '%s\t%s\n' "$stamp_iso" "$bytes" >> "$HISTORY_FILE" \
            && printf '%s\t%s\n' "$(basename "$final")" "$sha" >> "${HISTORY_FILE%.tsv}.sha"; }; then
        REASON="published but could not append history"
        return 10
    fi
    PUBLISHED="$final"
    log "ok: ${final} (${bytes} bytes)"
}

main() {
    preflight
    GPG_KEY_ID=$(gpg_key_id)
    GPG_ENC_KEY_ID=$(gpg_encryption_key_id)
    PG_VERSION=$(docker exec market-bench-archive-db psql -U postgres -d market_bench_archive \
        -tAc 'show server_version' 2>/dev/null | tr -d '[:space:]' || true)
    export GPG_KEY_ID GPG_ENC_KEY_ID PG_VERSION

    local max_attempts attempt_no=1 rc=1 delay
    max_attempts=$(( $(wc -w <<<"$RETRY_DELAYS") + 1 ))

    while : ; do
        rc=0
        attempt || rc=$?
        if [ "$rc" -eq 0 ]; then
            notify "backup ok - $(basename "$PUBLISHED") $(numfmt --to=iec --suffix=B "$(stat -c %s "$PUBLISHED" 2>/dev/null || echo 0)" 2>/dev/null || true)" || log "notify failed"
            return 0
        fi
        cleanup_temps
        log "attempt ${attempt_no}/${max_attempts} failed: ${REASON}"
        [ "$attempt_no" -ge "$max_attempts" ] && break
        delay=$(cut -d' ' -f"$attempt_no" <<<"$RETRY_DELAYS")
        [ "${delay:-0}" != "0" ] && sleep "$delay"
        attempt_no=$((attempt_no + 1))
    done

    local now
    now=$(date -u +%Y-%m-%dT%H:%M:%SZ)
    write_state fail 0 "" "" "$now" "$now" "$REASON" || true
    notify "backup FAILED - ${REASON}" || log "notify failed"
    die "$rc" "all attempts failed: ${REASON}"
}

main
