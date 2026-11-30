import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ServicesProvider } from '@/services';
import { createMockServices } from '@/mock';
import { decode } from '@/services/decode';
import { DualAdvisorySchema, PassportSchema, PassportVerifySchema, RiskSchema } from '@/services/schemas';
import { toAdvisory, toPassport, toPassportVerification, toRisk } from '@/services/mappers';
import { useAuthStore } from '@/store/authStore';
import FarmerAnswer from '@/farmer/FarmerAnswer';
import FarmerPassport from '@/farmer/FarmerPassport';
import RiskCard, { riskFacts } from '@/farmer/RiskCard';
import { harvestDays } from '@/farmer/FarmerInputs';
import CheckRecord from '@/pages/CheckRecord';
import fixtures from './fixtures/advisories.json';

const FARM = { id: 'f1', name: 'Hosahalli field', village: 'Hosahalli', district: 'Kolar', state: 'Karnataka', area: 2, areaUnit: 'acre', cropIds: ['potato'], soilType: null, location: null, lastSoilTestDate: null };
const WEATHER = { farmId: 'f1', now: '2026-12-01T09:00', hours: Array.from({ length: 48 }, (_, i) => ({ time: `2026-12-0${1 + Math.floor(i / 24)}T${String(i % 24).padStart(2, '0')}:00`, tempC: 15, rhPct: 95, rainMm: 0 })) };
const risk = (over = {}) => decode(RiskSchema, { cropId: 'potato', ruleId: 'late_blight', basis: 'published', canDiagnose: true, level: 'high', phase: 'now', fromDate: '2026-12-01', toDate: '2026-12-03', facts: { days: 3, wetHours: [12, 12, 12], minTempC: 14, neededHours: 11 }, daysChecked: 6, citation: 'Smith period', ...over }, toRisk);

function withServices(over, ui) {
  const services = { ...createMockServices(), ...over };
  return render(<ServicesProvider services={services}><MemoryRouter>{ui}</MemoryRouter></ServicesProvider>);
}

describe('disease risk card', () => {
  it('warns when the weather is right for the disease, with the numbers and what to do', async () => {
    const getRisk = vi.fn().mockResolvedValue(risk());
    withServices({ weather: { ...createMockServices().weather, getHourly: async () => WEATHER }, advisory: { ...createMockServices().advisory, getRisk } }, <RiskCard farm={FARM} cropName="Potato" />);
    expect(await screen.findByText('High risk of late blight on your potato')).toBeInTheDocument();
    expect(screen.getByText(/The weather is right for it now, until/)).toBeInTheDocument();
    expect(screen.getByText(/3 days in a row with many humid hours \(humidity 90% or more\): 12, 12, 12/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Check my crop' })).toBeInTheDocument();
    expect(getRisk).toHaveBeenCalledWith({ cropId: 'potato', weather: WEATHER });
  });

  it('says calmly when there is no risk, and offers an expert when the disease cannot be checked from a photo', async () => {
    const adv = (r) => ({ ...createMockServices().advisory, getRisk: async () => r });
    const w = { ...createMockServices().weather, getHourly: async () => WEATHER };
    const first = withServices({ weather: w, advisory: adv(risk({ level: 'none', phase: null, facts: {} })) }, <RiskCard farm={FARM} cropName="Potato" />);
    expect(await screen.findByText(/The weather is not right for late blight on your potato in the next 3 days/)).toBeInTheDocument();
    first.unmount();
    withServices({ weather: w, advisory: adv(risk({ ruleId: 'grape_downy_mildew', cropId: 'grape', canDiagnose: false, level: 'moderate', facts: { days: 1, rainMm: [14], meanTempC: 22 } })) }, <RiskCard farm={{ ...FARM, cropIds: ['grape'] }} cropName="Grape" />);
    expect(await screen.findByText('Some risk of grape downy mildew on your grape')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Ask an expert' })).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Check my crop' })).not.toBeInTheDocument();
  });

  it('shows nothing when there is no live weather or no server', async () => {
    const { container } = withServices({ weather: { ...createMockServices().weather, getHourly: async () => Promise.reject(new Error('no network')) } }, <RiskCard farm={FARM} cropName="Potato" />);
    await new Promise((r) => setTimeout(r, 100));
    expect(container).toBeEmptyDOMElement();
  });

  it('writes out the numbers of every rule', () => {
    const t = (k, o) => `${k} ${JSON.stringify(o)}`;
    expect(riskFacts(t, 'en', risk())).toContain('farmer.risk.facts.wetDays');
    expect(riskFacts(t, 'en', risk({ ruleId: 'apple_scab', facts: { spellHours: 10, meanTempC: 12, neededHours: 9 } }))).toContain('wetSpell');
    expect(riskFacts(t, 'en', risk({ ruleId: 'grape_downy_mildew', facts: { days: 2, rainMm: [12, 11], meanTempC: 21 } }))).toContain('rain');
    expect(riskFacts(t, 'en', risk({ ruleId: 'wet_weather', facts: { days: 3, neededHours: 10 } }))).toContain('humid');
  });
});

describe('spray passport', () => {
  const issued = decode(PassportSchema, {
    issuedOn: '2026-12-01', cropName: 'Potato', status: 'wait', safeFrom: '2026-12-08', daysToSafe: 7, lastChemicalDaysAgo: 0, chemicalCount: 1, organicCount: 1,
    sprays: [{ date: '2026-12-01', product: 'Mancozeb 75% WP', type: 'chemical', phiDays: 7, safeFrom: '2026-12-08' }, { date: '2026-11-28', product: 'Neem oil', type: 'organic', phiDays: 0, safeFrom: null }],
    text: 'CROPWISE SPRAY RECORD\nCheck: ABCD-EFGH-JKLM', code: 'ABCD-EFGH-JKLM', qr: 'data:image/svg+xml;utf8,<svg xmlns="http://www.w3.org/2000/svg"/>',
  }, toPassport);
  const treatment = (over) => ({ id: 't1', farmId: 'f1', farmName: null, cropName: 'Potato', type: 'chemical', title: 'Mancozeb', product: 'Mancozeb 75% WP', dose: null, scheduledDate: '2026-12-01', doneDate: '2026-12-01', phiDays: 7, harvestSafeDate: null, daysToSafe: null, status: 'done', reminder: false, analysisId: null, notes: null, chemicalId: 'mancozeb', outcome: null, ...over });

  beforeEach(() => useAuthStore.setState({ user: { id: 'u', name: 'Ramesh Gowda', roles: ['farmer'], phone: '', language: 'en' } }));

  it('shows when the crop is safe, the sprays, the QR code and the check code, and asks the server with the sprays marked done', async () => {
    const issuePassport = vi.fn().mockResolvedValue(issued);
    const base = createMockServices();
    withServices(
      {
        farms: { ...base.farms, list: async () => ({ items: [FARM], page: 1, pageSize: 50, total: 1, hasMore: false }) },
        treatments: { ...base.treatments, list: async () => ({ items: [treatment()], page: 1, pageSize: 50, total: 1, hasMore: false }) },
        advisory: { ...base.advisory, issuePassport },
      },
      <FarmerPassport />,
    );
    expect(await screen.findByText('Not safe to harvest yet')).toBeInTheDocument();
    expect(screen.getByText(/Safe from 8 Dec 2026 · 7 days to go/)).toBeInTheDocument();
    expect(screen.getByText('Mancozeb 75% WP')).toBeInTheDocument();
    expect(screen.getByText('Neem oil')).toBeInTheDocument();
    expect(screen.getByText('ABCD-EFGH-JKLM')).toBeInTheDocument();
    expect(screen.getByAltText('QR code with your spray record')).toBeInTheDocument();
    expect(screen.getByText(/does not prove what was sprayed/)).toBeInTheDocument();
    expect(issuePassport).toHaveBeenCalledWith(expect.objectContaining({ farmerName: 'Ramesh Gowda', place: 'Hosahalli, Kolar, Karnataka', cropId: 'potato', area: 2, sprays: [{ product: 'Mancozeb 75% WP', chemicalId: 'mancozeb', type: 'chemical', doneOn: '2026-12-01', phiDays: 7 }] }));
  });

  it('is honest when the server is not there', async () => {
    const base = createMockServices();
    withServices(
      { farms: { ...base.farms, list: async () => ({ items: [FARM], page: 1, pageSize: 50, total: 1, hasMore: false }) }, treatments: { ...base.treatments, list: async () => ({ items: [], page: 1, pageSize: 50, total: 0, hasMore: false }) } },
      <FarmerPassport />,
    );
    await waitFor(() => expect(screen.queryByText('Not safe to harvest yet')).not.toBeInTheDocument());
    expect(await screen.findByText('Not connected yet')).toBeInTheDocument();
  });
});

describe('check a record', () => {
  const ok = decode(PassportVerifySchema, { valid: true, lines: ['CROPWISE SPRAY RECORD', 'Farmer: Ramesh'] }, toPassportVerification);
  const bad = decode(PassportVerifySchema, { valid: false, reason: 'changed', lines: [] }, toPassportVerification);

  it('accepts a record as issued and shows it', async () => {
    withServices({ advisory: { ...createMockServices().advisory, verifyPassport: async () => ok } }, <CheckRecord />);
    const button = screen.getByRole('button', { name: 'Check this record' });
    expect(button).toBeDisabled();
    fireEvent.change(screen.getByRole('textbox'), { target: { value: 'CROPWISE SPRAY RECORD\nFarmer: Ramesh\nCheck: ABCD' } });
    fireEvent.click(button);
    expect(await screen.findByText(/This record is exactly as it was issued/)).toBeInTheDocument();
    expect(screen.getAllByText(/Farmer: Ramesh/).length).toBe(2); // the pasted text and the record as issued
    expect(screen.getByText(/not that the sprays happened as written/)).toBeInTheDocument();
  });

  it('rejects a changed record', async () => {
    withServices({ advisory: { ...createMockServices().advisory, verifyPassport: async () => bad } }, <CheckRecord />);
    fireEvent.change(screen.getByRole('textbox'), { target: { value: 'CROPWISE SPRAY RECORD\nFarmer: Mahesh\nCheck: ABCD' } });
    fireEvent.click(screen.getByRole('button', { name: 'Check this record' }));
    expect(await screen.findByText(/Do not trust this record/)).toBeInTheDocument();
  });
});

describe('answer screen', () => {
  const adv = decode(DualAdvisorySchema, fixtures.late_blight, toAdvisory);
  const analysis = { growthStage: 'fruiting', cropId: 'potato', soil: null, diagnosis: { isHealthy: false, name: 'Late blight', confidence: 0.95, lowConfidence: false, leafImageUrl: '/leaf.jpg', attentionUrl: '/attention.jpg', photoCount: 1 } };
  const renderAnswer = (extra = {}) =>
    withServices({}, <FarmerAnswer analysis={analysis} advisory={adv} acknowledged={false} onAcknowledge={() => undefined} onSchedule={() => undefined} onShare={() => undefined} retake={() => undefined} details={null} {...extra} />);

  it('switches the photo to "where we looked" and back, and says it does not change the answer', () => {
    renderAnswer();
    expect(screen.queryByAltText(/red and yellow/)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Where we looked' }));
    expect(screen.getByAltText(/with red and yellow marking/)).toHaveAttribute('src', '/attention.jpg');
    expect(screen.getByText(/does not change it/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Show my photo' }));
    expect(screen.queryByAltText(/with red and yellow marking/)).not.toBeInTheDocument();
  });

  it('shows one way at a time: organic or chemical, never both', () => {
    renderAnswer();
    const organic = screen.getByRole('tab', { name: /Organic way/ });
    const chemical = screen.getByRole('tab', { name: /Chemical way/ });
    expect(organic).toHaveAttribute('aria-selected', 'true');
    expect(document.getElementById('panel-chemical')).toHaveClass('hidden');
    fireEvent.click(chemical);
    expect(chemical).toHaveAttribute('aria-selected', 'true');
    expect(document.getElementById('panel-organic')).toHaveClass('hidden');
    expect(document.getElementById('panel-chemical')).not.toHaveClass('hidden');
  });

  it('keeps the first screen to a verdict: the details are in closed sections', () => {
    renderAnswer({ inputs: { harvest: null, onHarvest: () => undefined, onOwnProduct: () => undefined, organicOnly: false, onOrganicOnly: () => undefined, nearby: [], onNearby: () => undefined } });
    const folds = [...document.querySelectorAll('details')];
    expect(folds.length).toBeGreaterThanOrEqual(5);
    expect(folds.every((d) => !d.open)).toBe(true);
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Your potato has late blight');
  });
});

describe('next picking date', () => {
  it('turns a chosen date or choice into days', () => {
    expect(harvestDays('7')).toBe(7);
    expect(harvestDays('later')).toBeNull();
    expect(harvestDays(null)).toBeNull();
    expect(harvestDays('date:2026-12-11', '2026-12-01')).toBe(10);
    expect(harvestDays('date:2026-11-20', '2026-12-01')).toBe(0);
  });
});
