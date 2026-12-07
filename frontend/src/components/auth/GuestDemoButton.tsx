'use client';

import { useState } from 'react';
import { useRouter } from 'next/navigation';
import { useAuth, useSignIn } from '@clerk/nextjs';
import { Loader2, Sparkles } from 'lucide-react';
import { toast } from 'sonner';
import { cn } from '@/lib/utils';

type GuestDemoVariant = 'hero-primary' | 'nav' | 'mobile' | 'auth';

const VARIANT_CLASSES: Record<GuestDemoVariant, string> = {
  'hero-primary':
    'group inline-flex items-center justify-center gap-2 h-12 px-7 rounded-full bg-white text-[#0A0A0B] text-[15px] font-semibold transition-all duration-300 hover:shadow-[0_0_30px_rgba(255,255,255,0.18)] hover:-translate-y-px disabled:opacity-60 disabled:pointer-events-none cursor-pointer',
  nav:
    'inline-flex items-center justify-center gap-1.5 h-9 px-4 rounded-full border border-[#947AFC]/40 bg-[#947AFC]/12 text-[#d7c8ff] text-[13px] font-medium hover:bg-[#947AFC]/22 hover:border-[#947AFC]/65 hover:text-white transition-all duration-200 disabled:opacity-60 disabled:pointer-events-none cursor-pointer',
  mobile:
    'flex items-center justify-center gap-2 h-11 rounded-xl border border-[#947AFC]/40 bg-[#947AFC]/15 text-[#e5dcff] font-medium text-[14px] hover:bg-[#947AFC]/25 transition-colors disabled:opacity-60 cursor-pointer',
  auth:
    'w-full inline-flex items-center justify-center gap-2 h-11 px-4 rounded-[10px] border border-[#947AFC]/45 bg-[#947AFC]/15 text-white text-[14px] font-semibold hover:bg-[#947AFC]/25 hover:border-[#947AFC]/70 transition-all duration-200 disabled:opacity-60 disabled:pointer-events-none cursor-pointer',
};

interface GuestDemoButtonProps {
  variant?: GuestDemoVariant;
  label?: string;
  className?: string;
  onStarted?: () => void;
}

export function GuestDemoButton({
  variant = 'hero-primary',
  label = 'Try Guest Demo',
  className,
  onStarted,
}: GuestDemoButtonProps) {
  const router = useRouter();
  const { isSignedIn } = useAuth();
  const { isLoaded, signIn, setActive } = useSignIn();
  const [loading, setLoading] = useState(false);

  const handleClick = async () => {
    if (loading) return;

    if (isSignedIn) {
      try {
        sessionStorage.setItem('miningniti_demo_pending', '1');
      } catch {
        // Ignore storage errors in restricted browsing modes.
      }
      onStarted?.();
      router.push('/dashboard?demo=1');
      return;
    }

    if (!isLoaded || !signIn) {
      toast.error('Authentication is still loading. Please try again in a moment.');
      return;
    }

    setLoading(true);
    try {
      const response = await fetch('/api/demo', { method: 'POST' });
      const payload = (await response.json().catch(() => ({}))) as {
        ticket?: string;
        error?: string;
      };

      if (!response.ok || !payload.ticket) {
        throw new Error(payload.error || 'Could not start the guest demo.');
      }

      const attempt = await signIn.create({
        strategy: 'ticket',
        ticket: payload.ticket,
      });

      if (attempt.status !== 'complete' || !attempt.createdSessionId) {
        throw new Error('Demo sign-in did not complete. Please try again.');
      }

      await setActive({ session: attempt.createdSessionId });
      try {
        sessionStorage.setItem('miningniti_demo_pending', '1');
      } catch {
        // Ignore storage errors in restricted browsing modes.
      }
      onStarted?.();
      router.push('/dashboard?demo=1');
    } catch (error) {
      toast.error(
        error instanceof Error ? error.message : 'Unable to start guest demo.',
      );
      setLoading(false);
    }
  };

  return (
    <button
      type="button"
      onClick={handleClick}
      disabled={loading}
      aria-busy={loading}
      className={cn(VARIANT_CLASSES[variant], className)}
    >
      {loading ? (
        <Loader2 className="size-4 animate-spin shrink-0" />
      ) : (
        <Sparkles
          className={cn(
            'size-4 shrink-0',
            variant === 'hero-primary' ? 'text-[#7c5cfc]' : 'text-[#b79dff]',
          )}
        />
      )}
      <span>{loading ? 'Entering Demo…' : label}</span>
    </button>
  );
}
