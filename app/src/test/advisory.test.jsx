import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import { ServicesProvider } from '@/services';
import { createMockServices } from '@/mock';
import { decode } from '@/services/decode';
import { DualAdvisorySchema } from '@/services/schemas';
import { toAdvisory } from '@/services/mappers';
import FarmerAnswer from '@/farmer/FarmerAnswer';
import { WhyPanel } from '@/components/features/advisory/CostAndWhy';
import fixtures from './fixtures/advisories.json';

/** Advisories written by the decision engine (backend/tests/dump_fixtures.py), decoded like a real response. */
const load = (name) => decode(DualAdvisorySchema, fixtures[name], toAdvisory);

const ANALYSIS = { diagnosis: { isHealthy: false, name: 'x', confidence: 0.9, lowConfidence: false, leafImageUrl: null }, soil: null };

function renderAnswer(advisory, props = {}) {
  return render(
    <ServicesProvider services={createMockServices()}>
      <MemoryRouter>
        <FarmerAnswer
          analysis={ANALYSIS}
          advisory={advisory}
          acknowledged={false}
          onAcknowledge={() => undefined}
          onSchedule={() => undefined}
          onShare={() => undefined}
          retake={() => undefined}
          details={null}
          {...props}
        />
      </MemoryRouter>
    </ServicesProvider>,
  );
}

describe('decision-engine advisory on the farmer answer screen', () => {
  it('decodes every new field', () => {
    const a = load('late_blight');
    expect(a.recommendation).toBe('combined');
    expect(a.urgency).toBe('high');
    expect(a.steps.length).toBeGreaterThan(3);
    expect(a.steps[0].dayOffset).toBe(0);
    expect(a.knowledge.status).toBe('draft');
    expect(a.chemical.safeHarvestDate).toMatch(/^\d{4}-\d{2}-\d{2}$/);
    expect(a.chemical.toxicity.class).toBe('blue');
  });

  it('shows the headline, summary, urgency, steps and the draft warning', () => {
    const a = load('late_blight');
    renderAnswer(a, { spread: null, onSpread: () => undefined });
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Your potato has late blight');
    expect(screen.getAllByText(/fast-moving blight disease/).length).toBeGreaterThan(0);
    expect(screen.getByText('Act today')).toBeInTheDocument();
    expect(screen.getByText('Next steps')).toBeInTheDocument();
    expect(screen.getByText('Clean up and spray today')).toBeInTheDocument();
    expect(screen.getByText('Call an expert if')).toBeInTheDocument();
    expect(screen.getByText(/Draft advice\. An agronomist has not checked it yet/)).toBeInTheDocument();
  });

  it('keeps the dose behind the safety promise, then shows the engine numbers and the safe date', () => {
    const a = load('late_blight');
    const first = renderAnswer(a);
    expect(screen.queryByText(/Mix .* of Metalaxyl/)).not.toBeInTheDocument();
    expect(screen.getAllByText(/safe to harvest from/).length).toBeGreaterThan(0);
    first.unmount();
    renderAnswer(a, { acknowledged: true });
    expect(screen.getByText(/Mix .*Metalaxyl 8% \+ Mancozeb 64% WP/)).toBeInTheDocument();
  });

  it('asks how much of the field is affected and reports the answer', () => {
    const onSpread = vi.fn();
    renderAnswer(load('late_blight'), { spread: null, onSpread });
    fireEvent.click(screen.getByRole('radio', { name: 'Most of the field' }));
    expect(onSpread).toHaveBeenCalledWith('most');
  });

  it('does not ask for the spread, or show a chemical, when the plant is healthy', () => {
    renderAnswer(load('healthy'), { spread: null, onSpread: () => undefined, analysis: { diagnosis: { isHealthy: true, name: 'Healthy', confidence: 0.99 }, soil: null } });
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Your tomato looks healthy');
    expect(screen.queryByText('How much of your field has this?')).not.toBeInTheDocument();
    expect(screen.queryByText('Chemical way')).not.toBeInTheDocument();
    expect(screen.getByText(/no spray is needed/)).toBeInTheDocument();
  });

  it('withholds the chemical option and points to an expert when the diagnosis is unsure', () => {
    renderAnswer(load('unsure'), { analysis: { diagnosis: { isHealthy: false, name: 'x', confidence: 0.5, lowConfidence: true }, soil: null } });
    expect(screen.getByText('Not sure – get it checked')).toBeInTheDocument();
    expect(screen.queryByText('Chemical way')).not.toBeInTheDocument();
    expect(screen.getByRole('alert')).toHaveTextContent(/Do not spray yet/);
    expect(screen.getByText(/not sure enough about the problem to suggest a pesticide/)).toBeInTheDocument();
  });

  it('shows how the spray history, the picking date and a product at home changed the advice', () => {
    const a = load('with_history');
    expect(a.ownProduct?.status).toBe('use_it');
    expect(a.chemical?.waitUntil).toBe('2026-06-07');
    const services = createMockServices();
    services.advisory.listProducts = async () => [{ id: 'chlorothalonil', name: 'Chlorothalonil 75% WP (wettable powder)', active: 'Chlorothalonil 75% WP', family: 'x', resistanceCode: 'FRAC M05', phiDays: 7, toxicity: 'green' }];
    render(
      <ServicesProvider services={services}>
        <MemoryRouter>
          <FarmerAnswer
            analysis={{ ...ANALYSIS, growthStage: 'fruiting', cropId: 'tomato' }}
            advisory={a}
            acknowledged={false}
            onAcknowledge={() => undefined}
            onSchedule={() => undefined}
            onShare={() => undefined}
            retake={() => undefined}
            details={null}
            inputs={{ harvest: '14', onHarvest: () => undefined, onOwnProduct: () => undefined, organicOnly: false, onOrganicOnly: () => undefined, nearby: [], onNearby: () => undefined }}
          />
        </MemoryRouter>
      </ServicesProvider>,
    );
    expect(screen.getByText('We used what you told us')).toBeInTheDocument();
    expect(screen.getAllByText('1 earlier spray counted').length).toBeGreaterThan(0);
    expect(screen.getByText(/Do not spray a chemical again before 7 June 2026/)).toBeInTheDocument();
    expect(screen.getByRole('radio', { name: 'In 2 weeks' })).toHaveAttribute('aria-checked', 'true');
    expect(screen.getByText(/Not before 7 June 2026: your last chemical spray was recent/)).toBeInTheDocument();
    expect(screen.getByText(/If you spray on 7 June 2026, safe to harvest from/)).toBeInTheDocument();
  });

  it('shows organic-only, what is near the field and what the advice is based on', () => {
    const onOrganicOnly = vi.fn();
    const onNearby = vi.fn();
    const a = load('near_bees');
    expect(a.chemical.nearbyWarnings.length).toBe(2);
    const first = renderAnswer(a, { analysis: { ...ANALYSIS, growthStage: 'fruiting', cropId: 'tomato' }, inputs: { harvest: null, onHarvest: () => undefined, onOwnProduct: () => undefined, organicOnly: false, onOrganicOnly, nearby: ['bees', 'livestock'], onNearby } });
    expect(screen.getByText(/very toxic to bees/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('switch', { name: /I farm organically/ }));
    expect(onOrganicOnly).toHaveBeenCalledWith(true);
    fireEvent.click(screen.getByRole('checkbox', { name: /Pond, canal, well or stream/ }));
    expect(onNearby).toHaveBeenCalledWith(['bees', 'livestock', 'water']);
    fireEvent.click(screen.getByText('What this advice is based on'));
    expect(screen.getByText(/of 12 possible inputs went into this advice/)).toBeInTheDocument();
    expect(screen.getByText(/Not used for this advice: your village and district/)).toBeInTheDocument();
    first.unmount();
    renderAnswer(load('organic_only'), { analysis: { ...ANALYSIS, growthStage: 'fruiting', cropId: 'potato' }, inputs: { harvest: null, onHarvest: () => undefined, onOwnProduct: () => undefined, organicOnly: true, onOrganicOnly, nearby: [], onNearby } });
    expect(screen.queryByText('Chemical way')).not.toBeInTheDocument();
    expect(screen.getByText('You farm organically, so only organic options are shown.')).toBeInTheDocument();
    expect(screen.queryByText('Have a pesticide at home?')).not.toBeInTheDocument();
  });

  it('lists the reasons from the spray history in "why this advice"', () => {
    render(<WhyPanel rationale={load('with_history').rationale} />);
    expect(screen.getAllByText('From what you told us').length).toBeGreaterThan(0);
  });

  it('withholds the chemical when every option needs a longer wait than the next picking', () => {
    const onHarvest = vi.fn();
    renderAnswer(load('harvest_soon'), { analysis: { ...ANALYSIS, growthStage: 'fruiting', cropId: 'tomato' }, inputs: { harvest: '3', onHarvest, onOwnProduct: () => undefined, organicOnly: false, onOrganicOnly: () => undefined, nearby: [], onNearby: () => undefined } });
    expect(screen.queryByText('Chemical way')).not.toBeInTheDocument();
    expect(screen.getAllByText(/Pick first/).length).toBeGreaterThan(0);
    fireEvent.click(screen.getByRole('radio', { name: 'Not for a while' }));
    expect(onHarvest).toHaveBeenCalledWith('later');
  });

  it('still renders advice from the demo engine, which has none of the new fields', async () => {
    const services = createMockServices();
    await services.auth.loginAsDemo('user-ramesh');
    const list = await services.analysis.list({ page: 1, pageSize: 5, lang: 'en' });
    const full = await services.analysis.get(list.items[0].id, 'en');
    const adv = await services.advisory.getAdvisory({ analysisId: full.id, area: 2, areaUnit: 'acre', lang: 'en' });
    expect(adv.headline).toBeNull();
    renderAnswer(adv, { analysis: full });
    expect(screen.getByRole('heading', { level: 1 })).toBeInTheDocument();
    expect(screen.queryByText('Next steps')).not.toBeInTheDocument();
  });
});
