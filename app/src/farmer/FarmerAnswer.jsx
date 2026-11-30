import { useState } from 'react';
import { AlertTriangle, ArrowRightCircle, CalendarClock, Camera, CalendarPlus, Images, CheckCircle2, Clock, FlaskConical, Info, Leaf, Phone, Repeat, Share2, ShieldCheck } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button, Checkbox, ContentLangNotice, Disclosure } from '@/components/ui';
import { PPE_ICONS, ToxicityBand } from '@/components/features/advisory/Safety';
import RecipeViewer from '@/components/features/advisory/RecipeViewer';
import ReadAloudButton from '@/components/features/common/ReadAloudButton';
import { useLang } from '@/hooks/useLang';
import { formatCurrency, formatDate, formatNumber, formatQuantity } from '@/utils/format';
import { cx } from '@/utils/browser';
import { KnowledgeBanner, KnowledgeSources, NextSteps, ReportTranslation, SimpleSoil, SpreadChooser, UrgencyChip, WatchAndCall } from './FarmerBits';
import { BasedOn, FieldContext, HarvestChooser, OwnProductCheck, PlanNotes } from './FarmerInputs';

/** Used only for advice that the demo engine produced (it has no confidenceTier). */
function sureness(d) {
  if (!d) return null;
  if (d.lowConfidence) return 'unsure';
  return d.confidence >= 0.85 ? 'sure' : 'likely';
}

/** Treatable problems are the only ones where "how much of the field" changes the advice. */
const ASKS_SPREAD = new Set(['organic_first', 'combined', 'chemical_advised', 'remove_and_protect']);

const CARD = 'overflow-hidden rounded-xl border border-line bg-surface shadow-card dark:shadow-none';

/** Coloured header strip shared by the organic and chemical cards. */
function WayHeader({ id, icon: Icon, title, cost, tone }) {
  return (
    <div className={cx('flex items-center gap-3 px-4 py-3', tone === 'chem' ? 'bg-chem-soft' : 'bg-organic-soft')}>
      <Icon className={cx('h-6 w-6 shrink-0', tone === 'chem' ? 'text-chem' : 'text-organic')} aria-hidden="true" />
      <h3 id={id} className="flex-1 font-sans text-lg font-bold">{title}</h3>
      {cost ? <span className="rounded-full bg-surface px-2.5 py-0.5 text-sm font-bold tabular">{cost}</span> : null}
    </div>
  );
}

/**
 * Farmer answer screen, built for a small phone. Order: what's wrong → the one thing to do →
 * organic and chemical as two equal choices → safety → day-by-day steps → soil → actions.
 * Long explanations stay in "See all details".
 *
 * The words, doses and dates come from the decision engine (backend/cropwise_api/advisory). The
 * mock engine fills only the older fields, so every new field falls back to the older wording.
 */
export default function FarmerAnswer({ analysis, advisory: adv, acknowledged, onAcknowledge, onSchedule, onShare, scheduling, retake, details, spread, onSpread, spreadBusy, areaControl, inputs }) {
  const { t } = useTranslation();
  const lang = useLang();
  const [readSafety, setReadSafety] = useState(false);
  const d = analysis.diagnosis;
  const sure = adv.confidenceTier ?? sureness(d);
  const unit = t(`units.${adv.areaUnit}`, { count: adv.area });
  const fieldText = `${formatNumber(adv.area, lang)} ${unit}`;
  const c = adv.chemical;
  const o = adv.organic;

  const problem =
    adv.headline ??
    (d ? (d.isHealthy ? t('farmer.answer.healthy', { crop: adv.cropName }) : t('farmer.answer.problem', { crop: adv.cropName, disease: d.name })) : t('farmer.answer.noLeaf'));

  const agents = o.agents.slice(0, 3);
  const organicLines = agents.map((a) => t('farmer.answer.agentLine', { name: a.name, dose: formatQuantity(a.dose.total, lang), field: fieldText, when: a.frequency ? `${a.timing}. ${a.frequency}` : a.timing }));
  const chemLine = c
    ? t('farmer.answer.chemLine', {
        dose: formatQuantity(c.dose.total, lang),
        product: c.formulation,
        water: formatQuantity(c.water.total, lang),
        field: fieldText,
      })
    : null;
  const tankLine = c?.tank ? t('farmer.answer.tankLine', { dose: formatQuantity(c.tank.dosePerTank, lang), size: c.tank.tankSizeL, count: c.tank.tankCount }) : null;
  const longDate = (iso) => formatDate(iso, lang, { day: 'numeric', month: 'long', year: 'numeric' });
  const safeFrom = !c?.safeHarvestDate
    ? null
    : c.waitUntil
      ? t('farmer.inputs.safeFromWait', { when: longDate(c.waitUntil), date: longDate(c.safeHarvestDate) })
      : t('farmer.answer.safeFrom', { date: longDate(c.safeHarvestDate) });
  const noChemicalText = adv.chemicalNote ?? t(`advisory.noChemical.${adv.chemicalUnavailableReason ?? 'no_diagnosis'}.title`);
  /** Healthy and unsure answers have nothing to buy or mix, so the two treatment cards are left out. */
  const treat = agents.length > 0 || Boolean(c);
  const unsure = sure === 'unsure';
  const historyBlocked = ['harvest_soon', 'season_limit', 'not_working'].includes(adv.chemicalUnavailableReason);
  const askHarvest = Boolean(inputs) && analysis.growthStage !== 'vegetative' && (Boolean(c) || adv.chemicalUnavailableReason === 'harvest_soon');
  const askProduct = Boolean(inputs) && !unsure && treat && (Boolean(c) || historyBlocked || Boolean(adv.ownProduct)) && adv.chemicalUnavailableReason !== 'organic_only';
  const askContext = Boolean(inputs) && !unsure && treat;

  const spoken = () =>
    [
      problem,
      adv.summary ?? '',
      unsure ? t('farmer.answer.unsureText') : '',
      adv.recommendationText ?? '',
      treat ? t('farmer.answer.organicWay') : '',
      ...organicLines,
      c ? t('farmer.answer.chemicalWay') : '',
      c && acknowledged ? `${chemLine} ${tankLine ?? ''}` : '',
      c ? t('farmer.answer.dontHarvest', { count: c.phiDays }) : '',
      c ? t('farmer.answer.wearSpoken') : '',
      ...(adv.steps ?? []).map((s) => `${s.title}. ${s.detail}`),
    ]
      .filter(Boolean)
      .join('. ');

  const showSpread = ASKS_SPREAD.has(adv.recommendation) || Boolean(spread);
  const practices = o.culturalPractices.length ? (
    <Disclosure summary={t('farmer.answer.practices')}>
      <ul className="list-disc space-y-1 pl-5">{o.culturalPractices.map((p) => <li key={p}>{p}</li>)}</ul>
    </Disclosure>
  ) : null;
  const amendments = o.amendments.filter((m) => m.dose.perArea.value > 0);
  /** The draft banner already says "check before you spray"; the long disclaimer then moves into the details. */
  const draftShown = Boolean(adv.knowledge) && adv.knowledge.status !== 'reviewed';

  return (
    <div className="mx-auto max-w-2xl space-y-4">
      <ContentLangNotice contentLang={adv.contentLang} lang={lang} />

      {/* 1. What's wrong */}
      <section className={CARD}>
        {d?.leafImageUrl ? <img src={d.leafImageUrl} alt="" aria-hidden="true" className="h-44 w-full object-cover sm:h-56" /> : null}
        <div className="space-y-3 p-4">
          <div className="flex flex-wrap items-center gap-2">
            {sure ? (
              <p className={cx('inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-sm font-bold', unsure ? 'bg-warn/15 text-warn' : 'bg-success/10 text-success')}>
                {unsure ? <AlertTriangle className="h-4 w-4 shrink-0" aria-hidden="true" /> : <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden="true" />}
                {t(`farmer.answer.sure.${sure}`)}
              </p>
            ) : null}
            <UrgencyChip urgency={adv.urgency} />
            {d?.photoCount > 1 ? (
              <p className="inline-flex items-center gap-1.5 rounded-full bg-surface-2 px-3 py-1 text-sm font-bold">
                <Images className="h-4 w-4 shrink-0" aria-hidden="true" />
                {t('farmer.answer.photos', { count: d.photoCount })}
              </p>
            ) : null}
          </div>
          <h1 className="text-[1.75rem] font-bold leading-tight">{problem}</h1>
          {adv.summary ? <p className="text-ink-muted">{adv.summary}</p> : null}
          <div className="grid grid-cols-2 gap-2 pt-1">
            <ReadAloudButton getText={spoken} variant="primary" className="w-full" />
            <Button variant="secondary" icon={Camera} onClick={retake} className="w-full">{t('diagnosis.retakeShort')}</Button>
          </div>
        </div>
      </section>

      {/* 2. The one thing to do. When there is nothing to treat, the engine's reason sits under it. */}
      {unsure ? (
        <div className="rounded-xl border-2 border-warn bg-warn/10 p-4" role="alert">
          <div className="flex gap-3">
            <AlertTriangle className="mt-0.5 h-6 w-6 shrink-0 text-warn" aria-hidden="true" />
            <div className="min-w-0 space-y-2">
              <p className="text-lg font-bold leading-snug">{adv.recommendationText ?? t('farmer.answer.unsureText')}</p>
              {!c ? <p className="text-ink-muted">{noChemicalText}</p> : null}
            </div>
          </div>
          <div className="mt-4 grid gap-2 sm:grid-cols-2">
            <Button size="lg" icon={Phone} href="tel:18001801551" fullWidth>{t('diagnosis.callKcc')}</Button>
            <Button size="lg" variant="secondary" to="/app/help" fullWidth>{t('diagnosis.askExpert')}</Button>
          </div>
        </div>
      ) : adv.recommendationText ? (
        <div className="flex gap-3 rounded-xl bg-forest p-4 text-on-forest">
          <ArrowRightCircle className="mt-0.5 h-6 w-6 shrink-0 text-ochre" aria-hidden="true" />
          <div className="min-w-0 space-y-2">
            <p className="text-lg font-bold leading-snug">{adv.recommendationText}</p>
            {!treat ? <p className="text-on-forest/85">{noChemicalText}</p> : null}
          </div>
        </div>
      ) : null}

      {showSpread && onSpread ? <SpreadChooser value={spread} onChange={onSpread} busy={spreadBusy} /> : null}

      <PlanNotes notes={adv.planNotes} spraysUsed={adv.spraysUsed} />

      {treat ? (
        <>
          <div className="space-y-3 pt-2">
            <h2 className="font-sans text-xl font-bold">{t('farmer.answer.today')}</h2>
            {areaControl}
          </div>

          {/* 3a. Organic way */}
          <section className={CARD} aria-labelledby="org-way">
            <WayHeader id="org-way" icon={Leaf} tone="organic" title={t('farmer.answer.organicWay')} cost={agents.length ? formatCurrency(adv.cost.organic.total, adv.cost.currency, lang) : null} />
            <div className="space-y-4 p-4">
              {agents.length ? (
                <>
                  {o.usage ? <p className="text-sm text-ink-muted">{o.usage}</p> : null}
                  <ol className="space-y-4">
                    {agents.map((a, i) => (
                      <li key={a.name} className="flex gap-3">
                        <span className="grid h-7 w-7 shrink-0 place-items-center rounded-full bg-organic text-sm font-bold text-white dark:text-forest-deep">{i + 1}</span>
                        <div className="min-w-0 flex-1 space-y-1">
                          <p className="font-bold leading-snug">{a.name}</p>
                          <p>
                            <span className="rounded-md bg-organic-soft px-2 py-0.5 font-bold tabular text-organic">{formatQuantity(a.dose.total, lang)}</span>{' '}
                            <span className="text-ink-muted">{t('farmer.answer.doseFor', { field: fieldText })}</span>
                          </p>
                          {a.timing ? <p className="flex gap-1.5 text-sm text-ink-muted"><Clock className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />{a.timing}</p> : null}
                          {a.frequency ? <p className="flex gap-1.5 text-sm text-ink-muted"><Repeat className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />{a.frequency}</p> : null}
                        </div>
                      </li>
                    ))}
                  </ol>
                </>
              ) : (
                <p>{o.effectiveness.note}</p>
              )}
              {o.effectiveness.onsetDays > 0 && c && agents.length ? (
                <p className="flex gap-2 rounded-lg bg-surface-2 p-3 text-sm"><Info className="mt-0.5 h-4 w-4 shrink-0 text-organic" aria-hidden="true" />{t('farmer.answer.organicSlow', { days: o.effectiveness.onsetDays })}</p>
              ) : null}
              {o.recipes[0] ? <RecipeViewer recipe={o.recipes[0]} /> : null}
              {practices}
            </div>
          </section>

          {askHarvest ? <HarvestChooser value={inputs.harvest} onChange={inputs.onHarvest} busy={spreadBusy} /> : null}

          {/* 3b. Chemical way – amount only after the safety check */}
          {c ? (
            <section className={CARD} aria-labelledby="chem-way">
              <WayHeader id="chem-way" icon={FlaskConical} tone="chem" title={t('farmer.answer.chemicalWay')} cost={adv.cost.chemical ? formatCurrency(adv.cost.chemical.total, adv.cost.currency, lang) : null} />
              <div className="space-y-4 p-4">
                <div>
                  <p className="text-lg font-bold leading-snug">{c.formulation}</p>
                  {c.why ? <p className="mt-1 text-sm text-ink-muted">{c.why}</p> : null}
                </div>
                <p className="flex items-start gap-3 rounded-lg bg-danger/10 p-3 font-bold text-danger">
                  <Clock className="mt-0.5 h-6 w-6 shrink-0" aria-hidden="true" />
                  <span>
                    {t('farmer.answer.dontHarvest', { count: c.phiDays })}
                    {safeFrom ? <span className="mt-0.5 block text-sm font-semibold">{safeFrom}</span> : null}
                  </span>
                </p>
                {c.nearbyWarnings?.length ? (
                  <ul className="space-y-2 rounded-lg border-2 border-warn/60 bg-warn/10 p-3" aria-label={t('farmer.inputs.nearWarningsTitle')}>
                    {c.nearbyWarnings.map((w) => (
                      <li key={w} className="flex gap-2 font-semibold"><AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-warn" aria-hidden="true" /><span>{w}</span></li>
                    ))}
                  </ul>
                ) : null}
                {c.waitUntil ? (
                  <p className="flex items-start gap-3 rounded-lg bg-warn/10 p-3 font-semibold text-warn">
                    <CalendarClock className="mt-0.5 h-6 w-6 shrink-0" aria-hidden="true" />
                    <span>{t('farmer.inputs.waitUntil', { date: formatDate(c.waitUntil, lang, { day: 'numeric', month: 'long' }) })}</span>
                  </p>
                ) : null}
                <ToxicityBand toxicity={c.toxicity} compact />
                <div>
                  <p className="mb-2 text-sm font-semibold">{t('farmer.answer.wear')}</p>
                  <ul className="grid grid-cols-3 gap-2 sm:grid-cols-6">
                    {c.ppe.map((p) => {
                      const Icon = PPE_ICONS[p.icon];
                      return (
                        <li key={p.id} className="flex flex-col items-center gap-1 rounded-lg bg-surface-2 px-1 py-2 text-center text-xs font-medium leading-tight">
                          <Icon className="h-6 w-6 text-chem" aria-hidden="true" />
                          {p.label}
                        </li>
                      );
                    })}
                  </ul>
                </div>
                {!acknowledged ? (
                  <div className="space-y-3 rounded-lg border-2 border-dashed border-chem/50 p-3" data-demo="safety-gate">
                    <Checkbox checked={readSafety} onChange={setReadSafety} tone="chem" label={t('farmer.answer.promise', { count: c.phiDays })} />
                    <Button variant="chem" size="lg" fullWidth icon={ShieldCheck} disabled={!readSafety} onClick={onAcknowledge}>{t('advisory.showDosage')}</Button>
                  </div>
                ) : (
                  <div className="rounded-lg border-2 border-chem/40 bg-chem-soft p-4">
                    <p className="text-lg font-bold leading-snug">{chemLine}</p>
                    {tankLine ? <p className="mt-1">{tankLine}</p> : null}
                    {c.sprayTiming ? <p className="mt-2 flex gap-1.5 text-sm text-ink-muted"><Clock className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />{c.sprayTiming}</p> : null}
                    {c.rotationNote ? <p className="mt-1 flex gap-1.5 text-sm text-ink-muted"><Repeat className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />{c.rotationNote}</p> : null}
                  </div>
                )}
                {adv.lowConfidence ? <p className="font-semibold text-warn">{t('advisory.lowConfidenceChem')}</p> : null}
                {c.complianceNote ? <p className="text-xs leading-relaxed text-ink-muted">{c.complianceNote}</p> : null}
              </div>
            </section>
          ) : (
            <p className="flex gap-3 rounded-xl bg-surface-2 p-4 font-semibold"><FlaskConical className="mt-0.5 h-5 w-5 shrink-0 text-ink-muted" aria-hidden="true" />{noChemicalText}</p>
          )}

          {askProduct ? <OwnProductCheck cropId={analysis.cropId} check={adv.ownProduct} onUse={inputs.onOwnProduct} onClear={() => inputs.onOwnProduct(null)} busy={spreadBusy} /> : null}
          {askContext ? <FieldContext organicOnly={inputs.organicOnly} onOrganicOnly={inputs.onOrganicOnly} nearby={inputs.nearby} onNearby={inputs.onNearby} /> : null}
        </>
      ) : (
        practices
      )}

      {/* 4. Day-by-day steps */}
      <NextSteps steps={adv.steps} />

      {/* 5. Soil */}
      {analysis.soil ? (
        <section className={cx(CARD, 'p-4')} aria-labelledby="soil-h">
          <h2 id="soil-h" className="mb-3 font-sans text-xl font-bold">{t('farmer.answer.soil')}</h2>
          <SimpleSoil report={analysis.soil} />
          {amendments.length ? (
            <ul className="mt-3 space-y-2">
              {amendments.map((m) => (
                <li key={m.id} className="rounded-lg bg-organic-soft p-3">
                  {t('farmer.answer.soilFix', { product: m.product, dose: formatQuantity(m.dose.total, lang), when: m.timing })}
                </li>
              ))}
            </ul>
          ) : null}
        </section>
      ) : null}

      {/* 6. What to watch, and when to call */}
      <WatchAndCall watchFor={adv.watchFor} callExpertIf={adv.callExpertIf} showCall={!unsure} />

      {/* 7. Actions */}
      <div className={cx('grid gap-2', treat && 'sm:grid-cols-2')}>
        {treat ? <Button size="lg" icon={CalendarPlus} onClick={onSchedule} loading={scheduling}>{t('farmer.answer.remind')}</Button> : null}
        <Button size="lg" variant="secondary" icon={Share2} onClick={onShare}>{t('advisory.whatsapp')}</Button>
      </div>

      <KnowledgeBanner knowledge={adv.knowledge} machineTranslated={adv.machineTranslated} />
      {!draftShown && adv.disclaimer ? <p className="rounded-lg bg-surface-2 p-3 text-sm text-ink-muted">{adv.disclaimer}</p> : null}

      <BasedOn inputs={adv.inputs} />

      <Disclosure summary={t('farmer.answer.details')}>
        <div className="space-y-6">
          {draftShown && adv.disclaimer ? <p className="text-sm text-ink-muted">{adv.disclaimer}</p> : null}
          <KnowledgeSources knowledge={adv.knowledge} howItSpreads={adv.howItSpreads} />
          {details}
        </div>
      </Disclosure>
      <ReportTranslation screen="advisory" />
    </div>
  );
}
