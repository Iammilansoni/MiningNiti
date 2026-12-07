export const GUEST_DEMO_EXTERNAL_ID = 'miningniti-guest-demo';
export const GUEST_DEMO_EMAIL = 'guest-demo@miningniti.demo';
export const GUEST_DEMO_TICKET_TTL_SECONDS = 120;

export interface ClerkDemoClient {
  users: {
    getUserList(params: {
      externalId?: string[];
      emailAddress?: string[];
      limit?: number;
    }): Promise<{ data: Array<{ id: string }> }>;
    createUser(params: {
      externalId: string;
      emailAddress: string[];
      firstName: string;
      lastName: string;
      skipPasswordRequirement: boolean;
      skipLegalChecks: boolean;
    }): Promise<{ id: string }>;
    updateUser(
      userId: string,
      params: { deleteSelfEnabled?: boolean },
    ): Promise<unknown>;
  };
  signInTokens: {
    createSignInToken(params: {
      userId: string;
      expiresInSeconds: number;
    }): Promise<{ token: string }>;
  };
}

async function findExistingGuestUserId(client: ClerkDemoClient): Promise<string | null> {
  const byExternal = await client.users.getUserList({
    externalId: [GUEST_DEMO_EXTERNAL_ID],
    limit: 1,
  });
  if (byExternal.data[0]?.id) {
    return byExternal.data[0].id;
  }

  const byEmail = await client.users.getUserList({
    emailAddress: [GUEST_DEMO_EMAIL],
    limit: 1,
  });
  return byEmail.data[0]?.id ?? null;
}

export async function resolveGuestDemoUserId(
  client: ClerkDemoClient,
  configuredUserId?: string,
): Promise<string> {
  const pinned = configuredUserId?.trim();
  if (pinned) {
    return pinned;
  }

  const existingId = await findExistingGuestUserId(client);
  if (existingId) {
    return existingId;
  }

  try {
    const created = await client.users.createUser({
      externalId: GUEST_DEMO_EXTERNAL_ID,
      emailAddress: [GUEST_DEMO_EMAIL],
      firstName: 'Guest',
      lastName: 'Demo',
      skipPasswordRequirement: true,
      skipLegalChecks: true,
    });
    // Prevent shared visitors from deleting the demo account in Clerk's profile modal.
    await client.users
      .updateUser(created.id, { deleteSelfEnabled: false })
      .catch(() => undefined);
    return created.id;
  } catch (err) {
    // Concurrent first-time visitors can race to create the single shared guest user.
    const racedId = await findExistingGuestUserId(client);
    if (racedId) {
      return racedId;
    }
    throw err;
  }
}

export async function issueGuestDemoTicket(
  client: ClerkDemoClient,
  configuredUserId?: string,
): Promise<string> {
  const userId = await resolveGuestDemoUserId(client, configuredUserId);
  const signInToken = await client.signInTokens.createSignInToken({
    userId,
    expiresInSeconds: GUEST_DEMO_TICKET_TTL_SECONDS,
  });
  return signInToken.token;
}
