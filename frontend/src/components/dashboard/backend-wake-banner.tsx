'use client';

import { useEffect, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { Loader2, RefreshCw, Server } from 'lucide-react';
import { Button } from '@/components/ui/button';

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || 'http://localhost:8000';
const COLD_START_THRESHOLD_MS = 1800;

type WakeState = 'checking' | 'cold-starting' | 'ready' | 'error';

export function BackendWakeBanner() {
  const queryClient = useQueryClient();
  const [state, setState] = useState<WakeState>('checking');
  const [elapsedSec, setElapsedSec] = useState(0);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    const startedAt = Date.now();
    let slowTimer: ReturnType<typeof setTimeout> | null = null;
    let tickTimer: ReturnType<typeof setInterval> | null = null;

    setState('checking');
    setElapsedSec(0);

    slowTimer = setTimeout(() => {
      setState((prev) => (prev === 'checking' ? 'cold-starting' : prev));
      setElapsedSec(Math.round((Date.now() - startedAt) / 1000));
      tickTimer = setInterval(() => {
        setElapsedSec(Math.round((Date.now() - startedAt) / 1000));
      }, 1000);
    }, COLD_START_THRESHOLD_MS);

    const timeoutId = setTimeout(() => controller.abort(), 55_000);

    fetch(`${API_BASE_URL}/health`, {
      method: 'GET',
      cache: 'no-store',
      signal: controller.signal,
    })
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const tookMs = Date.now() - startedAt;
        setState('ready');
        if (tookMs >= COLD_START_THRESHOLD_MS) {
          queryClient.invalidateQueries();
        }
      })
      .catch((err) => {
        if (controller.signal.aborted && err?.name === 'AbortError') {
          setState('error');
          return;
        }
        setState('error');
      })
      .finally(() => {
        clearTimeout(timeoutId);
        if (slowTimer) clearTimeout(slowTimer);
        if (tickTimer) clearInterval(tickTimer);
      });

    return () => {
      controller.abort();
      clearTimeout(timeoutId);
      if (slowTimer) clearTimeout(slowTimer);
      if (tickTimer) clearInterval(tickTimer);
    };
  }, [attempt, queryClient]);

  if (state === 'checking' || state === 'ready') {
    return null;
  }

  if (state === 'error') {
    return (
      <div
        role="status"
        className="mb-5 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-xs text-amber-200"
      >
        <div className="flex items-center gap-2.5 min-w-0">
          <Server className="size-4 shrink-0 text-amber-400" />
          <p className="leading-relaxed">
            The AI backend did not respond yet. Free-tier HuggingFace Spaces containers can take up
            to a minute to wake from sleep.
          </p>
        </div>
        <Button
          variant="outline"
          size="sm"
          onClick={() => setAttempt((n) => n + 1)}
          className="h-7 shrink-0 border-amber-400/30 bg-amber-500/10 text-amber-100 hover:bg-amber-500/20"
        >
          <RefreshCw className="mr-1.5 size-3" />
          Retry wake-up
        </Button>
      </div>
    );
  }

  return (
    <div
      role="status"
      aria-live="polite"
      className="mb-5 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-blue-500/25 bg-blue-500/10 px-4 py-3 text-xs text-blue-100"
    >
      <div className="flex items-center gap-2.5 min-w-0">
        <Loader2 className="size-4 shrink-0 animate-spin text-blue-400" />
        <p className="leading-relaxed">
          Waking up the AI backend on HuggingFace Spaces (free-tier cold start — usually 20–30s on
          first visit). Your workspace data will appear automatically.
        </p>
      </div>
      <span className="shrink-0 rounded-full border border-blue-400/25 bg-blue-500/15 px-2.5 py-0.5 font-mono text-[11px] tabular-nums text-blue-200">
        {elapsedSec}s elapsed
      </span>
    </div>
  );
}
