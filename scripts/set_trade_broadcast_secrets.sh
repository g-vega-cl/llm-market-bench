#!/usr/bin/env bash
# Push the three trade-broadcast credentials from apps/engine/.env to GitHub
# Actions secrets. Values are read in-process and piped to `gh` — never printed,
# never placed in argv or shell history.
#
#   ./scripts/set_trade_broadcast_secrets.sh            # write secrets
#   ./scripts/set_trade_broadcast_secrets.sh --dry-run  # show which would be set
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE="${REPO_ROOT}/apps/engine/.env"
KEYS=(TELEGRAM_TRADE_BOT_TOKEN TELEGRAM_TRADE_CHAT_ID DISCORD_TRADE_WEBHOOK_URL)
DRY_RUN=0
[[ "${1:-}" == "--dry-run" ]] && DRY_RUN=1

[[ -f "${ENV_FILE}" ]] || { echo "missing ${ENV_FILE}" >&2; exit 1; }
command -v gh >/dev/null || { echo "gh not installed" >&2; exit 1; }

status=0
for key in "${KEYS[@]}"; do
  value="$(sed -n "s/^${key}=//p" "${ENV_FILE}" | tail -1 | tr -d '\r')"
  value="${value%\"}"; value="${value#\"}"; value="${value%\'}"; value="${value#\'}"
  if [[ -z "${value}" ]]; then
    echo "skip  ${key} (empty in apps/engine/.env)"
    status=1
    continue
  fi
  if (( DRY_RUN )); then
    echo "would set ${key} (${#value} chars)"
    continue
  fi
  printf '%s' "${value}" | gh secret set "${key}" --repo "$(gh repo view --json nameWithOwner -q .nameWithOwner)" >/dev/null
  echo "set   ${key}"
done

if (( status != 0 )); then
  echo "one or more keys are missing from apps/engine/.env" >&2
fi
exit "${status}"
