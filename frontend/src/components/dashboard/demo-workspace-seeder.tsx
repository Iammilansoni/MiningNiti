'use client';

import { useEffect, useRef, useState } from 'react';
import { useAuth } from '@clerk/nextjs';
import { useQueryClient } from '@tanstack/react-query';
import { Loader2 } from 'lucide-react';
import { seedDemoWorkspace } from '@/lib/api';
import { invalidateDocumentQueries } from '@/lib/query-utils';

const DEMO_PENDING_KEY = 'miningniti_demo_pending';
const MAX_ATTEMPTS = 6;
const RETRY_DELAY_MS = 5000;

export function DemoWorkspaceSeeder() {
  const { isLoaded, isSignedIn, getToken } = useAuth();
  const queryClient = useQueryClient();
  const getTokenRef = useRef(getToken);
  getTokenRef.current = getToken;
  const queryClientRef = useRef(queryClient);
  queryClientRef.current = queryClient;

  const startedRef = useRef(false);
  const [seeding, setSeeding] = useState(false);

  useEffect(() => {
    if (!isLoaded || !isSignedIn || startedRef.current) return;

    const params = new URLSearchParams(window.location.search);
    const hasQueryFlag = params.get('demo') === '1';
    let hasSessionFlag = false;
    try {
      hasSessionFlag = sessionStorage.getItem(DEMO_PENDING_KEY) === '1';
    } catch {
      hasSessionFlag = false;
    }

    if (!hasQueryFlag && !hasSessionFlag) return;

    startedRef.current = true;
    if (hasQueryFlag) {
      window.history.replaceState(null, '', '/dashboard');
    }

    let unmounted = false;
    let retryTimer: ReturnType<typeof setTimeout> | null = null;
    setSeeding(true);

    const trySeed = async (attempt: number) => {
      if (unmounted) return;
      try {
        const res = await seedDemoWorkspace(() => getTokenRef.current());
        try {
          sessionStorage.removeItem(DEMO_PENDING_KEY);
        } catch {
          // Ignore storage cleanup errors.
        }
        if (!unmounted && res.seeded) {
          const qc = queryClientRef.current;
          invalidateDocumentQueries(qc);
          qc.invalidateQueries({ queryKey: ['compliance-audits'] });
          qc.invalidateQueries({ queryKey: ['chat-sessions'] });
        }
        if (!unmounted) {
          setSeeding(false);
        }
      } catch {
        // HuggingFace Space may still be cold-starting; retry while BackendWakeBanner wakes it.
        if (!unmounted && attempt + 1 < MAX_ATTEMPTS) {
          retryTimer = setTimeout(() => void trySeed(attempt + 1), RETRY_DELAY_MS);
        } else if (!unmounted) {
          setSeeding(false);
        }
      }
    };

    void trySeed(0);

    return () => {
      unmounted = true;
      startedRef.current = false;
      if (retryTimer) clearTimeout(retryTimer);
    };
  }, [isLoaded, isSignedIn]);

  if (!seeding) return null;

  return (
    <div
      role="status"
      className="mb-4 flex items-center gap-2 rounded-xl border border-primary/25 bg-primary/10 px-4 py-2.5 text-xs text-foreground"
    >
      <Loader2 className="size-3.5 animate-spin text-primary shrink-0" />
      <span>Preparing starter mining safety documents and compliance audit…</span>
    </div>
  );
}
