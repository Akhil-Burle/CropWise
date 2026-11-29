import { describe, expect, it, vi } from 'vitest';
import { createMockServices } from '@/mock';
import { dayKey } from '@/utils/format';

/** The spray history the decision engine reads: past sprays the farmer adds, and "did it help?". */
describe('spray history', () => {
  it('stores a spray already done, with its product id, and the answer to "did it help?"', async () => {
    const services = createMockServices();
    await services.auth.loginAsDemo('user-ramesh');
    const farm = (await services.farms.list({ pageSize: 5 })).items[0];
    const day = dayKey(new Date(Date.now() - 7 * 86_400_000));
    const tr = await services.treatments.create(
      { farmId: farm.id, type: 'chemical', title: 'Mancozeb 75% WP', product: 'Mancozeb 75% WP', dose: null, scheduledDate: day, doneDate: day, phiDays: 7, reminder: false, analysisId: null, chemicalId: 'mancozeb' },
      'en',
    );
    expect(tr.status).toBe('done');
    expect(tr.chemicalId).toBe('mancozeb');
    expect(tr.outcome).toBeNull();
    const answered = await services.treatments.setOutcome(tr.id, 'worse', 'en');
    expect(answered.outcome).toBe('worse');
    const done = await services.treatments.list({ lang: 'en', farmId: farm.id, status: 'done', pageSize: 50 });
    expect(done.items.find((x) => x.id === tr.id)?.outcome).toBe('worse');
  });
});

describe('HTTP advisory request', () => {
  it('posts the farmer inputs to the decision engine', async () => {
    vi.resetModules();
    const calls = [];
    vi.doMock('@/services/http/client', async (orig) => ({
      ...(await orig()),
      request: async (path, opts) => {
        calls.push({ path, opts });
        throw new Error('stop');
      },
    }));
    const { httpAdvisory } = await import('@/services/http');
    await httpAdvisory
      .getAdvisory({ analysisId: 'an_1', area: 2, areaUnit: 'acre', lang: 'kn', spread: 'some', harvestInDays: 7, tankL: 20, ownProduct: 'mancozeb', sprays: [{ product: 'x', type: 'organic', daysAgo: 3, outcome: 'same' }] })
      .catch(() => undefined);
    expect(calls[0].path).toBe('/analysis/an_1/advisory');
    expect(calls[0].opts.method).toBe('POST');
    expect(calls[0].opts.query).toEqual({ lang: 'kn' });
    expect(calls[0].opts.body).toMatchObject({ area: 2, spread: 'some', harvestInDays: 7, tankL: 20, ownProduct: 'mancozeb', sprays: [{ outcome: 'same' }] });
    vi.doUnmock('@/services/http/client');
  });
});
