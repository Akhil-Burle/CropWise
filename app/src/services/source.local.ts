/**
 * "local" data source: the leaf photo, soil card and the advice really come from the backend on this
 * machine (uploads, analysis jobs and the decision engine in backend/cropwise_api/advisory), while
 * everything the backend does not serve yet (accounts, farms, learning content…) keeps using the mock data.
 * Weather is live (Open-Meteo).
 * Select it with VITE_DATA_SOURCE=local.
 *
 * Delete the mock overrides here as the backend grows; when nothing is left, switch to "http".
 */
import { createMockServices } from '@/mock';
import type { AdvisoryService, Services } from './contracts';
import { httpAdvisory, httpAnalysis, httpListCrops, httpUploads } from './http';
import { createOpenMeteoWeather } from './weather/openMeteo';

const isNotFound = (error: unknown): boolean => (error as { code?: string }).code === 'NOT_FOUND';

export function createServices(): Services {
  const mock = createMockServices();

  // A seeded demo analysis is not in the backend (NOT_FOUND): the mock engine still answers for it.
  // Any other failure is real and must reach the farmer.
  const advisory: AdvisoryService = {
    getAdvisory: (params) => httpAdvisory.getAdvisory(params).catch((e) => (isNotFound(e) ? mock.advisory.getAdvisory(params) : Promise.reject(e))),
    save: (id) => httpAdvisory.save(id).catch((e) => (isNotFound(e) ? mock.advisory.save(id) : Promise.reject(e))),
    getAdvisoryReport: (id, lang) => mock.advisory.getAdvisoryReport(id, lang),
    getShareMessage: (id, lang) =>
      httpAdvisory.getShareMessage(id, lang).catch((e) => (isNotFound(e) ? mock.advisory.getShareMessage(id, lang) : Promise.reject(e))),
    getRisk: (input) => httpAdvisory.getRisk(input),
    issuePassport: (input) => httpAdvisory.issuePassport(input),
    verifyPassport: (text) => httpAdvisory.verifyPassport(text),
    listProducts: () => httpAdvisory.listProducts(),
    identifyProduct: (input) => httpAdvisory.identifyProduct(input),
  };

  // Offer every crop the model can read. The three mock crops keep their Hindi/Kannada names.
  const farms: Services['farms'] = {
    ...mock.farms,
    listCrops: async (lang) => {
      const [real, demo] = await Promise.all([httpListCrops(lang).catch(() => null), mock.farms.listCrops(lang)]);
      if (!real?.length) return demo; // backend down: fall back to the demo crops
      return real.map((c) => demo.find((d) => d.id === c.id) ?? c);
    },
  };

  return {
    ...mock,
    farms,
    uploads: httpUploads,
    analysis: httpAnalysis,
    advisory,
    // Real forecast for the farm's village; the mock's sample weather is for the offline demo only.
    weather: createOpenMeteoWeather((id) => mock.farms.get(id)),
    // Bundled sample images are mock-only (SVGs the model cannot read).
    demo: {
      ...mock.demo,
      listSamples: () => Promise.resolve([]),
      listScenarios: () => Promise.resolve([]),
    },
  };
}
