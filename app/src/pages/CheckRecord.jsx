import { useState } from 'react';
import { BadgeCheck, ShieldAlert } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';
import { toAppError, useServices } from '@/services';
import { useErrorMessage } from '@/hooks/useErrorMessage';
import { Button, Textarea } from '@/components/ui';
import Logo from '@/components/features/brand/Logo';

/**
 * Public page: paste the text of a CropWise spray record (read from its QR code with any phone camera) and see whether it is
 * exactly as this server issued it. No sign-in, nothing is stored. It says nothing about whether the farmer sprayed what
 * the record says: the record is self-reported, and the page says so.
 */
export default function CheckRecord() {
  const { t } = useTranslation();
  const services = useServices();
  const toMessage = useErrorMessage();
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);

  const check = async () => {
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      setResult(await services.advisory.verifyPassport(text));
    } catch (e) {
      setError(toMessage(toAppError(e))?.title ?? t('errors.UNKNOWN.title'));
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="min-h-screen bg-bg paper-grain px-4 py-8">
      <div className="mx-auto max-w-xl space-y-5">
        <Link to="/" aria-label="CropWise"><Logo /></Link>
        <div>
          <h1 className="text-[1.9rem] font-semibold leading-tight">{t('checkRecord.title')}</h1>
          <p className="mt-1 text-lg text-ink-muted">{t('checkRecord.lead')}</p>
        </div>
        <label htmlFor="record-text" className="sr-only">{t('checkRecord.title')}</label>
        <Textarea id="record-text" value={text} onChange={(e) => { setText(e.target.value); setResult(null); }} placeholder={t('checkRecord.placeholder')} className="min-h-[200px] font-mono text-sm" />
        <Button size="lg" fullWidth icon={BadgeCheck} onClick={check} loading={busy} disabled={text.trim().length < 10}>{t('checkRecord.check')}</Button>
        {error ? <p className="font-semibold text-danger" role="alert">{error}</p> : null}
        {result ? (
          result.valid ? (
            <section className="space-y-3 rounded-xl border-2 border-success bg-success/10 p-4" role="status">
              <p className="flex items-start gap-2 text-lg font-bold"><BadgeCheck className="mt-0.5 h-6 w-6 shrink-0 text-success" aria-hidden="true" />{t('checkRecord.valid')}</p>
              <pre className="whitespace-pre-wrap rounded-lg bg-surface p-3 font-mono text-sm">{result.lines.join('\n')}</pre>
              <p className="text-sm text-ink-muted">{t('checkRecord.selfReported')}</p>
            </section>
          ) : (
            <section className="rounded-xl border-2 border-danger bg-danger/10 p-4" role="alert">
              <p className="flex items-start gap-2 text-lg font-bold"><ShieldAlert className="mt-0.5 h-6 w-6 shrink-0 text-danger" aria-hidden="true" />{t(`checkRecord.invalid.${result.reason ?? 'changed'}`)}</p>
            </section>
          )
        ) : null}
      </div>
    </main>
  );
}
