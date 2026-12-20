/**
 * Deterministic turn-finish gate extension for Pi.
 *
 * Ensures planning, coding, review, and deploy turns end with the 2-line State/Next footer,
 * updates the Pi status bar with live git cleanliness, and vetoes false READY_TO_SHIP claims
 * via at most one invisible continuation nudge per user turn during agent_before_settle.
 *
 * Deduplicates registration via globalThis so repo (.pi/extensions/) and global
 * (~/.pi/agent/extensions/) copies never double-fire in the same Pi process.
 */
import { execFileSync } from 'node:child_process';
import { existsSync, realpathSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const REGISTRY_KEY = '__piFinishGateRegistered';
const VALID_STATES = new Set([
    'ALIGNING',
    'PLAN_READY',
    'CODING',
    'VERIFYING',
    'BLOCKED',
    'READY_TO_SHIP',
    'SHIPPED',
]);
const EDIT_TOOLS = new Set(['write', 'edit']);
const COMM_PROMPT_ADDENDUM = [
    '',
    '## Communication & Goal Framing (.agents/rules/communication.md)',
    'Action or answer on line 1; target <= 10 lines by default (cap lists at 5; suppress tangents; "explain" overrides).',
    'On vague requests, reply with a 3-line Goal Card (`Goal:` / `Done when:` / `Not doing:`) and wait for "go" or a tweak.',
].join('\n');
const FOOTER_PROMPT_ADDENDUM = [
    '',
    '## Turn Status Footer (MANDATORY)',
    'End every planning, coding, review, or deploy reply with these exact 2 lines (omit only on pure Q&A):',
    'State: <ALIGNING|PLAN_READY|CODING|VERIFYING|BLOCKED|READY_TO_SHIP|SHIPPED>',
    'Next:  <one concrete action or exact reply needed next>',
    'Never report READY_TO_SHIP before verification passes (uncommitted verified worktrees are READY_TO_SHIP); use VERIFYING only while a check is actively running.',
].join('\n');

interface PiCheckResult {
    ok: boolean;
    status_line: string;
    nudge_reason: string;
}

interface TextPart {
    type?: string;
    text?: string;
}

interface SessionMessage {
    role?: string;
    content?: string | TextPart[];
}

interface ExtensionContext {
    cwd?: string;
    ui?: {
        setStatus?: (key: string, text: string | undefined) => void;
    };
}

interface PiExtensionAPI {
    on: (
        event: string,
        handler: (event: Record<string, unknown>, ctx?: ExtensionContext) => Promise<unknown> | unknown,
    ) => void;
}

function resolveStatusScript(cwd: string): string | null {
    const cwdCandidate = resolve(cwd, 'apps/engine/agent_finish_status.py');
    if (existsSync(cwdCandidate)) {
        return cwdCandidate;
    }
    try {
        const extDir = dirname(realpathSync(fileURLToPath(import.meta.url)));
        const siblingCandidate = resolve(extDir, '../../apps/engine/agent_finish_status.py');
        if (existsSync(siblingCandidate)) {
            return siblingCandidate;
        }
    } catch {
        return null;
    }
    return null;
}

function fallbackGitCheck(
    cwd: string,
    text: string,
    edited: boolean,
    verifyPassed: boolean,
): PiCheckResult {
    try {
        const top = execFileSync('git', ['-C', cwd, 'rev-parse', '--show-toplevel'], {
            encoding: 'utf8',
            timeout: 3000,
            stdio: ['ignore', 'pipe', 'ignore'],
        }).trim();
        if (!top) {
            return { ok: true, status_line: 'non-git', nudge_reason: '' };
        }
        const branch = execFileSync('git', ['-C', cwd, 'rev-parse', '--abbrev-ref', 'HEAD'], {
            encoding: 'utf8',
            timeout: 3000,
            stdio: ['ignore', 'pipe', 'ignore'],
        }).trim();
        const porcelain = execFileSync('git', ['-C', cwd, 'status', '--porcelain'], {
            encoding: 'utf8',
            timeout: 3000,
            stdio: ['ignore', 'pipe', 'ignore'],
        });
        const dirtyCount = porcelain
            .split('\n')
            .map((line) => line.trim())
            .filter(Boolean).length;

        const tree = dirtyCount === 0 ? 'clean' : `${dirtyCount} dirty`;
        const suffix = verifyPassed ? ' | VERIFIED' : '';
        const statusLine = `${branch} | ${tree}${suffix}`;

        const stateMatches = [...text.matchAll(/^\s*(?:\*\*|`)?State(?:\*\*|`)?\s*:\s*`?([A-Z_]+)`?\s*$/gm)];
        const rawState = stateMatches.length > 0 ? stateMatches[stateMatches.length - 1][1] : null;
        const validState = rawState && VALID_STATES.has(rawState) ? rawState : null;
        const nextMatches = [...text.matchAll(/^\s*(?:\*\*|`)?Next(?:\*\*|`)?\s*:\s*(.+?)\s*$/gm)];
        const hasNext = nextMatches.length > 0 && nextMatches[nextMatches.length - 1][1].trim().length > 0;
        const claimsReady = validState === 'READY_TO_SHIP' || /Ready\s+to\s+\/ship\s*:\s*YES\b/i.test(text);

        if (claimsReady && dirtyCount > 0 && !verifyPassed) {
            return {
                ok: false,
                status_line: statusLine,
                nudge_reason: `Cannot report READY_TO_SHIP: git branch \`${branch}\` has ${dirtyCount} uncommitted file(s) and no passing verification after the edits. Run verification, or report \`State: CODING\` / \`State: VERIFYING\` while a check is running.`,
            };
        }
        if ((edited || claimsReady) && (!validState || !hasNext)) {
            return {
                ok: false,
                status_line: statusLine,
                nudge_reason: `End this reply with the mandatory 2-line footer (\`State: <ALIGNING|PLAN_READY|CODING|VERIFYING|BLOCKED|READY_TO_SHIP|SHIPPED>\` and \`Next: <one concrete action>\`). Real git state: ${statusLine}.`,
            };
        }
        return { ok: true, status_line: statusLine, nudge_reason: '' };
    } catch {
        return { ok: true, status_line: 'non-git', nudge_reason: '' };
    }
}

function runFinishCheck(
    cwd: string,
    text: string,
    edited: boolean,
    verifyPassed: boolean,
): PiCheckResult {
    const scriptPath = resolveStatusScript(cwd);
    if (!scriptPath) {
        return fallbackGitCheck(cwd, text, edited, verifyPassed);
    }
    try {
        const stdout = execFileSync('python3', [scriptPath, '--pi-check'], {
            input: JSON.stringify({ cwd, text, edited, verify_passed: verifyPassed }),
            encoding: 'utf8',
            timeout: 4000,
        });
        const parsed = JSON.parse(stdout) as Partial<PiCheckResult>;
        return {
            ok: Boolean(parsed.ok ?? true),
            status_line: String(parsed.status_line ?? ''),
            nudge_reason: String(parsed.nudge_reason ?? ''),
        };
    } catch {
        return fallbackGitCheck(cwd, text, edited, verifyPassed);
    }
}

function extractLastAssistantText(messages: unknown): string {
    if (!Array.isArray(messages)) {
        return '';
    }
    for (let i = messages.length - 1; i >= 0; i -= 1) {
        const msg = messages[i] as SessionMessage | undefined;
        if (!msg || msg.role !== 'assistant') {
            continue;
        }
        if (typeof msg.content === 'string') {
            return msg.content;
        }
        if (Array.isArray(msg.content)) {
            return msg.content
                .filter((part) => part && part.type === 'text' && typeof part.text === 'string')
                .map((part) => part.text ?? '')
                .join('\n');
        }
    }
    return '';
}

function commandPassedVerify(args: unknown): boolean {
    if (!args || typeof args !== 'object') {
        return false;
    }
    const record = args as Record<string, unknown>;
    const command = String(record.command ?? record.cmd ?? '');
    const segments = command.split(/(?:&&|\|\||[;|\n])/);
    return segments.some((rawSeg) => {
        const seg = rawSeg.trim();
        if (!seg || /--hotspots\b/.test(seg)) {
            return false;
        }
        return /^(?:(?:[A-Za-z_][A-Za-z0-9_]*=\S+\s+)*(?:(?:bash|sh)\s+)?(?:\.\/|\S*\/)?(?:\.agents\/skills\/verify\/scripts\/)?verify\.sh)(?:\s|$)/.test(
            seg,
        );
    });
}

function commandMutatesFiles(args: unknown): boolean {
    if (!args || typeof args !== 'object') {
        return false;
    }
    const record = args as Record<string, unknown>;
    const command = String(record.command ?? record.cmd ?? '');
    return (
        /(?:^|[;&|\n]\s*)(?:\S*\/)?ruff\s+format\b(?!.*--check)/.test(command) ||
        /(?:^|[;&|\n]\s*)(?:pnpm\s+(?:exec\s+)?|npx\s+)?biome\s+(?:check|format)\b.*--write\b/.test(command) ||
        /(?:^|[;&|\n]\s*)(?:pnpm\s+(?:exec\s+)?|npx\s+)?prettier\b.*--write\b/.test(command) ||
        /(?:^|[;&|\n]\s*)sed\s+-[a-zA-Z]*i/.test(command)
    );
}

export default function registerFinishGate(pi: PiExtensionAPI): void {
    const globalRegistry = globalThis as Record<string, unknown>;
    if (globalRegistry[REGISTRY_KEY]) {
        return;
    }
    globalRegistry[REGISTRY_KEY] = true;

    let editedThisTurn = false;
    let verifyPassedThisTurn = false;
    let nudgesThisTurn = 0;
    const pendingVerifyCalls = new Set<string>();
    const pendingMutateCalls = new Set<string>();

    const refreshStatus = (ctx?: ExtensionContext): void => {
        const cwd = ctx?.cwd ?? process.cwd();
        const result = runFinishCheck(cwd, '', false, verifyPassedThisTurn);
        if (result.status_line && result.status_line !== 'non-git') {
            ctx?.ui?.setStatus?.('finish-gate', result.status_line);
        }
    };

    pi.on('session_start', (_event, ctx) => {
        refreshStatus(ctx);
    });

    pi.on('before_agent_start', (event) => {
        if (event.messageType === 'user') {
            editedThisTurn = false;
            verifyPassedThisTurn = false;
            nudgesThisTurn = 0;
            pendingVerifyCalls.clear();
            pendingMutateCalls.clear();
        }
        const currentPrompt = typeof event.systemPrompt === 'string' ? event.systemPrompt : '';
        if (currentPrompt) {
            const parts: string[] = [];
            if (!currentPrompt.includes('.agents/rules/communication.md')) {
                parts.push(COMM_PROMPT_ADDENDUM);
            }
            if (!currentPrompt.includes('READY_TO_SHIP')) {
                parts.push(FOOTER_PROMPT_ADDENDUM);
            }
            if (parts.length > 0) {
                return { systemPrompt: `${currentPrompt}\n${parts.join('\n')}` };
            }
        }
        return undefined;
    });

    pi.on('tool_execution_start', (event) => {
        const toolName = String(event.toolName ?? event.name ?? '');
        const callId = String(event.toolCallId ?? '');
        if (callId && toolName === 'bash') {
            if (commandPassedVerify(event.args)) {
                pendingVerifyCalls.add(callId);
            } else if (commandMutatesFiles(event.args)) {
                pendingMutateCalls.add(callId);
            }
        }
    });

    pi.on('tool_execution_end', (event, ctx) => {
        const toolName = String(event.toolName ?? event.name ?? '');
        const callId = String(event.toolCallId ?? '');
        const isError = Boolean(event.isError);
        const wasVerifyCall = callId ? pendingVerifyCalls.delete(callId) : false;
        const wasMutateCall = callId ? pendingMutateCalls.delete(callId) : false;
        if (!isError && (EDIT_TOOLS.has(toolName) || (toolName === 'bash' && wasMutateCall))) {
            editedThisTurn = true;
            verifyPassedThisTurn = false;
        } else if (!isError && toolName === 'bash' && wasVerifyCall) {
            verifyPassedThisTurn = true;
        }
        refreshStatus(ctx);
    });

    pi.on('agent_before_settle', (event, ctx) => {
        if (event.outcome !== 'completed' || nudgesThisTurn >= 1) {
            return undefined;
        }
        const cwd = ctx?.cwd ?? process.cwd();
        const contextObj = event.context as { contextMessages?: unknown } | undefined;
        const lastText = extractLastAssistantText(contextObj?.contextMessages);
        const result = runFinishCheck(cwd, lastText, editedThisTurn, verifyPassedThisTurn);
        if (result.status_line && result.status_line !== 'non-git') {
            ctx?.ui?.setStatus?.('finish-gate', result.status_line);
        }
        if (!result.ok && result.nudge_reason) {
            nudgesThisTurn += 1;
            return {
                entries: [
                    {
                        type: 'custom_message',
                        customType: 'finish-gate-nudge',
                        content: result.nudge_reason,
                        display: false,
                    },
                ],
                continue: true,
            };
        }
        return undefined;
    });
}
