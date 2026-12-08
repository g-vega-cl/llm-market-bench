"""Hermetic TDD tests for .pi/extensions/telegram-workflow-commands.ts."""

import json
import os
import shutil
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
PI_EXT_PATH = REPO_ROOT / ".pi" / "extensions" / "telegram-workflow-commands.ts"


def test_pi_telegram_workflow_commands_extension_exists():
    """Repo .pi/extensions/telegram-workflow-commands.ts must exist."""
    assert PI_EXT_PATH.is_file(), "Missing .pi/extensions/telegram-workflow-commands.ts"


def test_pi_telegram_workflow_commands_runtime_behavior(tmp_path):
    """Execute extension in Node to verify verify/ship registration, args forwarding, reload dedup, and graceful noop."""
    node_bin = shutil.which("node")
    assert node_bin, "node binary must be available to test .pi/extensions/telegram-workflow-commands.ts"

    fake_agent_dir = tmp_path / "pi-agent"
    commands_api = fake_agent_dir / "npm" / "node_modules" / "@llblab" / "pi-telegram" / "dist" / "api" / "commands.js"
    commands_api.parent.mkdir(parents=True)
    commands_api.write_text(
        """
const REGISTRY_KEY = '__mockPiTelegramCommands__';
function getRegistry() {
    if (!globalThis[REGISTRY_KEY]) {
        globalThis[REGISTRY_KEY] = new Map();
    }
    return globalThis[REGISTRY_KEY];
}
export function registerTelegramCommand(reg) {
    const registry = getRegistry();
    if (!/^[a-z0-9_]{1,32}$/.test(reg.name)) {
        throw new Error(`Invalid Telegram command name: ${reg.name}`);
    }
    if (reg.showInMenu && (!reg.emoji || reg.emoji.length > 8)) {
        throw new Error(`Visible Telegram command requires valid emoji: ${reg.name}`);
    }
    if (registry.has(reg.name)) {
        throw new Error(`Telegram command is already registered: ${reg.name}`);
    }
    registry.set(reg.name, reg);
    return () => {
        if (registry.get(reg.name) === reg) {
            registry.delete(reg.name);
        }
    };
}
""",
        encoding="utf-8",
    )

    empty_agent_dir = tmp_path / "empty-agent"
    empty_agent_dir.mkdir()

    harness = tmp_path / "run_ext.mjs"
    harness.write_text(
        f"""
import assert from 'node:assert/strict';
import registerWorkflowCommands from {json.dumps(PI_EXT_PATH.as_uri())};

// 1. Missing @llblab/pi-telegram package must be a silent no-op.
process.env.PI_CODING_AGENT_DIR = {json.dumps(str(empty_agent_dir))};
await registerWorkflowCommands({{}});
assert.equal(globalThis.__mockPiTelegramCommands__, undefined);

// 2. Installed @llblab/pi-telegram registers /verify and /ship in menu.
process.env.PI_CODING_AGENT_DIR = {json.dumps(str(fake_agent_dir))};
await registerWorkflowCommands({{}});
const registry = globalThis.__mockPiTelegramCommands__;
assert.ok(registry instanceof Map, 'expected mock command registry');
assert.deepEqual([...registry.keys()].sort(), ['ship', 'verify']);

for (const name of ['verify', 'ship']) {{
    const entry = registry.get(name);
    assert.equal(entry.showInMenu, true, `${{name}} must set showInMenu: true`);
    assert.ok(typeof entry.description === 'string' && entry.description.length > 0);
    assert.ok(typeof entry.emoji === 'string' && entry.emoji.length > 0 && entry.emoji.length <= 8);
}}

const prompts = [];
const makeCtx = (name, args) => ({{
    name,
    args,
    reply: async () => {{}},
    enqueuePrompt: async (prompt) => {{ prompts.push(prompt); }},
}});

await registry.get('verify').handler(makeCtx('verify', ''));
await registry.get('verify').handler(makeCtx('verify', '  --engine  '));
await registry.get('ship').handler(makeCtx('ship', ''));
await registry.get('ship').handler(makeCtx('ship', 'pr'));

assert.deepEqual(prompts, [
    '/skill:verify',
    '/skill:verify --engine',
    '/skill:ship',
    '/skill:ship pr',
]);

// 3. Re-running factory (Pi /reload) must dispose previous entries cleanly without duplicate errors.
await registerWorkflowCommands({{}});
assert.deepEqual([...registry.keys()].sort(), ['ship', 'verify']);
console.log('OK');
""",
        encoding="utf-8",
    )

    env = {k: v for k, v in os.environ.items() if k != "PI_CODING_AGENT_DIR"}
    res = subprocess.run([node_bin, str(harness)], env=env, capture_output=True, text=True, check=False)
    assert res.returncode == 0, f"Node extension test failed:\nSTDOUT: {res.stdout}\nSTDERR: {res.stderr}"
    assert "OK" in res.stdout
