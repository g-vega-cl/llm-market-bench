/**
 * Fail-closed Pi tool_call shim delegating bash and file-edit checks to apps/engine/agent_pre_tool_gate.py.
 * Discovered automatically from .pi/extensions/ across the main checkout and .worktrees/<slug>.
 */
import { execFileSync } from 'node:child_process';
import { realpathSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const EXT_DIR = dirname(realpathSync(fileURLToPath(import.meta.url)));
const GATE_SCRIPT = resolve(EXT_DIR, '../../apps/engine/agent_pre_tool_gate.py');
const GATED_TOOLS = new Set(['bash', 'write', 'edit', 'read']);

export default function registerBenchGate(pi: {
    on: (
        event: string,
        handler: (
            ev: Record<string, unknown>,
            ctx?: { hasUI?: boolean; ui?: { confirm?: (title: string, msg: string) => Promise<boolean> } },
        ) => Promise<{ block: boolean; reason?: string } | undefined>,
    ) => void;
}): void {
    pi.on('tool_call', async (event, ctx) => {
        const toolName = String(event.toolName ?? event.name ?? '');
        if (!GATED_TOOLS.has(toolName)) {
            return undefined;
        }
        try {
            const stdout = execFileSync('python3', [GATE_SCRIPT], {
                input: JSON.stringify(event),
                encoding: 'utf8',
                timeout: 5000,
            });
            const verdict = JSON.parse(stdout) as { decision?: string; reason?: string };
            if (verdict.decision === 'allow') {
                return undefined;
            }
            if (verdict.decision === 'ask' && ctx?.hasUI && process.env.PI_GOAL_AUTO_CONFIRM !== '1' && ctx.ui?.confirm) {
                const reason = verdict.reason ?? 'Confirm action?';
                const title = reason.startsWith('Merge & Edge Deploy')
                    ? 'Merge & Edge Deploy Gate'
                    : reason.startsWith('Red-Line')
                      ? 'Red-Line Protected Path'
                      : 'Safety Gate Confirmation';
                const confirmed = await ctx.ui.confirm(title, reason);
                if (confirmed) {
                    return undefined;
                }
            }
            return {
                block: true,
                reason: verdict.reason ?? 'Blocked by agent_pre_tool_gate.py',
            };
        } catch (err) {
            return {
                block: true,
                reason: `Safety gate failed closed: ${String(err)}`,
            };
        }
    });
}
