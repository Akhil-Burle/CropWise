import { useState } from 'react';
import { AlertTriangle, Ban, CalendarClock, CheckCircle2, Info, Package, ScanLine, X } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { toAppError, useServices } from '@/services';
import { useServiceQuery } from '@/hooks/useServiceQuery';
import { useErrorMessage } from '@/hooks/useErrorMessage';
import { Button, Field, Modal, Select } from '@/components/ui';
import UploadPanel from '@/components/features/analysis/UploadPanel';
import { cx } from '@/utils/browser';

/**
 * What the farmer can add on the answer screen besides the photos. Each answer is sent to the decision engine,
 * which changes the advice (backend/cropwise_api/advisory/engine.py, step 3b):
 *   HarvestChooser   days to the next picking: products whose waiting period runs past it are not offered
 *   OwnProductCheck  a pesticide already at home, from a photo of its pack or the list: used when it fits
 *   PlanNotes        how the farmer's information (these answers and the spray history) changed the advice
 */

/** Days to the next picking, sent as harvestInDays. "later" sends nothing. */
export const HARVEST_CHOICES = [
  { id: '3', days: 3 },
  { id: '7', days: 7 },
  { id: '14', days: 14 },
  { id: 'later', days: null },
];

export function HarvestChooser({ value, onChange, busy }) {
  const { t } = useTranslation();
  return (
    <section className="rounded-xl border border-line bg-surface p-4 shadow-card dark:shadow-none" aria-labelledby="harvest-h">
      <h2 id="harvest-h" className="flex items-center gap-2 font-sans text-lg font-bold">
        <CalendarClock className="h-5 w-5 shrink-0 text-clay" aria-hidden="true" />
        {t('farmer.inputs.harvestTitle')}
      </h2>
      <p className="text-sm text-ink-muted">{t('farmer.inputs.harvestHint')}</p>
      <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4" role="radiogroup" aria-labelledby="harvest-h" aria-busy={busy}>
        {HARVEST_CHOICES.map(({ id }) => (
          <button
            key={id}
            type="button"
            role="radio"
            aria-checked={value === id}
            onClick={() => onChange(value === id ? null : id)}
            className={cx(
              'min-h-[56px] rounded-lg border-2 px-2 py-2 text-center text-sm font-bold leading-tight transition-colors',
              value === id ? 'border-forest bg-forest text-on-forest' : 'border-line bg-surface hover:border-forest/60',
            )}
          >
            {t(`farmer.inputs.harvest.${id}`)}
          </button>
        ))}
      </div>
    </section>
  );
}

export function PlanNotes({ notes, spraysUsed }) {
  const { t } = useTranslation();
  if (!notes?.length) return null;
  return (
    <section className="rounded-xl border border-info/40 bg-info/5 p-4" aria-labelledby="plan-notes-h">
      <h2 id="plan-notes-h" className="flex items-center gap-2 font-sans text-base font-bold">
        <Info className="h-5 w-5 shrink-0 text-info" aria-hidden="true" />
        {t('farmer.inputs.notesTitle')}
      </h2>
      {spraysUsed ? <p className="mt-0.5 text-sm text-ink-muted">{t('farmer.inputs.spraysUsed', { count: spraysUsed })}</p> : null}
      <ul className="mt-2 space-y-2">
        {notes.map((n) => (
          <li key={n} className="flex gap-2">
            <span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-info" aria-hidden="true" />
            <span>{n}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

const GOOD = new Set(['use_it']);
const IDENTITY_TONE = {
  matched: 'border-success/50 bg-success/5',
  strength_differs: 'border-warn/60 bg-warn/10',
  not_listed: 'border-warn/60 bg-warn/10',
  unreadable: 'border-line bg-surface-2',
  banned: 'border-danger bg-danger/10',
  restricted: 'border-danger bg-danger/10',
};

function IdentityResult({ result, onUse }) {
  const { t } = useTranslation();
  const bad = result.status === 'banned' || result.status === 'restricted';
  const Icon = bad ? Ban : result.status === 'matched' ? CheckCircle2 : AlertTriangle;
  const found = result.actives.map((a, i) => (result.strengths[i] ? `${a} ${result.strengths[i]}%` : a)).join(' + ');
  return (
    <div className={cx('rounded-lg border-2 p-3', IDENTITY_TONE[result.status])} role={bad ? 'alert' : 'status'}>
      <p className={cx('flex items-start gap-2 font-bold', bad && 'text-danger')}>
        <Icon className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" />
        <span>{result.message}</span>
      </p>
      {found ? <p className="mt-1 text-sm text-ink-muted">{t('farmer.inputs.found', { what: found })}</p> : null}
      {result.chemicalId && (result.status === 'matched' || result.status === 'strength_differs') ? (
        <Button className="mt-3" fullWidth icon={CheckCircle2} onClick={() => onUse(result.chemicalId)}>
          {t('farmer.inputs.useThis')}
        </Button>
      ) : null}
    </div>
  );
}

/**
 * "Have a pesticide at home?" The pack is read for its active ingredient (never the brand), or picked from the
 * list. The engine then says whether it fits this problem, crop, picking date and spray history.
 */
export function OwnProductCheck({ cropId, check, onUse, onClear, busy }) {
  const { t } = useTranslation();
  const services = useServices();
  const toMessage = useErrorMessage();
  const products = useServiceQuery((s) => s.advisory.listProducts(), []);
  const [open, setOpen] = useState(false);
  const [label, setLabel] = useState(null);
  const [result, setResult] = useState(null);
  const [reading, setReading] = useState(false);
  const [error, setError] = useState(null);
  if (!products.data?.length) return null; // the demo engine has no product list

  const read = async (ref) => {
    setLabel(ref);
    setResult(null);
    setError(null);
    if (!ref) return;
    setReading(true);
    try {
      setResult(await services.advisory.identifyProduct({ uploadId: ref.id, cropId }));
    } catch (e) {
      setError(toMessage(toAppError(e))?.title ?? '');
    } finally {
      setReading(false);
    }
  };
  const use = (id) => {
    setOpen(false);
    setLabel(null);
    setResult(null);
    onUse(id);
  };

  const tone = check ? (GOOD.has(check.status) ? 'border-success/50 bg-success/5' : 'border-warn/60 bg-warn/10') : 'border-line bg-surface';
  return (
    <section className={cx('rounded-xl border p-4 shadow-card dark:shadow-none', tone)} aria-labelledby="own-h" aria-busy={busy}>
      <h2 id="own-h" className="flex items-center gap-2 font-sans text-lg font-bold">
        <Package className="h-5 w-5 shrink-0 text-chem" aria-hidden="true" />
        {check?.name ?? t('farmer.inputs.ownTitle')}
      </h2>
      {check ? (
        <p className="mt-1 flex items-start gap-2 font-semibold">
          {GOOD.has(check.status) ? <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-success" aria-hidden="true" /> : <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-warn" aria-hidden="true" />}
          <span>{check.message}</span>
        </p>
      ) : (
        <p className="text-sm text-ink-muted">{t('farmer.inputs.ownHint')}</p>
      )}
      <div className="mt-3 grid grid-cols-2 gap-2">
        <Button variant="secondary" icon={ScanLine} onClick={() => setOpen(true)} className={cx(!check && 'col-span-2')}>
          {check ? t('farmer.inputs.ownAnother') : t('farmer.inputs.ownCheck')}
        </Button>
        {check ? <Button variant="ghost" icon={X} onClick={onClear}>{t('farmer.inputs.ownClear')}</Button> : null}
      </div>

      <Modal open={open} onClose={() => setOpen(false)} title={t('farmer.inputs.ownTitle')} description={t('farmer.inputs.ownModalText')} variant="sheet">
        <div className="space-y-4">
          <UploadPanel kind="label" value={label} onChange={read} compact title={t('farmer.inputs.labelTitle')} hint={t('farmer.inputs.labelHint')} />
          {reading ? <p className="font-semibold" role="status">{t('farmer.inputs.reading')}</p> : null}
          {error ? <p className="font-semibold text-danger" role="alert">{error}</p> : null}
          {result ? <IdentityResult result={result} onUse={use} /> : null}
          <Field label={t('farmer.inputs.orPick')}>
            <Select value="" onChange={(e) => e.target.value && use(e.target.value)}>
              <option value="">{t('farmer.inputs.pickPlaceholder')}</option>
              {products.data.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </Select>
          </Field>
        </div>
      </Modal>
    </section>
  );
}
