#!/usr/bin/env bash
# Launcher for the domain expiry watch. The logic lives in scripts/domain_expiry.py so the
# bootstrap/registry fallback is covered by tests; this file exists because the Hermes
# no_agent job invokes a script from its own scripts directory.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec "$here/../.venv/bin/python3" "$here/domain_expiry.py" "$@"
