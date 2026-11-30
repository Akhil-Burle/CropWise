import { useState } from 'react';
import { AlertTriangle, CalendarDays, ChevronDown, Eye, FileWarning, Flag, Phone } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { config } from '@/config';
import { useServices } from '@/services';
import { useLang } from '@/hooks/useLang';
import { toast } from '@/store/toastStore';
import { Button, Disclosure, Modal, Textarea } from '@/components/ui';
import { formatDate, formatNumber } from '@/utils/format';
import { cx } from '@/utils/browser';

/**
 * One collapsed section of the answer screen: a big tap target with an icon, a title and a small badge (a count or a
 * word), closed until the farmer opens it. Everything the first screen does not need lives in these.
 */
export function Fold({ title, icon: Icon, badge, children, defaultOpen = false, tone = 'default' }) {
  return (
    <details open={defaultOpen} className={cx('group overflow-hidden rounded-xl border bg-surface shadow-card dark:shadow-none', tone === 'warn' ? 'border-warn/50' : 'border-line')}>
      <summary className="flex min-h-[60px] cursor-pointer list-none items-center gap-3 px-4 py-3 [&::-webkit-details-marker]:hidden">
        {Icon ? <Icon className={cx('h-6 w-6 shrink-0', tone === 'warn' ? 'text-warn' : 'text-forest')} aria-hidden="true" /> : null}
        <span className="min-w-0 flex-1 text-lg font-bold leading-snug">{title}</span>
        {badge ? <span className="shrink-0 rounded-full bg-surface-2 px-2.5 py-0.5 text-sm font-bold tabular">{badge}</span> : null}
        <ChevronDown className="h-5 w-5 shrink-0 text-ink-muted transition-transform group-open:rotate-180" aria-hidden="true" />
      </summary>
      <div className="space-y-4 border-t border-line p-4">{children}</div>
    </details>
  );
}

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
    'flex h-full min-h-[120px] w-full flex-col items-start justify-between gap-3 rounded-xl border p-4 text-left transition-colors',
    tone === 'primary' ? 'border-forest bg-forest text-on-forest shadow-card hover:bg-forest/90' : 'border-line bg-surface shadow-card hover:border-forest/60 dark:shadow-none',
  );
  const body = (
    <>
      <Icon className={cx('h-9 w-9', tone === 'primary' ? 'text-ochre' : 'text-forest')} aria-hidden="true" />
      <span>
        <span className="block text-lg font-bold leading-tight">{title}</span>
        {hint ? <span className={cx('mt-0.5 block text-sm leading-snug', tone === 'primary' ? 'text-on-forest/80' : 'text-ink-muted')}>{hint}</span> : null}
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
    <section className="rounded-xl border border-line bg-surface p-4 shadow-card dark:shadow-none" aria-labelledby="spread-h">
      <h2 id="spread-h" className="font-sans text-lg font-bold">{t('farmer.answer.spreadTitle')}</h2>
      <p className="text-sm text-ink-muted">{t('farmer.answer.spreadHint')}</p>
      <div className="mt-3 grid grid-cols-3 gap-2" role="radiogroup" aria-labelledby="spread-h" aria-busy={busy}>
        {SPREADS.map((id) => (
          <button
            key={id}
            type="button"
            role="radio"
            aria-checked={value === id}
            onClick={() => onChange(value === id ? null : id)}
            className={cx(
              'min-h-[64px] rounded-lg border-2 px-2 py-2 text-center text-sm font-bold leading-tight transition-colors',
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
export function NextSteps({ steps, bare = false }) {
  const { t } = useTranslation();
  if (!steps?.length) return null;
  return (
    <section className={bare ? undefined : 'rounded-xl border border-line bg-surface p-4 shadow-card dark:shadow-none'} aria-labelledby="steps-h">
      <h2 id="steps-h" className={bare ? 'sr-only' : 'mb-4 font-sans text-xl font-bold'}>{t('farmer.answer.nextSteps')}</h2>
      <ol>
        {steps.map((s, i) => (
          <li key={`${s.dayOffset}-${i}`} className="relative flex gap-3 pb-5 last:pb-0">
            {i < steps.length - 1 ? <span className="absolute bottom-0 left-[11px] top-7 w-0.5 bg-line" aria-hidden="true" /> : null}
            <span
              className={cx('relative mt-0.5 h-6 w-6 shrink-0 rounded-full border-[3px]', s.dayOffset === 0 ? 'border-forest bg-forest' : 'border-forest/60 bg-surface')}
              aria-hidden="true"
            />
            <div className="min-w-0">
              <p className={cx('inline-block rounded-full px-2.5 py-0.5 text-sm font-bold', s.dayOffset === 0 ? 'bg-forest text-on-forest' : 'bg-forest/10 text-forest')}>
                {s.dayOffset === 0 ? t('farmer.answer.stepToday') : t('farmer.answer.stepDay', { count: s.dayOffset })}
              </p>
              <p className="mt-1 font-bold leading-snug">{s.title}</p>
              <p className="mt-0.5 text-ink-muted">{s.detail}</p>
            </div>
          </li>
        ))}
      </ol>
    </section>
  );
}

/** "Keep an eye out for" and "Call an expert if", side by side on a wide screen. */
export function WatchAndCall({ watchFor, callExpertIf, showCall = true }) {
  const { t } = useTranslation();
  if (!watchFor?.length && !callExpertIf?.length) return null;
  return (
    <div className="grid gap-3">
      {watchFor?.length ? (
        <section className="rounded-xl border border-line bg-surface p-4 shadow-card dark:shadow-none" aria-labelledby="watch-h">
          <h2 id="watch-h" className="mb-2 flex items-center gap-2 font-sans text-lg font-bold">
            <Eye className="h-5 w-5 text-forest" aria-hidden="true" /> {t('farmer.answer.watchFor')}
          </h2>
          <ul className="list-disc space-y-1 pl-5">{watchFor.map((w) => <li key={w}>{w}</li>)}</ul>
        </section>
      ) : null}
      {callExpertIf?.length ? (
        <section className="rounded-xl border border-warn/50 bg-warn/5 p-4" aria-labelledby="call-h">
          <h2 id="call-h" className="mb-2 flex items-center gap-2 font-sans text-lg font-bold">
            <Phone className="h-5 w-5 text-warn" aria-hidden="true" /> {t('farmer.answer.callIf')}
          </h2>
          <ul className="list-disc space-y-1 pl-5">{callExpertIf.map((w) => <li key={w}>{w}</li>)}</ul>
          {showCall ? <Button className="mt-3" variant="secondary" fullWidth icon={Phone} href="tel:18001801551">{t('diagnosis.callKcc')}</Button> : null}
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
