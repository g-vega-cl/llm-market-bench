import { Button } from '@llm-market-bench/ui-design-system';
import { useNavigate } from '@tanstack/react-router';
import { useState } from 'react';
import { forkRecipeFn } from '~/features/recipes/api/fork-recipe';
import { assertServerFnResult } from '~/lib/server-fn';

interface ForkPromptButtonProps {
    recipeId: string;
    /** Signed-out visitors are sent to the auth card, then back here. */
    isSignedIn: boolean;
}

/**
 * Fork a public prompt into the visitor own bot and open it in the Studio.
 *
 * The fork is the only write the prompt library offers: it copies the graph into
 * a row the caller owns, so the existing editor, quota and backtest paths apply
 * unchanged. Errors render in flow; a sign-in wall is a redirect, not an error.
 */
export function ForkPromptButton({ recipeId, isSignedIn }: ForkPromptButtonProps) {
    const navigate = useNavigate();
    const [isForking, setIsForking] = useState(false);
    const [error, setError] = useState<string | null>(null);

    const handleFork = async () => {
        if (!isSignedIn) {
            await navigate({
                to: '/login',
                search: { redirect: `/prompts/${recipeId}` },
            });
            return;
        }
        setIsForking(true);
        setError(null);
        try {
            const created = assertServerFnResult(
                await forkRecipeFn({ data: { recipeId } }),
                'Forking prompt',
            );
            await navigate({
                to: '/recipes/$recipeId/edit',
                params: { recipeId: created.id },
            });
        } catch (err) {
            const message = err instanceof Error ? err.message : 'Failed to fork prompt';
            if (/unauthorized|sign in/i.test(message)) {
                await navigate({
                    to: '/login',
                    search: { redirect: `/prompts/${recipeId}` },
                });
                return;
            }
            setError(message);
        } finally {
            setIsForking(false);
        }
    };

    return (
        <div className="flex flex-col gap-2">
            <Button
                type="button"
                size="sm"
                variant="solid"
                colorScheme="accent"
                isLoading={isForking}
                onClick={handleFork}
            >
                {isSignedIn ? 'Fork and edit in Studio' : 'Sign in to fork'}
            </Button>
            {error && (
                <p role="alert" className="text-xs font-normal text-danger">
                    {error}
                </p>
            )}
        </div>
    );
}
