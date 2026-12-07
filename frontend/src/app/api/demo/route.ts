import { NextResponse } from 'next/server';
import { clerkClient } from '@clerk/nextjs/server';
import { issueGuestDemoTicket, type ClerkDemoClient } from '@/lib/guest-demo';

export const dynamic = 'force-dynamic';

export async function POST() {
  if (!process.env.CLERK_SECRET_KEY) {
    return NextResponse.json(
      { error: 'Guest demo authentication is not configured.' },
      { status: 503, headers: { 'Cache-Control': 'no-store' } },
    );
  }

  try {
    const client = await clerkClient();
    const ticket = await issueGuestDemoTicket(
      client as unknown as ClerkDemoClient,
      process.env.CLERK_DEMO_USER_ID,
    );

    return NextResponse.json(
      { ticket },
      { headers: { 'Cache-Control': 'no-store' } },
    );
  } catch (error) {
    console.error('Guest demo sign-in ticket creation failed:', error);
    return NextResponse.json(
      { error: 'Unable to start guest demo right now. Please try again.' },
      { status: 500, headers: { 'Cache-Control': 'no-store' } },
    );
  }
}
