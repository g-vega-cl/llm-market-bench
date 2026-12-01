#!/usr/bin/env bash
# Exit 0 when the current Linux cgroup v2 hierarchy (leaf or any ancestor) enforces memory.max < 8 GiB.
set -euo pipefail

LIMIT_BYTES="${LOW_CGROUP_LIMIT_BYTES:-8589934592}"
CGROUP_ROOT="${CGROUP_ROOT:-/sys/fs/cgroup}"
CGROUP_SELF_FILE="${CGROUP_SELF_FILE:-/proc/self/cgroup}"

[ -r "$CGROUP_SELF_FILE" ] || exit 1
rel_path="$(awk -F: '$1 == "0" {print $3; exit}' "$CGROUP_SELF_FILE" 2>/dev/null || true)"
rel_path="${rel_path#/}"

cur="$CGROUP_ROOT${rel_path:+/$rel_path}"
while true; do
  if [ -r "$cur/memory.max" ]; then
    val="$(cat "$cur/memory.max" 2>/dev/null || true)"
    if [ -n "$val" ] && [ "$val" != "max" ] && [ "$val" -lt "$LIMIT_BYTES" ] 2>/dev/null; then
      exit 0
    fi
  fi
  [ "$cur" = "$CGROUP_ROOT" ] && break
  parent="${cur%/*}"
  [ -z "$parent" ] || [ "$parent" = "$cur" ] && break
  cur="$parent"
done

exit 1
