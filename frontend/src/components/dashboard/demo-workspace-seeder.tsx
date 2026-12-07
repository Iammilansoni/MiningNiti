'use client';

import { useEffect, useRef } from 'react';
import { useAuth } from '@clerk/nextjs';
import { useQueryClient } from '@tanstack/react-query';
import { seedDemoWorkspace } from '@/lib/api';
import { invalidateDocumentQueries } from '@/lib/query-utils';

const DEMO_PENDING_KEY = 'miningniti_demo_pending';
const MAX_ATTEMPTS = 6;
const RETRY_DELAY_MS = 5000;

export function DemoWorkspaceSeeder() {
  const { isLoaded, isSignedIn, getToken } = useAuth();
  const queryClient = useQueryClient();
  const startedRef = useRef(false);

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

    let cancelled = false;

    const trySeed = async (attempt: number) => {
      if (cancelled) return;
      try {
        const res = await seedDemoWorkspace(getToken);
        try {
          sessionStorage.removeItem(DEMO_PENDING_KEY);
        } catch {
          // Ignore storage cleanup errors.
        }
        if (res.seeded) {
          invalidateDocumentQueries(queryClient);
          queryClient.invalidateQueries({ queryKey: ['compliance-audits'] });
          queryClient.invalidateQueries({ queryKey: ['chat-sessions'] });
        }
      } catch {
        // HuggingFace Space may still be cold-starting; retry while BackendWakeBanner wakes it.
        if (!cancelled && attempt + 1 < MAX_ATTEMPTS) {
          setTimeout(() => void trySeed(attempt + 1), RETRY_DELAY_MS);
        }
      }
    };

    void trySeed(0);

    return () => {
      cancelled = true;
    };
  }, [isLoaded, isSignedIn, getToken, queryClient]);

  return null;
}
