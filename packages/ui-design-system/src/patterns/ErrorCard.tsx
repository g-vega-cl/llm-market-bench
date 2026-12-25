import { cn } from '../lib/cn';
import { Button } from '../primitives/Button';

/**
 * ErrorCard pattern.
 */

export interface ErrorCardProps {
    title?: string;
    message: string;
    className?: string;
    onRetry?: () => void;
}

export function ErrorCard({ title = 'Error', message, className, onRetry }: ErrorCardProps) {
    return (
        <div
            className={cn(
                'w-full max-w-2xl rounded border border-terracotta/40 bg-terracotta-tint p-4 flex flex-col gap-3',
                className,
            )}
        >
            <div className="flex flex-col gap-1">
                <h3 className="text-sm font-semibold text-terracotta">{title}</h3>
                <p className="type-body-sm text-ink">{message}</p>
            </div>
            {onRetry && (
                <div>
                    <Button
                        type="button"
                        variant="solid"
                        size="sm"
                        colorScheme="danger"
                        onClick={onRetry}
                    >
                        Retry
                    </Button>
                </div>
            )}
        </div>
    );
}
