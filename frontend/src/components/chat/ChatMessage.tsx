import React, { useMemo, useState } from 'react';
import { User, Bot, Copy, Check } from 'lucide-react';
import { cn } from '@/lib/utils';
import { Citation, CitationMarkdown } from '@/components/ui/citation';
import type { ChatMessage as ChatMessageType, ChatSource } from '@/hooks/use-chat-stream';

interface ChatMessageProps {
  message: ChatMessageType;
  isStreaming?: boolean;
  onCitationClick?: (documentId: string, page: number, exactTextChunk: string) => void;
}

export function ChatMessage({ message, isStreaming, onCitationClick }: ChatMessageProps) {
  const isUser = message.role === 'user';
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    if (!message.content) return;
    try {
      await navigator.clipboard.writeText(message.content);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      // Clipboard is unavailable over plain HTTP and when permission is
      // refused. Silently leaving the icon unchanged is the honest signal.
    }
  };

  const uniqueSources = useMemo(() => {
    if (!message.sources || message.sources.length === 0) return [];
    const sourceMap = new Map<string, ChatSource>();
    message.sources.forEach(src => {
      if (!sourceMap.has(src.file_name)) {
        sourceMap.set(src.file_name, src);
      }
    });
    return Array.from(sourceMap.values());
  }, [message.sources]);

  return (
    <div className={cn(
      "group py-7 px-4 md:px-8 w-full transition-all duration-200",
      isUser
        ? "bg-transparent"
        : "bg-primary/[0.02] border-y border-border/30"
    )}>
      <div className="max-w-3xl mx-auto flex gap-4">
        {/* Avatar */}
        <div className="shrink-0 pt-0.5">
          {isUser ? (
            <div className="w-8 h-8 rounded-lg bg-muted flex items-center justify-center border border-border">
              <User className="w-4 h-4 text-muted-foreground" />
            </div>
          ) : (
            <div className="w-8 h-8 rounded-lg bg-primary/15 flex items-center justify-center border border-primary/20">
              <Bot className="w-4 h-4 text-primary" />
            </div>
          )}
        </div>

        {/* Content */}
        <div className="flex-1 min-w-0 space-y-3">
          {/* Role label */}
          <div className="flex items-center gap-2">
            <span className="text-sm font-medium text-foreground">
              {isUser ? 'You' : 'Mining AI'}
            </span>
            {!isUser && isStreaming && (
              <span className="flex items-center gap-1 text-[10px] text-primary/70 font-medium">
                <span className="w-1.5 h-1.5 bg-primary rounded-full animate-pulse" />
                generating
              </span>
            )}

            {/* Copy. Revealed on hover so the transcript stays quiet at rest,
                but kept focusable so it is reachable from the keyboard. */}
            {!isUser && message.content && !isStreaming && (
              <button
                type="button"
                onClick={handleCopy}
                aria-label={copied ? 'Copied' : 'Copy message'}
                className={cn(
                  "ml-auto inline-flex items-center gap-1.5 rounded-md px-2 py-1 text-[11px] font-medium",
                  "text-muted-foreground/70 opacity-0 transition-all duration-150",
                  "hover:bg-muted hover:text-foreground focus-visible:opacity-100",
                  "group-hover:opacity-100",
                  copied && "opacity-100 text-emerald-400"
                )}
              >
                {copied ? <Check className="w-3 h-3" /> : <Copy className="w-3 h-3" />}
                {copied ? 'Copied' : 'Copy'}
              </button>
            )}
          </div>

          {/* Message body */}
          <div className="prose prose-sm dark:prose-invert max-w-none min-w-0 break-words [&_pre]:overflow-x-auto [&_pre]:max-w-full [&_table]:block [&_table]:overflow-x-auto prose-p:leading-relaxed prose-p:text-foreground/85 prose-headings:text-foreground prose-strong:text-foreground prose-pre:bg-muted prose-pre:border prose-pre:border-border prose-code:text-primary prose-code:bg-primary/10 prose-code:px-1.5 prose-code:py-0.5 prose-code:rounded prose-code:text-[13px] prose-code:before:content-none prose-code:after:content-none">
            {message.content ? (
              <>
              <CitationMarkdown
                content={message.content}
                sources={message.sources}
                onCitationClick={onCitationClick}
                variant="chat"
              />
              {isStreaming && (
                <span
                  aria-hidden
                  className="ml-0.5 inline-block h-4 w-[2px] translate-y-0.5 rounded-full bg-primary animate-caret-blink"
                />
              )}
              </>
            ) : (
              isStreaming && (
                <div className="flex items-center gap-3 text-muted-foreground">
                  <span className="flex items-center gap-1">
                    <span className="w-1.5 h-1.5 bg-primary/70 rounded-full animate-bounce [animation-delay:0ms]" />
                    <span className="w-1.5 h-1.5 bg-primary/70 rounded-full animate-bounce [animation-delay:150ms]" />
                    <span className="w-1.5 h-1.5 bg-primary/70 rounded-full animate-bounce [animation-delay:300ms]" />
                  </span>
                  <span className="text-sm">Searching your documents…</span>
                </div>
              )
            )}
          </div>

          {/* Sources */}
          {!isUser && uniqueSources.length > 0 && (
            <div className="pt-4 mt-4 border-t border-border/30 animate-fade-in-up">
              <div className="flex items-center gap-2 mb-3">
                <span className="text-[10px] font-semibold uppercase tracking-widest text-muted-foreground/60">Sources</span>
                <div className="h-px flex-1 bg-border/30" />
                <span className="text-[10px] text-muted-foreground/40">{uniqueSources.length} document{uniqueSources.length > 1 ? 's' : ''}</span>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {uniqueSources.map((source, idx) => (
                  <Citation
                    key={idx}
                    fileName={source.file_name}
                    documentId={source.document_id}
                    pageNumbers={source.page_numbers}
                    onClick={() => {
                      if (source.document_id && onCitationClick) {
                        onCitationClick(source.document_id, source.page_numbers?.[0] || 1, source.exact_text_chunk || '');
                      }
                    }}
                  />
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
