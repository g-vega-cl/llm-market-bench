/**
 * Registers /verify and /ship in @llblab/pi-telegram's native Telegram "/" menu.
 *
 * Pi exposes .pi/skills/* as /skill:<name>, which Telegram Bot API rejects because
 * colons are invalid in BotCommand names. This extension bridges /verify and /ship
 * into Pi's skill invocations via @llblab/pi-telegram's public command registry.
 */
import { existsSync } from 'node:fs';
import { homedir } from 'node:os';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';

const DISPOSERS_KEY = '__piTelegramWorkflowCommandsDisposers';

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
];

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
                        const trimmed = ctx.args.trim();
                        const prompt = trimmed
                            ? `/skill:${spec.skill} ${trimmed}`
                            : `/skill:${spec.skill}`;
                        await ctx.enqueuePrompt(prompt);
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
