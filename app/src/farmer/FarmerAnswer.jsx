import { useState } from 'react';
import {
  AlertTriangle, ArrowRightCircle, BookOpen, CalendarClock, CalendarPlus, Camera, CheckCircle2, Clock, Eye, FlaskConical, Images,
  Info, Leaf, ListChecks, Phone, Repeat, Share2, ShieldCheck, SlidersHorizontal, TestTube,
} from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button, Checkbox, ContentLangNotice, Disclosure } from '@/components/ui';
import { PPE_ICONS, ToxicityBand } from '@/components/features/advisory/Safety';
import RecipeViewer from '@/components/features/advisory/RecipeViewer';
import ReadAloudButton from '@/components/features/common/ReadAloudButton';
import { useLang } from '@/hooks/useLang';
import { formatCurrency, formatDate, formatNumber, formatQuantity } from '@/utils/format';
import { cx } from '@/utils/browser';
import { Fold, KnowledgeBanner, KnowledgeSources, NextSteps, ReportTranslation, SimpleSoil, SpreadChooser, UrgencyChip, WatchAndCall } from './FarmerBits';
import { BasedOn, FieldContext, HarvestChooser, OwnProductCheck, PlanNotes } from './FarmerInputs';

/** Used only for advice that the demo engine produced (it has no confidenceTier). */
function sureness(d) {
  if (!d) return null;
  if (d.lowConfidence) return 'unsure';
  return d.confidence >= 0.85 ? 'sure' : 'likely';
}

/** Treatable problems are the only ones where "how much of the field" changes the advice. */
const ASKS_SPREAD = new Set(['organic_first', 'combined', 'chemical_advised', 'remove_and_protect']);

/** The inputs that sit in "Make this advice fit your field"; the badge counts how many of them the advice used. */
const FIT_INPUTS = new Set(['sprays', 'harvest', 'own_product', 'tank', 'organic_only', 'nearby']);

/** First sentence and the rest ("Start with the organic steps today." / "Use the chemical spray only if..."). */
function firstSentence(text) {
  const m = text.match(/^(.+?[.!?\u0964])\s+(.+)$/s);
  return m ? [m[1], m[2]] : [text, ''];
}

const CARD = 'overflow-hidden rounded-xl border border-line bg-surface shadow-card dark:shadow-none';

/**
 * Farmer answer screen, built to be read on a small phone in a few seconds.
 *
 * The first screen holds only the verdict: the photo, what is wrong, how sure we are, and ONE sentence on what to do.
 * Below it, organic and chemical are two tabs that show one way at a time, never both stacked. Everything else
 * (next days, what to watch, soil, how to make the advice fit the field, why we say this) is a collapsed section.
 *
 * The words, doses and dates come from the decision engine (backend/cropwise_api/advisory). The mock engine fills only
 * the older fields, so every new field falls back to the older wording.
 */
export default function FarmerAnswer({ analysis, advisory: adv, acknowledged, onAcknowledge, onSchedule, onShare, scheduling, retake, details, spread, onSpread, spreadBusy, areaControl, inputs }) {
  const { t } = useTranslation();
  const lang = useLang();
  const [readSafety, setReadSafety] = useState(false);
  const [showMap, setShowMap] = useState(false);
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
  const chemLine = c
    ? t('farmer.answer.chemLine', { dose: formatQuantity(c.dose.total, lang), product: c.formulation, water: formatQuantity(c.water.total, lang), field: fieldText })
    : null;
  const tankLine = c?.tank ? t('farmer.answer.tankLine', { dose: formatQuantity(c.tank.dosePerTank, lang), size: c.tank.tankSizeL, count: c.tank.tankCount }) : null;
  const longDate = (iso) => formatDate(iso, lang, { day: 'numeric', month: 'long', year: 'numeric' });
  const safeFrom = !c?.safeHarvestDate
    ? null
    : c.waitUntil
      ? t('farmer.inputs.safeFromWait', { when: longDate(c.waitUntil), date: longDate(c.safeHarvestDate) })
      : t('farmer.answer.safeFrom', { date: longDate(c.safeHarvestDate) });
  const noChemicalText = adv.chemicalNote ?? t(`advisory.noChemical.${adv.chemicalUnavailableReason ?? 'no_diagnosis'}.title`);
  /** Healthy and unsure answers have nothing to buy or mix, so there is nothing to choose between. */
  const treat = agents.length > 0 || Boolean(c);
  const unsure = sure === 'unsure';
  const healthy = Boolean(adv.isHealthy);
  const showSpread = ASKS_SPREAD.has(adv.recommendation) || Boolean(spread);
  const historyBlocked = ['harvest_soon', 'season_limit', 'not_working'].includes(adv.chemicalUnavailableReason);
  const askHarvest = Boolean(inputs) && analysis.growthStage !== 'vegetative' && (Boolean(c) || adv.chemicalUnavailableReason === 'harvest_soon');
  const askProduct = Boolean(inputs) && !unsure && treat && (Boolean(c) || historyBlocked || Boolean(adv.ownProduct)) && adv.chemicalUnavailableReason !== 'organic_only';
  const askContext = Boolean(inputs) && !unsure && treat;
  const fitUsed = (adv.inputs ?? []).filter((i) => FIT_INPUTS.has(i.id) && i.used).length;
  const organicCost = agents.length ? formatCurrency(adv.cost.organic.total, adv.cost.currency, lang) : null;
  const chemCost = c && adv.cost.chemical ? formatCurrency(adv.cost.chemical.total, adv.cost.currency, lang) : null;

  // Which way is open first: the one the advice leans to. The farmer can switch with one tap.
  const [way, setWay] = useState(adv.recommendation === 'chemical_advised' && c ? 'chemical' : 'organic');
  const open = c && agents.length ? way : c ? 'chemical' : 'organic';

  const tone = unsure ? 'warn' : healthy || adv.urgency === 'none' ? 'ok' : adv.urgency === 'high' ? 'danger' : 'warn';
  const TONE_BAR = { ok: 'border-t-success', warn: 'border-t-warn', danger: 'border-t-danger' };

  const spoken = () =>
    [
      problem,
      adv.summary ?? '',
      unsure ? t('farmer.answer.unsureText') : '',
      adv.recommendationText ?? '',
      treat ? t('farmer.answer.organicWay') : '',
      ...agents.map((a) => t('farmer.answer.agentLine', { name: a.name, dose: formatQuantity(a.dose.total, lang), field: fieldText, when: a.frequency ? `${a.timing}. ${a.frequency}` : a.timing })),
      c ? t('farmer.answer.chemicalWay') : '',
      c && acknowledged ? `${chemLine} ${tankLine ?? ''}` : '',
      c ? t('farmer.answer.dontHarvest', { count: c.phiDays }) : '',
      c ? t('farmer.answer.wearSpoken') : '',
      ...(adv.steps ?? []).map((s) => `${s.title}. ${s.detail}`),
    ]
      .filter(Boolean)
      .join('. ');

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

      {/* 1. The verdict: the whole first screen */}
      <section className={cx(CARD, 'border-t-[6px]', TONE_BAR[tone])}>
        {d?.leafImageUrl ? (
          <div className="relative">
            {showMap && d.attentionUrl ? (
              <img src={d.attentionUrl} alt={t('farmer.answer.mapAlt')} className="max-h-72 w-full bg-surface-2 object-contain" />
            ) : (
              <img src={d.leafImageUrl} alt="" aria-hidden="true" className="h-44 w-full object-cover sm:h-56" />
            )}
            {d.attentionUrl ? (
              <button
                type="button"
                onClick={() => setShowMap((v) => !v)}
                aria-pressed={showMap}
                className="absolute bottom-2 right-2 inline-flex min-h-[44px] items-center gap-1.5 rounded-full bg-black/70 px-3.5 text-sm font-bold text-white"
              >
                <Eye className="h-5 w-5" aria-hidden="true" />
                {showMap ? t('farmer.answer.showPhoto') : t('farmer.answer.showMap')}
              </button>
            ) : null}
          </div>
        ) : null}
        {showMap && d?.attentionUrl ? <p className="border-b border-line bg-surface-2 px-4 py-2 text-sm text-ink-muted">{t('farmer.answer.mapCaption')}</p> : null}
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
          {/* the one sentence: what to do */}
          {unsure ? (
            <div className="space-y-3 rounded-xl border-2 border-warn bg-warn/10 p-3" role="alert">
              <p className="text-lg font-bold leading-snug">{adv.recommendationText ?? t('farmer.answer.unsureText')}</p>
              <div className="grid gap-2">
                <Button size="lg" icon={Phone} href="tel:18001801551" fullWidth>{t('diagnosis.callKcc')}</Button>
                <Button size="lg" variant="secondary" icon={Camera} onClick={retake} fullWidth>{t('diagnosis.retakeShort')}</Button>
              </div>
            </div>
          ) : adv.recommendationText ? (
            <div className="flex gap-3 rounded-xl bg-forest p-3.5 text-on-forest">
              <ArrowRightCircle className="mt-0.5 h-6 w-6 shrink-0 text-ochre" aria-hidden="true" />
              <div className="min-w-0 space-y-1.5">
                <p className="text-xl font-bold leading-snug">{firstSentence(adv.recommendationText)[0]}</p>
                {firstSentence(adv.recommendationText)[1] ? <p className="text-on-forest/85">{firstSentence(adv.recommendationText)[1]}</p> : null}
                {!treat && !healthy ? <p className="text-on-forest/85">{noChemicalText}</p> : null}
              </div>
            </div>
          ) : null}
          <div className="grid grid-cols-2 gap-2">
            <ReadAloudButton getText={spoken} variant="primary" className="w-full" />
            {unsure ? <Button variant="secondary" to="/app/help" fullWidth>{t('diagnosis.askExpert')}</Button> : <Button variant="secondary" icon={Camera} onClick={retake} className="w-full">{t('diagnosis.retakeShort')}</Button>}
          </div>
        </div>
      </section>

      {showSpread && onSpread ? <SpreadChooser value={spread} onChange={onSpread} busy={spreadBusy} /> : null}

      {/* 2. What to do today: one way at a time */}
      {treat ? (
        <section className="space-y-3" aria-labelledby="today-h">
          <h2 id="today-h" className="pt-1 font-sans text-xl font-bold">{t('farmer.answer.today')}</h2>
          {areaControl}
          {c && agents.length ? (
            <div className="grid grid-cols-2 gap-2" role="tablist" aria-label={t('farmer.answer.today')}>
              {[
                { id: 'organic', icon: Leaf, label: t('farmer.answer.organicWay'), cost: organicCost, tone: 'organic' },
                { id: 'chemical', icon: FlaskConical, label: t('farmer.answer.chemicalWay'), cost: chemCost, tone: 'chem' },
              ].map(({ id, icon: Icon, label, cost, tone: wayTone }) => (
                <button
                  key={id}
                  type="button"
                  role="tab"
                  id={`way-${id}`}
                  aria-selected={open === id}
                  aria-controls={`panel-${id}`}
                  onClick={() => setWay(id)}
                  className={cx(
                    'flex min-h-[72px] flex-col items-start justify-center gap-0.5 rounded-xl border-2 px-3 py-2 text-left transition-colors',
                    open === id ? (wayTone === 'chem' ? 'border-chem bg-chem-soft' : 'border-organic bg-organic-soft') : 'border-line bg-surface',
                  )}
                >
                  <span className="flex items-center gap-2 font-bold leading-tight">
                    <Icon className={cx('h-5 w-5 shrink-0', wayTone === 'chem' ? 'text-chem' : 'text-organic')} aria-hidden="true" />
                    {label}
                  </span>
                  {cost ? <span className="text-sm font-semibold tabular text-ink-muted">{cost}</span> : null}
                </button>
              ))}
            </div>
          ) : null}

          {/* organic */}
          {agents.length ? (
            <section className={cx(CARD, open !== 'organic' && 'hidden')} role="tabpanel" id="panel-organic" aria-labelledby={c ? 'way-organic' : 'org-way'}>
              {!c ? (
                <div className="flex items-center gap-3 bg-organic-soft px-4 py-3">
                  <Leaf className="h-6 w-6 shrink-0 text-organic" aria-hidden="true" />
                  <h3 id="org-way" className="flex-1 font-sans text-lg font-bold">{t('farmer.answer.organicWay')}</h3>
                  {organicCost ? <span className="rounded-full bg-surface px-2.5 py-0.5 text-sm font-bold tabular">{organicCost}</span> : null}
                </div>
              ) : null}
              <div className="space-y-4 p-4">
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
                {o.effectiveness.onsetDays > 0 && c ? (
                  <p className="flex gap-2 rounded-lg bg-surface-2 p-3 text-sm"><Info className="mt-0.5 h-4 w-4 shrink-0 text-organic" aria-hidden="true" />{t('farmer.answer.organicSlow', { days: o.effectiveness.onsetDays })}</p>
                ) : null}
                {o.recipes[0] ? <RecipeViewer recipe={o.recipes[0]} /> : null}
                {practices}
              </div>
            </section>
          ) : null}

          {/* chemical: the amount only after the safety promise */}
          {c ? (
            <section className={cx(CARD, open !== 'chemical' && 'hidden')} role="tabpanel" id="panel-chemical" aria-labelledby={agents.length ? 'way-chemical' : 'chem-way'}>
              {!agents.length ? (
                <div className="flex items-center gap-3 bg-chem-soft px-4 py-3">
                  <FlaskConical className="h-6 w-6 shrink-0 text-chem" aria-hidden="true" />
                  <h3 id="chem-way" className="flex-1 font-sans text-lg font-bold">{t('farmer.answer.chemicalWay')}</h3>
                  {chemCost ? <span className="rounded-full bg-surface px-2.5 py-0.5 text-sm font-bold tabular">{chemCost}</span> : null}
                </div>
              ) : null}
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
        </section>
      ) : practices}

      {/* 3. Everything else, closed until asked for */}
      <div className="space-y-3">
        {treat && inputs ? (
          <Fold title={t('farmer.answer.foldFit')} icon={SlidersHorizontal} badge={fitUsed ? t('farmer.answer.foldFitBadge', { count: fitUsed }) : null}>
            <PlanNotes notes={adv.planNotes} spraysUsed={adv.spraysUsed} bare />
            {askHarvest ? <HarvestChooser value={inputs.harvest} onChange={inputs.onHarvest} busy={spreadBusy} bare /> : null}
            {askProduct ? <OwnProductCheck cropId={analysis.cropId} check={adv.ownProduct} onUse={inputs.onOwnProduct} onClear={() => inputs.onOwnProduct(null)} busy={spreadBusy} bare /> : null}
            {askContext ? <FieldContext organicOnly={inputs.organicOnly} onOrganicOnly={inputs.onOrganicOnly} nearby={inputs.nearby} onNearby={inputs.onNearby} bare /> : null}
          </Fold>
        ) : (
          <PlanNotes notes={adv.planNotes} spraysUsed={adv.spraysUsed} />
        )}

        {adv.steps?.length ? (
          <Fold title={t('farmer.answer.foldNext')} icon={ListChecks} badge={formatNumber(adv.steps.length, lang)}>
            <NextSteps steps={adv.steps} bare />
          </Fold>
        ) : null}

        {adv.watchFor?.length || adv.callExpertIf?.length ? (
          <Fold title={t('farmer.answer.foldWatch')} icon={Eye}>
            <WatchAndCall watchFor={adv.watchFor} callExpertIf={adv.callExpertIf} showCall={!unsure} />
          </Fold>
        ) : null}

        {analysis.soil ? (
          <Fold title={t('farmer.answer.soil')} icon={TestTube} defaultOpen={!d}>
            <SimpleSoil report={analysis.soil} />
            {amendments.length ? (
              <ul className="space-y-2">
                {amendments.map((m) => (
                  <li key={m.id} className="rounded-lg bg-organic-soft p-3">
                    {t('farmer.answer.soilFix', { product: m.product, dose: formatQuantity(m.dose.total, lang), when: m.timing })}
                  </li>
                ))}
              </ul>
            ) : null}
          </Fold>
        ) : null}

        {adv.summary || adv.howItSpreads || !treat ? (
          <Fold title={t('farmer.answer.foldAbout')} icon={BookOpen}>
            {adv.summary ? <p className="text-lg">{adv.summary}</p> : null}
            {!treat ? <p className="rounded-lg bg-surface-2 p-3 font-semibold">{noChemicalText}</p> : null}
            {adv.howItSpreads ? (
              <div>
                <h3 className="font-semibold">{t('farmer.answer.howItSpreads')}</h3>
                <p className="text-ink-muted">{adv.howItSpreads}</p>
              </div>
            ) : null}
          </Fold>
        ) : null}
      </div>

      {/* 4. Actions */}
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
          <KnowledgeSources knowledge={adv.knowledge} howItSpreads={null} />
          {details}
        </div>
      </Disclosure>
      <ReportTranslation screen="advisory" />
    </div>
  );
}
