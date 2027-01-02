---
name: freeze
description: Restrict agent file edits to explicit directories via `.scratch/freeze.json`. Invoke with /freeze.
disable-model-invocation: true
---

# Freeze (Directory Edit-Lock)

Manual-only (`disable-model-invocation: true`). Restricts all agent file mutations (direct file tools and shell writes gated by `apps/engine/agent_pre_tool_gate.py`) to explicit repo-relative paths during focused debugging or risky refactors.

## Commands

```bash
# Lock edits to one or more directories or files
mkdir -p .scratch && ./apps/engine/.venv/bin/python3 apps/engine/gate_policies.py --freeze-json apps/web/src/routes/ --reason "focused route refactor" > .scratch/freeze.json

# Inspect active scope
./apps/engine/.venv/bin/python3 apps/engine/gate_policies.py --freeze-status

# Clear lock when ready to edit elsewhere or /ship
rm -f .scratch/freeze.json
```

## Rules

1. **Deterministic enforcement**: `apps/engine/gate_policies.py` denies edits outside the active freeze paths (resolving symlinks) and fails closed if `.scratch/freeze.json` is malformed.
2. **Self-protection**: Modifying or removing `.scratch/freeze.json` (or creating symlinks via `ln` while frozen) prompts for explicit user approval (`ask`) so an agent cannot silently widen its own scope.
3. **Reads stay open**: Non-`.env` file reads remain allowed for context; Red-Line paths inside the frozen scope still require approval.
4. **Before `/ship`**: Clear the freeze (`rm -f .scratch/freeze.json`) if landing requires touching wiki or spec files outside the locked directory.
