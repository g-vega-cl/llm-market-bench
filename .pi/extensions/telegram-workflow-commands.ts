/**
 * Registers /verify, /ship, and /grill_me in @llblab/pi-telegram's native Telegram "/" menu.
 *
 * Pi exposes .pi/skills/* as /skill:<name>, which Telegram Bot API rejects because
 * colons are invalid in BotCommand names, and @llblab/pi-telegram enqueues prompts
 * with a "[telegram] " prefix that bypasses Pi's /skill: expansion. This extension
 * reads .pi/skills/<skill>/SKILL.md at invocation time and enqueues Pi's canonical
 * <skill> prompt block so both /verify and manual-only /ship execute reliably.
 */
import { existsSync, readFileSync, realpathSync } from 'node:fs';
import { homedir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const DISPOSERS_KEY = '__piTelegramWorkflowCommandsDisposers';
const EXTENSION_DIR = dirname(fileURLToPath(import.meta.url));

interface TelegramCommandContext {
    readonly name: string;
    readonly args: string;
    reply(text: string): Promise<void> | void;
    enqueuePrompt(prompt: string): Promise<void> | void;
}

interface TelegramCommandRegistration {
    name: string;
    description?: string;
    order?: number;
    showInMenu?: boolean;
    emoji?: string;
    handler: (ctx: TelegramCommandContext) => Promise<void> | void;
}

type RegisterTelegramCommand = (registration: TelegramCommandRegistration) => () => void;

interface WorkflowCommandSpec {
    readonly name: string;
    readonly skill: string;
    readonly description: string;
    readonly emoji: string;
    readonly order: number;
}

const WORKFLOW_COMMANDS: readonly WorkflowCommandSpec[] = [
    {
        name: 'verify',
        skill: 'verify',
        description: 'Run 8-tier verification protocol',
        emoji: '✅',
        order: 10,
    },
    {
        name: 'ship',
        skill: 'ship',
        description: 'Land verified worktree and deploy',
        emoji: '🚀',
        order: 20,
    },
    {
        name: 'grill_me',
        skill: 'grill-me',
        description: 'Align on requirements before coding',
        emoji: '🧭',
        order: 30,
    },
];

function stripFrontmatter(content: string): string {
    const normalized = content.replace(/\r\n/g, '\n');
    if (!normalized.startsWith('---\n')) {
        return normalized;
    }
    const endIdx = normalized.indexOf('\n---', 4);
    if (endIdx === -1) {
        return normalized;
    }
    const afterClosing = endIdx + 4;
    if (afterClosing < normalized.length && normalized[afterClosing] !== '\n') {
        return normalized;
    }
    return normalized.slice(afterClosing);
}

function buildExpandedSkillPrompt(skillName: string, rawArgs: string): string | null {
    const skillLinkPath = resolve(EXTENSION_DIR, '..', 'skills', skillName, 'SKILL.md');
    if (!existsSync(skillLinkPath)) {
        return null;
    }
    const skillFilePath = realpathSync(skillLinkPath);
    const baseDir = dirname(skillFilePath);
    const body = stripFrontmatter(readFileSync(skillFilePath, 'utf-8')).trim();
    const skillBlock = `<skill name="${skillName}" location="${skillFilePath}">\nReferences are relative to ${baseDir}.\n\n${body}\n</skill>`;
    const trimmedArgs = rawArgs.trim();
    return trimmedArgs ? `${skillBlock}\n\n${trimmedArgs}` : skillBlock;
}

function resolveTelegramCommandsApiPath(): string | null {
    const agentDir = process.env.PI_CODING_AGENT_DIR?.trim() || join(homedir(), '.pi', 'agent');
    const candidate = join(
        agentDir,
        'npm',
        'node_modules',
        '@llblab',
        'pi-telegram',
        'dist',
        'api',
        'commands.js',
    );
    return existsSync(candidate) ? candidate : null;
}

function disposePreviousRegistrations(): void {
    const store = globalThis as Record<string, unknown>;
    const existing = store[DISPOSERS_KEY];
    if (!Array.isArray(existing)) {
        return;
    }
    for (const dispose of existing) {
        if (typeof dispose === 'function') {
            try {
                (dispose as () => void)();
            } catch (error) {
                console.error('[telegram-workflow-commands] Failed to dispose prior command:', error);
            }
        }
    }
    store[DISPOSERS_KEY] = [];
}

async function loadRegisterTelegramCommand(): Promise<RegisterTelegramCommand | null> {
    const apiPath = resolveTelegramCommandsApiPath();
    if (!apiPath) {
        return null;
    }
    const mod = (await import(pathToFileURL(apiPath).href)) as {
        registerTelegramCommand?: unknown;
    };
    return typeof mod.registerTelegramCommand === 'function'
        ? (mod.registerTelegramCommand as RegisterTelegramCommand)
        : null;
}

export default async function registerTelegramWorkflowCommands(_pi: unknown): Promise<void> {
    try {
        const registerTelegramCommand = await loadRegisterTelegramCommand();
        if (!registerTelegramCommand) {
            return;
        }

        disposePreviousRegistrations();
        const disposers: Array<() => void> = [];

        for (const spec of WORKFLOW_COMMANDS) {
            try {
                const dispose = registerTelegramCommand({
                    name: spec.name,
                    description: spec.description,
                    showInMenu: true,
                    emoji: spec.emoji,
                    order: spec.order,
                    handler: async (ctx) => {
                        const expanded = buildExpandedSkillPrompt(spec.skill, ctx.args);
                        if (!expanded) {
                            await ctx.reply(
                                `Skill "${spec.skill}" not found at .pi/skills/${spec.skill}/SKILL.md.`,
                            );
                            return;
                        }
                        await ctx.enqueuePrompt(expanded);
                    },
                });
                disposers.push(dispose);
            } catch (error) {
                console.error(
                    `[telegram-workflow-commands] Failed to register /${spec.name}:`,
                    error,
                );
            }
        }

        (globalThis as Record<string, unknown>)[DISPOSERS_KEY] = disposers;
    } catch (error) {
        console.error('[telegram-workflow-commands] Initialization error:', error);
    }
}
