import type React from 'react';
import { parseInlineMarkdown } from './markdown-inline';
import { type Block, type ListBlock, parseBlocks } from './markdown-parse';

export interface MarkdownContentProps {
    content: string;
    className?: string;
}

const TEXT = 'text-xs text-ink leading-relaxed font-normal';

function renderList(list: ListBlock): React.ReactNode {
    const Tag = list.ordered ? 'ol' : 'ul';
    const style = list.ordered ? 'list-decimal' : 'list-disc';
    return (
        <Tag key={list.id} className={`${style} list-inside flex flex-col gap-1.5 ${TEXT} pl-2`}>
            {list.items.map((item) => (
                <li key={item.id} className="leading-relaxed marker:text-accent font-normal">
                    {parseInlineMarkdown(item.text)}
                    {item.children.map(renderList)}
                </li>
            ))}
        </Tag>
    );
}

function renderHeading(level: number, text: string, key: string): React.ReactNode {
    const children = parseInlineMarkdown(text);
    if (level === 1) {
        return (
            <h1
                key={key}
                className="text-sm font-bold font-display uppercase tracking-wider text-ink"
            >
                {children}
            </h1>
        );
    }
    if (level === 2) {
        return (
            <h2
                key={key}
                className="text-sm font-bold font-display uppercase tracking-wider text-ink border-b border-rule pb-1"
            >
                {children}
            </h2>
        );
    }
    if (level === 3) {
        return (
            <h3 key={key} className="text-sm font-bold text-ink tracking-tight">
                {children}
            </h3>
        );
    }
    return (
        <h4 key={key} className="text-sm font-bold text-ink">
            {children}
        </h4>
    );
}

function renderTable(block: Extract<Block, { kind: 'table' }>): React.ReactNode {
    return (
        <div key={block.id} className="overflow-x-auto">
            <table className="min-w-full divide-y divide-rule text-xs font-normal text-left border border-rule rounded">
                <thead>
                    <tr>
                        {block.headers.map((h) => (
                            <th
                                key={h.id}
                                className="px-3 py-2 bg-stone font-bold text-sm text-ink"
                            >
                                {parseInlineMarkdown(h.text)}
                            </th>
                        ))}
                    </tr>
                </thead>
                <tbody>
                    {block.rows.map((row) => (
                        <tr key={row.id}>
                            {row.cells.map((cell) => (
                                <td
                                    key={cell.id}
                                    className="px-3 py-2 border-b border-rule text-xs font-normal text-ink"
                                >
                                    {parseInlineMarkdown(cell.text)}
                                </td>
                            ))}
                        </tr>
                    ))}
                </tbody>
            </table>
        </div>
    );
}

function renderParagraph(block: Extract<Block, { kind: 'para' }>): React.ReactNode {
    const parts: React.ReactNode[] = [];
    let n = 0;
    for (const line of block.lines) {
        if (n > 0) parts.push(<br key={`${block.id}-br${n}`} />);
        parts.push(<span key={`${block.id}-l${n}`}>{parseInlineMarkdown(line)}</span>);
        n++;
    }
    return (
        <p key={block.id} className={TEXT}>
            {parts}
        </p>
    );
}

function renderBlock(block: Block): React.ReactNode {
    switch (block.kind) {
        case 'heading':
            return renderHeading(block.level, block.text, block.id);
        case 'hr':
            return <hr key={block.id} className="border-0 border-t border-rule" />;
        case 'code':
            return (
                <pre
                    key={block.id}
                    className="bg-stone text-ink font-mono text-xs font-normal p-3 overflow-x-auto whitespace-pre-wrap break-words rounded"
                >
                    {block.text}
                </pre>
            );
        case 'quote':
            return (
                <blockquote
                    key={block.id}
                    className="border-l-2 border-accent pl-4 py-2 bg-surface text-xs font-normal text-ink italic"
                >
                    {parseInlineMarkdown(block.text)}
                </blockquote>
            );
        case 'table':
            return renderTable(block);
        case 'list':
            return renderList(block);
        default:
            return renderParagraph(block);
    }
}

/**
 * Custom zero-dependency block & inline Markdown renderer for React.
 */
export function MarkdownBlocks({ content }: { content: string }) {
    return <>{parseBlocks(content).map(renderBlock)}</>;
}
