import { useState } from 'react';
import { AlertTriangle, CalendarDays, Eye, FileWarning, Flag, Phone } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { config } from '@/config';
import { useServices } from '@/services';
import { useLang } from '@/hooks/useLang';
import { toast } from '@/store/toastStore';
import { Button, Disclosure, Modal, Textarea } from '@/components/ui';
import { formatDate, formatNumber } from '@/utils/format';
import { cx } from '@/utils/browser';

const DOT = { deficient: 'bg-status-deficient', sufficient: 'bg-status-sufficient', excess: 'bg-status-excess' };

/**
 * Soil in plain words: a coloured dot and one sentence per nutrient.
 * The number is one tap away for farmers who want it.
 */
export function SimpleSoil({ report }) {
  const { t } = useTranslation();
  const lang = useLang();
  const problems = report.values.filter((v) => v.status && v.status !== 'sufficient');
  const ok = report.values.filter((v) => v.status === 'sufficient');
  return (
    <div className="space-y-2">
      {problems.length === 0 ? <p className="rounded-lg bg-success/10 p-3 font-semibold">{t('farmer.soil.allGood')}</p> : null}
      <ul className="space-y-2">
        {[...problems, ...ok].map((v) => (
          <li key={v.key}>
            <details className="group rounded-lg border border-line bg-surface">
              <summary className="flex min-h-[56px] cursor-pointer list-none items-center gap-3 px-3 py-2 [&::-webkit-details-marker]:hidden">
                <span className={cx('h-4 w-4 shrink-0 rounded-full', DOT[v.status] ?? 'bg-line')} aria-hidden="true" />
                <span className="min-w-0 flex-1">
                  <span className="block font-semibold">{t(`soil.nutrient.${v.key}`)} · {t(`soil.status.${v.status ?? 'unknown'}`)}</span>
                  <span className="block text-sm text-ink-muted">{t(`farmer.soil.${v.key}.${v.status ?? 'sufficient'}`)}</span>
                </span>
              </summary>
              <p className="border-t border-line px-3 py-2 text-sm text-ink-muted">
                {t('farmer.soil.yourValue')}: <strong className="tabular text-ink">{v.value === null ? '—' : `${formatNumber(v.value, lang)} ${v.unit}`}</strong>
              </p>
            </details>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Big picture tile used across the farmer app. */
export function BigTile({ icon: Icon, title, hint, onClick, to, tone = 'default', as: As, ...rest }) {
  const cls = cx(
    'flex min-h-[112px] w-full flex-col items-start justify-between gap-2 rounded-xl border-2 p-4 text-left transition-colors',
    tone === 'primary' ? 'border-forest bg-forest text-on-forest hover:bg-forest/90' : 'border-line bg-surface hover:border-forest/60',
  );
  const body = (
    <>
      <Icon className={cx('h-9 w-9', tone === 'primary' ? 'text-ochre' : 'text-forest')} aria-hidden="true" />
      <span>
        <span className="block text-lg font-bold leading-tight">{title}</span>
        {hint ? <span className={cx('block text-sm', tone === 'primary' ? 'text-on-forest/80' : 'text-ink-muted')}>{hint}</span> : null}
      </span>
    </>
  );
  if (As) return <As to={to} className={cls} {...rest}>{body}</As>;
  return (
    <button type="button" onClick={onClick} className={cls} {...rest}>
      {body}
    </button>
  );
}

/** "Report wrong translation" – sends the screen and a note to the service. */
export function ReportTranslation({ screen }) {
  const { t } = useTranslation();
  const lang = useLang();
  const services = useServices();
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  // Reports need a server to land on; production has none yet, so the button would be a dead end.
  if (lang === 'en' || !config.flags.serverFeedback) return null;
  const send = async () => {
    setBusy(true);
    try {
      await services.chat.reportTranslation({ lang, screen, note });
      toast.success(t('farmer.report.thanks'));
      setOpen(false);
      setNote('');
    } catch {
      toast.error(t('errors.UNKNOWN.title'));
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <Button variant="ghost" size="sm" icon={Flag} onClick={() => setOpen(true)} className="no-print">
        {t('farmer.report.button')}
      </Button>
      <Modal
        open={open}
        onClose={() => setOpen(false)}
        title={t('farmer.report.title')}
        description={t('farmer.report.text')}
        size="sm"
        footer={
          <>
            <Button variant="secondary" onClick={() => setOpen(false)}>{t('common.cancel')}</Button>
            <Button onClick={send} loading={busy} disabled={!note.trim()}>{t('farmer.report.send')}</Button>
          </>
        }
      >
        <label htmlFor="tr-note" className="sr-only">{t('farmer.report.title')}</label>
        <Textarea id="tr-note" value={note} onChange={(e) => setNote(e.target.value)} placeholder={t('farmer.report.placeholder')} />
      </Modal>
    </>
  );
}

const URGENCY_TONE = {
  high: 'bg-danger/10 text-danger',
  medium: 'bg-warn/15 text-warn',
  low: 'bg-surface-2 text-ink',
  none: 'bg-success/10 text-success',
};

/** "Act today / this week / keep watching" – one chip, colour and words, never colour alone. */
export function UrgencyChip({ urgency }) {
  const { t } = useTranslation();
  if (!urgency) return null;
  return (
    <p className={cx('inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-sm font-bold', URGENCY_TONE[urgency])}>
      <CalendarDays className="h-4 w-4" aria-hidden="true" />
      {t(`farmer.answer.urgency.${urgency}`)}
    </p>
  );
}

const SPREADS = ['few', 'some', 'most'];

/** The one question the photo cannot answer: how much of the field has it. The advice changes with it. */
export function SpreadChooser({ value, onChange, busy }) {
  const { t } = useTranslation();
  return (
    <section className="rounded-xl border-2 border-line bg-surface p-4" aria-labelledby="spread-h">
      <h2 id="spread-h" className="text-lg font-bold">{t('farmer.answer.spreadTitle')}</h2>
      <p className="text-sm text-ink-muted">{t('farmer.answer.spreadHint')}</p>
      <div className="mt-3 grid gap-2 sm:grid-cols-3" role="radiogroup" aria-labelledby="spread-h" aria-busy={busy}>
        {SPREADS.map((id) => (
          <button
            key={id}
            type="button"
            role="radio"
            aria-checked={value === id}
            onClick={() => onChange(value === id ? null : id)}
            className={cx(
              'min-h-[56px] rounded-lg border-2 px-3 py-2 text-left text-base font-semibold transition-colors',
              value === id ? 'border-forest bg-forest text-on-forest' : 'border-line bg-surface hover:border-forest/60',
            )}
          >
            {t(`farmer.answer.spread.${id}`)}
          </button>
        ))}
      </div>
    </section>
  );
}

/** The day-by-day plan: what to do today, what to check, when to spray again, when to look again. */
export function NextSteps({ steps }) {
  const { t } = useTranslation();
  if (!steps?.length) return null;
  return (
    <section aria-labelledby="steps-h">
      <h2 id="steps-h" className="mb-2 text-2xl font-semibold">{t('farmer.answer.nextSteps')}</h2>
      <ol className="space-y-3">
        {steps.map((s, i) => (
          <li key={`${s.dayOffset}-${i}`} className="flex gap-3 rounded-xl border-2 border-line bg-surface p-3">
            <span className="grid min-h-[56px] w-16 shrink-0 place-items-center rounded-lg bg-forest px-1 text-center text-sm font-bold leading-tight text-on-forest">
              {s.dayOffset === 0 ? t('farmer.answer.stepToday') : t('farmer.answer.stepDay', { count: s.dayOffset })}
            </span>
            <div className="min-w-0">
              <p className="text-lg font-bold leading-snug">{s.title}</p>
              <p className="mt-0.5 text-base">{s.detail}</p>
            </div>
          </li>
        ))}
      </ol>
    </section>
  );
}

/** "Keep an eye out for" and "Call an expert if", side by side on a wide screen. */
export function WatchAndCall({ watchFor, callExpertIf }) {
  const { t } = useTranslation();
  if (!watchFor?.length && !callExpertIf?.length) return null;
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      {watchFor?.length ? (
        <section className="rounded-xl border-2 border-line bg-surface p-4" aria-labelledby="watch-h">
          <h2 id="watch-h" className="mb-2 flex items-center gap-2 text-lg font-bold">
            <Eye className="h-5 w-5 text-forest" aria-hidden="true" /> {t('farmer.answer.watchFor')}
          </h2>
          <ul className="list-disc space-y-1 pl-5">{watchFor.map((w) => <li key={w}>{w}</li>)}</ul>
        </section>
      ) : null}
      {callExpertIf?.length ? (
        <section className="rounded-xl border-2 border-warn/60 bg-warn/5 p-4" aria-labelledby="call-h">
          <h2 id="call-h" className="mb-2 flex items-center gap-2 text-lg font-bold">
            <Phone className="h-5 w-5 text-warn" aria-hidden="true" /> {t('farmer.answer.callIf')}
          </h2>
          <ul className="list-disc space-y-1 pl-5">{callExpertIf.map((w) => <li key={w}>{w}</li>)}</ul>
          <Button className="mt-3" variant="secondary" icon={Phone} href="tel:18001801551">{t('diagnosis.callKcc')}</Button>
        </section>
      ) : null}
    </div>
  );
}

/** Says plainly how far the advice has been checked, and by whom. Shown on every advice screen. */
export function KnowledgeBanner({ knowledge, machineTranslated }) {
  const { t } = useTranslation();
  if (!knowledge && !machineTranslated) return null;
  const draft = knowledge?.status !== 'reviewed';
  return (
    <div className="space-y-2">
      {knowledge && draft ? (
        <p className="flex items-start gap-2 rounded-lg border border-warn/50 bg-warn/10 p-3 text-sm" role="note">
          <FileWarning className="mt-0.5 h-4 w-4 shrink-0 text-warn" aria-hidden="true" />
          {t('farmer.answer.draftBanner')}
        </p>
      ) : null}
      {machineTranslated ? (
        <p className="flex items-start gap-2 rounded-lg bg-surface-2 p-3 text-sm" role="note">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-ink-muted" aria-hidden="true" />
          {t('farmer.answer.translatedNote')}
        </p>
      ) : null}
    </div>
  );
}

/** Where a reviewer, or a curious farmer, can check the advice. Collapsed by default. */
export function KnowledgeSources({ knowledge, howItSpreads }) {
  const { t } = useTranslation();
  const lang = useLang();
  if (!knowledge?.sources?.length && !howItSpreads) return null;
  return (
    <div className="space-y-3">
      {howItSpreads ? (
        <div>
          <h3 className="font-semibold">{t('farmer.answer.howItSpreads')}</h3>
          <p className="text-ink-muted">{howItSpreads}</p>
        </div>
      ) : null}
      {knowledge?.sources?.length ? (
        <Disclosure summary={t('farmer.answer.sources')}>
          <ul className="list-disc space-y-1 pl-5 text-sm">
            {knowledge.sources.map((src) => <li key={src.title}><strong>{src.org}</strong>: {src.title}</li>)}
          </ul>
          {knowledge.status === 'reviewed' && knowledge.reviewedBy ? (
            <p className="mt-2 text-sm text-ink-muted">{knowledge.reviewedBy}{knowledge.reviewedOn ? ` · ${formatDate(knowledge.reviewedOn, lang)}` : ''}</p>
          ) : null}
        </Disclosure>
      ) : null}
    </div>
  );
}
