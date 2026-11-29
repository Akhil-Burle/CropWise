import { useState } from 'react';
import { CheckCircle2, Minus, Phone, Plus, ScanLine, TrendingDown, TrendingUp } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { toAppError, useServices } from '@/services';
import { useServiceQuery } from '@/hooks/useServiceQuery';
import { useLang } from '@/hooks/useLang';
import { useErrorMessage } from '@/hooks/useErrorMessage';
import { toast } from '@/store/toastStore';
import { Button, Field, Modal, Select, TextInput } from '@/components/ui';
import FarmPicker, { useActiveFarm } from '@/components/features/common/FarmPicker';
import { dayKey, formatDate } from '@/utils/format';
import { cx } from '@/utils/browser';

/**
 * The spray history the decision engine uses (engine.py step 3b): which products were sprayed and when (resistance
 * groups, season limits, waiting periods), and whether a spray helped. A spray that did not help makes the next advice
 * spray without waiting (after organic) or switch group and suggest an expert (after a chemical).
 */

const OUTCOMES = [
  { id: 'better', icon: TrendingUp },
  { id: 'same', icon: Minus },
  { id: 'worse', icon: TrendingDown },
];
/** A spray is worth asking about once it has had time to work, and until the next check would be due. */
export const ASK_FROM_DAYS = 4;
export const ASK_UNTIL_DAYS = 21;

const daysSince = (iso) => Math.round((Date.parse(dayKey(new Date())) - Date.parse(iso)) / 86_400_000);

export function needsFollowUp(tr) {
  if (tr.status !== 'done' || !tr.doneDate || tr.outcome) return false;
  const d = daysSince(tr.doneDate);
  return d >= ASK_FROM_DAYS && d <= ASK_UNTIL_DAYS;
}

/** Better / same / worse. Saves the answer on the spray. */
export function OutcomeButtons({ treatment, onSaved, size = 'md' }) {
  const { t } = useTranslation();
  const lang = useLang();
  const services = useServices();
  const toMessage = useErrorMessage();
  const [busy, setBusy] = useState(null);
  const save = async (outcome) => {
    setBusy(outcome);
    try {
      const updated = await services.treatments.setOutcome(treatment.id, outcome, lang);
      if (outcome === 'better') toast.success(t('farmer.followUp.thanksBetter'));
      onSaved?.(updated);
    } catch (e) {
      toast.error(toMessage(toAppError(e))?.title ?? '');
    } finally {
      setBusy(null);
    }
  };
  return (
    <div className="grid grid-cols-3 gap-2" role="group" aria-label={t('farmer.followUp.question')}>
      {OUTCOMES.map(({ id, icon }) => (
        <Button key={id} variant={treatment.outcome === id ? 'primary' : 'secondary'} size={size} icon={icon} loading={busy === id} onClick={() => save(id)} aria-pressed={treatment.outcome === id}>
          {t(`farmer.followUp.${id}`)}
        </Button>
      ))}
    </div>
  );
}

/** Home card: "Did the spray help?" for the most recent spray that has had time to work. */
export function FollowUpCard() {
  const { t } = useTranslation();
  const lang = useLang();
  const done = useServiceQuery((s) => s.treatments.list({ lang, status: 'done', pageSize: 10, sort: 'date_desc' }), [lang]);
  const [answered, setAnswered] = useState(null);
  const tr = done.data?.items.find(needsFollowUp);
  if (answered && answered.outcome !== 'better') {
    return (
      <section className="rounded-xl border-2 border-warn bg-warn/10 p-4" role="status">
        <p className="text-lg font-bold leading-snug">{t('farmer.followUp.notBetterTitle')}</p>
        <p className="mt-1">{t(answered.type === 'chemical' ? 'farmer.followUp.notBetterChemical' : 'farmer.followUp.notBetterOrganic')}</p>
        <div className="mt-3 grid gap-2 sm:grid-cols-2">
          <Button size="lg" icon={ScanLine} to="/app/check">{t('farmer.followUp.checkAgain')}</Button>
          <Button size="lg" variant="secondary" icon={Phone} href="tel:18001801551">{t('diagnosis.callKcc')}</Button>
        </div>
      </section>
    );
  }
  if (!tr) return null;
  return (
    <section className="rounded-xl border border-line bg-surface p-4 shadow-card dark:shadow-none" aria-labelledby="follow-h">
      <h2 id="follow-h" className="font-sans text-lg font-bold leading-snug">{t('farmer.followUp.question')}</h2>
      <p className="mt-0.5 text-ink-muted">
        {t('farmer.followUp.what', { product: tr.title, crop: tr.cropName ?? '', date: formatDate(tr.doneDate, lang, { day: 'numeric', month: 'long', year: undefined }) })}
      </p>
      <div className="mt-3">
        <OutcomeButtons treatment={tr} onSaved={(u) => { setAnswered(u); done.reload(); }} />
      </div>
    </section>
  );
}

const WHEN = [0, 3, 7, 14, 30];
const ORGANIC = '__organic';
const OTHER = '__other';

/** "Add a spray you already did": so sprays from before the app count for rotation and season limits. */
export function AddPastSpray({ onAdded }) {
  const { t } = useTranslation();
  const lang = useLang();
  const services = useServices();
  const toMessage = useErrorMessage();
  const farms = useServiceQuery((s) => s.farms.list({ pageSize: 50 }), []);
  const products = useServiceQuery((s) => s.advisory.listProducts(), []);
  const { farm, setFarmId } = useActiveFarm(farms.data?.items);
  const [open, setOpen] = useState(false);
  const [choice, setChoice] = useState('');
  const [typed, setTyped] = useState('');
  const [daysAgo, setDaysAgo] = useState(7);
  const [busy, setBusy] = useState(false);
  if (!farms.data?.items.length) return null;

  const product = products.data?.find((p) => p.id === choice);
  const name = product?.name ?? (choice === ORGANIC ? typed.trim() || t('farmer.addSpray.organicDefault') : typed.trim());
  const ready = Boolean(choice) && Boolean(name);
  const reset = () => { setChoice(''); setTyped(''); setDaysAgo(7); };

  const save = async () => {
    if (!ready || !farm) return;
    setBusy(true);
    const date = new Date(Date.now() - daysAgo * 86_400_000);
    try {
      await services.treatments.create(
        {
          farmId: farm.id,
          type: choice === ORGANIC ? 'organic' : 'chemical',
          title: name,
          product: name,
          dose: null,
          scheduledDate: dayKey(date),
          doneDate: dayKey(date),
          phiDays: product?.phiDays ?? null,
          reminder: false,
          analysisId: null,
          chemicalId: product?.id ?? null,
        },
        lang,
      );
      toast.success(t('farmer.addSpray.saved'));
      setOpen(false);
      reset();
      onAdded?.();
    } catch (e) {
      toast.error(toMessage(toAppError(e))?.title ?? '');
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <Button variant="secondary" size="lg" fullWidth icon={Plus} onClick={() => setOpen(true)}>{t('farmer.addSpray.button')}</Button>
      <Modal
        open={open}
        onClose={() => setOpen(false)}
        title={t('farmer.addSpray.title')}
        description={t('farmer.addSpray.text')}
        variant="sheet"
        footer={<Button size="lg" fullWidth icon={CheckCircle2} onClick={save} loading={busy} disabled={!ready}>{t('farmer.addSpray.save')}</Button>}
      >
        <div className="space-y-4">
          {farms.data.items.length > 1 ? <FarmPicker farms={farms.data.items} value={farm?.id} onChange={setFarmId} /> : null}
          <Field label={t('farmer.addSpray.what')}>
            <Select value={choice} onChange={(e) => setChoice(e.target.value)}>
              <option value="">{t('farmer.inputs.pickPlaceholder')}</option>
              {(products.data ?? []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              <option value={ORGANIC}>{t('farmer.addSpray.organic')}</option>
              <option value={OTHER}>{t('farmer.addSpray.other')}</option>
            </Select>
          </Field>
          {choice === OTHER || choice === ORGANIC ? (
            <Field label={choice === OTHER ? t('farmer.addSpray.typeName') : t('farmer.addSpray.typeOrganic')} hint={choice === OTHER ? t('farmer.addSpray.typeHint') : undefined}>
              <TextInput value={typed} onChange={(e) => setTyped(e.target.value)} maxLength={120} />
            </Field>
          ) : null}
          <fieldset>
            <legend className="mb-2 text-sm font-semibold">{t('farmer.addSpray.when')}</legend>
            <div className="grid grid-cols-3 gap-2 sm:grid-cols-5" role="radiogroup">
              {WHEN.map((d) => (
                <button
                  key={d}
                  type="button"
                  role="radio"
                  aria-checked={daysAgo === d}
                  onClick={() => setDaysAgo(d)}
                  className={cx('min-h-[52px] rounded-lg border-2 px-2 text-sm font-bold leading-tight', daysAgo === d ? 'border-forest bg-forest text-on-forest' : 'border-line bg-surface')}
                >
                  {d === 0 ? t('farmer.addSpray.today') : t('farmer.addSpray.daysAgo', { count: d })}
                </button>
              ))}
            </div>
          </fieldset>
        </div>
      </Modal>
    </>
  );
}
