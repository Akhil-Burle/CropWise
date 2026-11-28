/**
 * "device" data source, the production build (VITE_DATA_SOURCE=device):
 *   - leaf photo, soil card, diagnosis and advice: the CropWise backend (VITE_API_BASE_URL),
 *   - weather and spray timing: Open-Meteo, live,
 *   - the farmer's profile, farms, sprays, PHI countdowns and soil history: kept on the phone,
 *     starting empty. No demo farmers, no demo accounts, no OTP, no simulated delays.
 *
 * The backend has no user accounts yet, so it lists every analysis it holds. Lists here are
 * narrowed to this phone's own farms. That keeps the farmer's history tidy; it is not access
 * control, which needs accounts on the backend (see app/README.md, "Production").
 */
import { deviceAuth } from '@/mock/adapters/account';
import { db } from '@/mock/db';
import { platform } from '@/platform';
import type { AnalysisSummary, Paginated } from '@/types';
import type { AnalysisService, Services } from './contracts';
import { createServices as createLocalServices } from './source.local';
import { createOpenMeteoWeather } from './weather/openMeteo';

/** Backend page-size limit; one farmer's history per farm stays well inside it. */
const PER_FARM = 100;

function ownFarmIds(): string[] {
  const me = db.sessionUserId;
  return db.farms.filter((f) => f.ownerId === me).map((f) => f.id);
}

export function scopeAnalysisList(analysis: AnalysisService, farmIds: () => string[]): AnalysisService['list'] {
  return async (params) => {
    const mine = farmIds();
    const wanted = params.farmId ? mine.filter((id) => id === params.farmId) : mine;
    const page = params.page ?? 1;
    const pageSize = params.pageSize ?? 20;
    if (!wanted.length) return { items: [], page, pageSize, total: 0, hasMore: false };
    const pages = await Promise.all(wanted.map((farmId) => analysis.list({ ...params, farmId, page: 1, pageSize: PER_FARM })));
    const names = new Map(db.farms.map((f) => [f.id, f.name]));
    const all: AnalysisSummary[] = pages
      .flatMap((p: Paginated<AnalysisSummary>) => p.items)
      .map((a) => ({ ...a, farmName: a.farmName ?? names.get(a.farmId) ?? null }))
      .sort((a, b) => (params.sort === 'oldest' ? a.createdAt.localeCompare(b.createdAt) : b.createdAt.localeCompare(a.createdAt)));
    const start = (page - 1) * pageSize;
    return { items: all.slice(start, start + pageSize), page, pageSize, total: all.length, hasMore: start + pageSize < all.length };
  };
}

export function createServices(): Services {
  const base = createLocalServices();
  return {
    ...base,
    auth: {
      ...deviceAuth,
      async deleteLocalData() {
        await deviceAuth.deleteLocalData?.();
        await platform.storage.remove('cw-outbox').catch(() => undefined);
      },
    },
    analysis: { ...base.analysis, list: scopeAnalysisList(base.analysis, ownFarmIds) },
    weather: createOpenMeteoWeather((id) => base.farms.get(id)),
  };
}
