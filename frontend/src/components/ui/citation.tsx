'use client';

import React, { useMemo } from 'react';
import ReactMarkdown from 'react-markdown';
import { FileText, ExternalLink } from 'lucide-react';
import { cn } from '@/lib/utils';

export interface CitationProps extends React.HTMLAttributes<HTMLSpanElement> {
  fileName: string;
  pageNumbers?: number[];
  documentId?: string;
}

export interface CitationSourceRef {
  file_name: string;
  document_title?: string;
  document_id?: string;
  exact_text_chunk?: string;
}

export function Citation({
  fileName,
  pageNumbers = [],
  className,
  ...props
}: CitationProps) {
  const formatPages = (pages: number[]) => {
    if (!pages || pages.length === 0) return '';
    if (pages.length === 1) return `p.${pages[0]}`;

    const sorted = [...pages].sort((a, b) => a - b);
    const contiguous = sorted.every((p, idx) => idx === 0 || p === sorted[idx - 1] + 1);
    if (contiguous && sorted.length > 1) {
      return `pp.${sorted[0]}-${sorted[sorted.length - 1]}`;
    }

    return `pp.${sorted.join(', ')}`;
  };

  const pageStr = formatPages(pageNumbers);

  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-xs font-medium cursor-pointer transition-all duration-150",
        "bg-primary/10 text-primary border border-primary/15",
        "hover:bg-primary/20 hover:border-primary/30 hover:shadow-sm",
        "active:scale-[0.97]",
        className
      )}
      title={`Source: ${fileName}${pageNumbers.length ? ` (Pages: ${pageNumbers.join(', ')})` : ''}`}
      onClick={(e) => {
        if (props.onClick) {
          props.onClick(e as any);
        }
      }}
      {...props}
    >
      <FileText className="w-3 h-3 opacity-70" />
      <span className="max-w-[140px] truncate">{fileName.replace(/\.pdf$/i, '')}</span>
      {pageStr && <span className="opacity-60 text-[10px]">{pageStr}</span>}
      <ExternalLink className="w-2.5 h-2.5 opacity-40" />
    </span>
  );
}

interface CitationMarkdownProps {
  content: string;
  sources?: CitationSourceRef[];
  onCitationClick?: (documentId: string, page: number, exactTextChunk: string) => void;
  variant?: 'chat' | 'panel';
}

export function CitationMarkdown({
  content,
  sources,
  onCitationClick,
  variant = 'chat',
}: CitationMarkdownProps) {
  const processedContent = useMemo(() => {
    if (!content) return '';
    return content.replace(/\[(.*?)\]/g, (match, contentStr) => {
      const parts = contentStr.split(',');
      const fileCandidate = parts[0].trim();
      let page = 1;

      if (parts.length > 1) {
        const pageMatch = parts[1].match(/\d+/);
        if (pageMatch) page = parseInt(pageMatch[0], 10);
      }

      const source = sources?.find(
        (s) =>
          s.file_name.toLowerCase() === fileCandidate.toLowerCase() ||
          (s.document_title || '').toLowerCase() === fileCandidate.toLowerCase() ||
          fileCandidate.toLowerCase().includes(s.file_name.toLowerCase())
      );

      if (source) {
        return `[${contentStr}](citation://${encodeURIComponent(source.file_name)}/${page})`;
      }
      return match;
    });
  }, [content, sources]);

  return (
    <ReactMarkdown
      urlTransform={(value) => value}
      components={{
        a: ({ href, children, ...props }) => {
          if (href?.startsWith('citation://')) {
            const parts = href.replace('citation://', '').split('/');
            const file = decodeURIComponent(parts[0]);
            const page = parseInt(parts[1], 10);
            const source = sources?.find(
              (s) => s.file_name.toLowerCase() === file.toLowerCase()
            );

            return (
              <button
                type="button"
                onClick={() => {
                  // document_id, not file_url: internal storage:// URIs are not fetchable by browsers.
                  if (source?.document_id && onCitationClick) {
                    onCitationClick(source.document_id, page, source.exact_text_chunk || '');
                  }
                }}
                className={
                  variant === 'panel'
                    ? 'inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-xs font-medium transition-all duration-200 mx-1 border cursor-pointer align-baseline bg-primary/20 text-blue-300 border-primary/30 hover:bg-primary/30 hover:shadow-[0_0_10px_rgba(59,130,246,0.3)] hover:-translate-y-[1px]'
                    : cn(
                        'inline-flex items-center gap-1 px-1.5 py-0.5 rounded-md text-xs font-medium transition-all duration-150 mx-0.5 border cursor-pointer align-baseline',
                        source?.document_id
                          ? 'bg-primary/15 text-primary border-primary/20 hover:bg-primary/25 hover:border-primary/40'
                          : 'bg-muted text-muted-foreground border-border cursor-not-allowed opacity-60'
                      )
                }
                title={
                  variant === 'panel'
                    ? 'View in document'
                    : source?.document_id
                      ? 'Open in document viewer'
                      : 'Document unavailable'
                }
              >
                {children}
                {variant === 'chat' && source?.document_id && (
                  <ExternalLink className="w-2.5 h-2.5 opacity-60" />
                )}
              </button>
            );
          }

          return (
            <a
              className={
                variant === 'panel'
                  ? 'text-blue-500 hover:underline font-medium'
                  : 'text-primary hover:underline font-medium'
              }
              target="_blank"
              rel="noopener noreferrer"
              href={href}
              {...props}
            >
              {children}
            </a>
          );
        },
        ...(variant === 'chat'
          ? {
              code: ({ className, children, ...props }: any) => {
                const isInline = !className;
                return isInline ? (
                  <code
                    className="bg-primary/10 px-1.5 py-0.5 rounded-md border border-primary/15 text-primary text-[13px] font-mono"
                    {...props}
                  >
                    {children}
                  </code>
                ) : (
                  <code className={className} {...props}>
                    {children}
                  </code>
                );
              },
            }
          : {}),
      }}
    >
      {processedContent}
    </ReactMarkdown>
  );
}
