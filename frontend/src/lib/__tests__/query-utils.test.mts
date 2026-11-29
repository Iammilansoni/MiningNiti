import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import {
  hasInFlightAudits,
  hasInFlightDocuments,
  invalidateDocumentQueries,
  isAuditInFlight,
  isDocumentInFlight,
} from '../query-utils.ts';

describe('query-utils', () => {
  it('identifies in-flight document statuses case-insensitively', () => {
    assert.equal(isDocumentInFlight('pending'), true);
    assert.equal(isDocumentInFlight('processing'), true);
    assert.equal(isDocumentInFlight('ANALYZING'), true);
    assert.equal(isDocumentInFlight('completed'), false);
    assert.equal(isDocumentInFlight('failed'), false);
    assert.equal(isDocumentInFlight(null), false);
    assert.equal(isDocumentInFlight(undefined), false);
  });

  it('detects whether any document in a list is still processing', () => {
    assert.equal(hasInFlightDocuments([]), false);
    assert.equal(hasInFlightDocuments(undefined), false);
    assert.equal(hasInFlightDocuments([{ status: 'completed' }, { status: 'failed' }]), false);
    assert.equal(hasInFlightDocuments([{ status: 'completed' }, { status: 'processing' }]), true);
  });

  it('identifies in-flight compliance audit statuses', () => {
    assert.equal(isAuditInFlight('pending'), true);
    assert.equal(isAuditInFlight('running'), true);
    assert.equal(isAuditInFlight('completed'), false);
    assert.equal(hasInFlightAudits([{ status: 'completed' }]), false);
    assert.equal(hasInFlightAudits([{ status: 'running' }]), true);
  });

  it('invalidates every document-derived React Query key', () => {
    const invalidated: string[] = [];
    const mockClient = {
      invalidateQueries(filter: { queryKey: string[] }) {
        invalidated.push(filter.queryKey[0]);
      },
    };

    invalidateDocumentQueries(mockClient as never);

    assert.deepEqual(invalidated, [
      'documents',
      'recent-documents',
      'activity-documents',
      'documents-for-audit',
      'dashboard-stats',
      'document-analytics',
      'safety-analytics',
    ]);
  });
});
