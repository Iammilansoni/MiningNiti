import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import {
  GUEST_DEMO_EMAIL,
  GUEST_DEMO_EXTERNAL_ID,
  GUEST_DEMO_TICKET_TTL_SECONDS,
  issueGuestDemoTicket,
  resolveGuestDemoUserId,
  type ClerkDemoClient,
} from '../guest-demo.ts';

function makeMockClerkClient(overrides: Partial<ClerkDemoClient> = {}): ClerkDemoClient {
  return {
    users: {
      async getUserList() {
        return { data: [] };
      },
      async createUser() {
        return { id: 'user_created_123' };
      },
      async updateUser() {
        return {};
      },
      ...overrides.users,
    },
    signInTokens: {
      async createSignInToken({ userId }) {
        return { token: `ticket_for_${userId}` };
      },
      ...overrides.signInTokens,
    },
  };
}

describe('guest-demo', () => {
  it('uses configured CLERK_DEMO_USER_ID without creating or querying users', async () => {
    let listCalled = false;
    let createCalled = false;
    const client = makeMockClerkClient({
      users: {
        async getUserList() {
          listCalled = true;
          return { data: [] };
        },
        async createUser() {
          createCalled = true;
          return { id: 'should_not_create' };
        },
        async updateUser() {
          return {};
        },
      },
    });

    const userId = await resolveGuestDemoUserId(client, 'user_pinned_42');
    assert.equal(userId, 'user_pinned_42');
    assert.equal(listCalled, false);
    assert.equal(createCalled, false);
  });

  it('reuses existing guest demo user looked up by externalId', async () => {
    let seenExternalId: string[] | undefined;
    const client = makeMockClerkClient({
      users: {
        async getUserList(params) {
          seenExternalId = params.externalId;
          return { data: params.externalId ? [{ id: 'user_ext_99' }] : [] };
        },
        async createUser() {
          throw new Error('should not create when found');
        },
        async updateUser() {
          return {};
        },
      },
    });

    const ticket = await issueGuestDemoTicket(client);
    assert.deepEqual(seenExternalId, [GUEST_DEMO_EXTERNAL_ID]);
    assert.equal(ticket, 'ticket_for_user_ext_99');
  });

  it('creates guest demo user once when missing and issues short-lived ticket', async () => {
    let createdPayload: unknown = null;
    let updatedDeleteSelf: boolean | undefined;
    let seenTtl = 0;

    const client = makeMockClerkClient({
      users: {
        async getUserList() {
          return { data: [] };
        },
        async createUser(params) {
          createdPayload = params;
          return { id: 'user_new_demo' };
        },
        async updateUser(_id, params) {
          updatedDeleteSelf = params.deleteSelfEnabled;
          return {};
        },
      },
      signInTokens: {
        async createSignInToken(params) {
          seenTtl = params.expiresInSeconds;
          return { token: `tok_${params.userId}` };
        },
      },
    });

    const ticket = await issueGuestDemoTicket(client);
    assert.equal(ticket, 'tok_user_new_demo');
    assert.equal(seenTtl, GUEST_DEMO_TICKET_TTL_SECONDS);
    assert.equal(updatedDeleteSelf, false);
    assert.deepEqual(createdPayload, {
      externalId: GUEST_DEMO_EXTERNAL_ID,
      emailAddress: [GUEST_DEMO_EMAIL],
      firstName: 'Guest',
      lastName: 'Demo',
      skipPasswordRequirement: true,
      skipLegalChecks: true,
    });
  });

  it('handles concurrent createUser races by re-querying email lookup', async () => {
    let calls = 0;
    const client = makeMockClerkClient({
      users: {
        async getUserList(params) {
          calls += 1;
          if (calls >= 3 && params.emailAddress?.[0] === GUEST_DEMO_EMAIL) {
            return { data: [{ id: 'user_raced_win' }] };
          }
          return { data: [] };
        },
        async createUser() {
          throw new Error('422 duplicate');
        },
        async updateUser() {
          return {};
        },
      },
    });

    const userId = await resolveGuestDemoUserId(client);
    assert.equal(userId, 'user_raced_win');
  });

  it('falls back to externalId-only createUser when email validation fails', async () => {
    let calls = 0;
    const client = makeMockClerkClient({
      users: {
        async getUserList() {
          return { data: [] };
        },
        async createUser(params) {
          calls += 1;
          if (params.emailAddress) {
            throw new Error('422 form_param_format_invalid');
          }
          return { id: 'user_external_only' };
        },
        async updateUser() {
          return {};
        },
      },
    });

    const userId = await resolveGuestDemoUserId(client);
    assert.equal(userId, 'user_external_only');
    assert.equal(calls, 2);
  });
});
