import { useState } from 'react';
import { BadgeCheck, Clock, Copy, FlaskConical, Leaf, Printer, QrCode, Share2, ShieldCheck, ShieldQuestion } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';
import { useServiceQuery } from '@/hooks/useServiceQuery';
import { useLang } from '@/hooks/useLang';
import { useAuthStore } from '@/store/authStore';
import { usePrefs } from '@/store/prefsStore';
import { toast } from '@/store/toastStore';
import { Button, EmptyState, ErrorState, SkeletonCards } from '@/components/ui';
import FarmPicker, { useActiveFarm } from '@/components/features/common/FarmPicker';
import { formatDate } from '@/utils/format';
import { cx, whatsappShareUrl } from '@/utils/browser';

const STATUS = {
  wait: { tone: 'border-danger bg-danger/10', icon: Clock, iconTone: 'bg-danger' },
  safe: { tone: 'border-success bg-success/10', icon: ShieldCheck, iconTone: 'bg-success' },
  no_chemical: { tone: 'border-success bg-success/10', icon: Leaf, iconTone: 'bg-success' },
  unknown: { tone: 'border-warn bg-warn/10', icon: ShieldQuestion, iconTone: 'bg-warn' },
};

/**
 * "Spray passport": the farm's spray record, the safe-to-harvest day, and a QR code that holds the whole record as plain text
 * with a check code. A buyer, mandi agent or organic certifier can read it with any phone camera and check it on
 * /check-record. It is the farmer's own record: the check code shows only that it was not changed after it was issued.
 * Made by the backend (passport.py) from the sprays marked done on this phone.
 */
export default function FarmerPassport() {
  const { t } = useTranslation();
  const lang = useLang();
  const user = useAuthStore((s) => s.user);
  const areaUnit = usePrefs((s) => s.areaUnit);
  const farms = useServiceQuery((s) => s.farms.list({ pageSize: 50 }), []);
  const { farm, setFarmId } = useActiveFarm(farms.data?.items);
  const done = useServiceQuery((s) => s.treatments.list({ lang, farmId: farm.id, status: 'done', pageSize: 50, sort: 'date_desc' }), [farm?.id, lang], { enabled: Boolean(farm) });
  const [copied, setCopied] = useState(false);

  const sprays = (done.data?.items ?? []).map((tr) => ({ product: tr.product || tr.title, chemicalId: tr.chemicalId, type: tr.type, doneOn: tr.doneDate, phiDays: tr.phiDays }));
  const key = JSON.stringify(sprays);
  const passport = useServiceQuery(
    (s) =>
      s.advisory.issuePassport({
        farmerName: user?.name ?? '',
        place: [farm.village, farm.district, farm.state].filter(Boolean).join(', '),
        cropId: farm.cropIds[0],
        area: farm.area,
        areaUnit: farm.areaUnit ?? areaUnit,
        sprays,
      }),
    [farm?.id, key],
    { enabled: Boolean(farm?.cropIds?.length && done.data && user) },
  );

  if (farms.loading) return <SkeletonCards count={2} cardClassName="h-40" />;
  if (farms.error) return <ErrorState error={farms.error} onRetry={farms.reload} />;
  if (!farm) return <EmptyState icon={QrCode} title={t('farmer.home.noFarm')} description={t('farmer.home.noFarmText')} action={<Button to="/app/farms">{t('farms.add')}</Button>} />;

  const p = passport.data;
  const st = p ? STATUS[p.status] : null;
  const date = (iso) => formatDate(iso, lang, { day: 'numeric', month: 'short', year: 'numeric' });
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(p.text);
      setCopied(true);
      toast.success(t('farmer.passport.copied'));
    } catch {
      toast.error(t('errors.UNKNOWN.title'));
    }
  };

  return (
    <div className="mx-auto max-w-2xl space-y-5">
      <div className="no-print">
        <h1 className="text-[1.9rem] font-semibold leading-tight">{t('farmer.passport.title')}</h1>
        <p className="mt-1 text-lg text-ink-muted">{t('farmer.passport.lead')}</p>
      </div>
      <div className="no-print">{farms.data.items.length > 1 ? <FarmPicker farms={farms.data.items} value={farm.id} onChange={setFarmId} /> : null}</div>

      {passport.error ? (
        <ErrorState error={passport.error} onRetry={passport.reload} />
      ) : !p ? (
        <SkeletonCards count={2} cardClassName="h-40" />
      ) : (
        <>
          <section className={cx('rounded-xl border-2 p-4', st.tone)} role="status" aria-live="polite">
            <div className="flex items-center gap-3">
              <span className={cx('grid h-14 w-14 shrink-0 place-items-center rounded-full text-white dark:text-forest-deep', st.iconTone)} aria-hidden="true">
                <st.icon className="h-8 w-8" />
              </span>
              <div className="min-w-0">
                <p className="text-sm font-semibold text-ink-muted">{p.cropName} · {farm.name}</p>
                <h2 className="font-sans text-xl font-bold leading-snug">{t(`farmer.passport.status.${p.status}`)}</h2>
                {p.status === 'wait' ? <p className="font-semibold">{t('farmer.passport.safeFrom', { date: date(p.safeFrom) })} · {t('farmer.passport.daysToGo', { count: p.daysToSafe })}</p> : null}
                {p.status === 'safe' && p.lastChemicalDaysAgo !== null ? <p className="font-semibold">{t('farmer.passport.lastChemical', { count: p.lastChemicalDaysAgo })}</p> : null}
              </div>
            </div>
          </section>

          <section aria-labelledby="pp-sprays">
            <h2 id="pp-sprays" className="mb-2 font-sans text-xl font-bold">{t('farmer.passport.sprays')}</h2>
            {p.sprays.length ? (
              <ul className="space-y-2">
                {p.sprays.map((s) => (
                  <li key={`${s.date}-${s.product}`} className="flex items-center gap-3 rounded-xl border border-line bg-surface p-3">
                    <span className={cx('grid h-10 w-10 shrink-0 place-items-center rounded-lg', s.type === 'chemical' ? 'bg-chem-soft text-chem' : 'bg-organic-soft text-organic')} aria-hidden="true">
                      {s.type === 'chemical' ? <FlaskConical className="h-5 w-5" /> : <Leaf className="h-5 w-5" />}
                    </span>
                    <div className="min-w-0">
                      <p className="font-bold leading-snug">{s.product}</p>
                      <p className="text-sm text-ink-muted">
                        {date(s.date)}
                        {s.type === 'chemical' && s.safeFrom ? ` · ${t('farmer.passport.safeOn', { date: date(s.safeFrom) })}` : ''}
                        {s.type === 'chemical' && !s.safeFrom ? ` · ${t('farmer.passport.noWait')}` : ''}
                      </p>
                    </div>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="rounded-xl bg-surface-2 p-4">{t('farmer.passport.none')}</p>
            )}
            <p className="no-print mt-2 text-sm text-ink-muted">{t('farmer.passport.addHint')} <Link to="/app/tracker" className="font-semibold text-forest underline">{t('farmer.tiles.sprays')}</Link></p>
          </section>

          <section className="rounded-xl border border-line bg-surface p-4 text-center shadow-card dark:shadow-none" aria-labelledby="pp-qr">
            <h2 id="pp-qr" className="flex items-center justify-center gap-2 font-sans text-lg font-bold"><QrCode className="h-5 w-5 text-forest" aria-hidden="true" />{t('farmer.passport.qrTitle')}</h2>
            <p className="mx-auto max-w-sm text-sm text-ink-muted">{t('farmer.passport.qrHint')}</p>
            <img src={p.qr} alt={t('farmer.passport.qrAlt')} className="mx-auto my-3 h-56 w-56 rounded-lg bg-white p-2" />
            <p className="font-mono text-lg font-bold tracking-wider" aria-label={t('farmer.passport.code')}>{p.code}</p>
            <p className="mt-1 flex items-center justify-center gap-1.5 text-sm font-semibold text-success"><BadgeCheck className="h-4 w-4" aria-hidden="true" />{t('farmer.passport.checked')}</p>
          </section>

          <div className="no-print grid gap-2">
            <Button size="lg" icon={Share2} href={whatsappShareUrl(p.text)} target="_blank" rel="noopener noreferrer">{t('advisory.whatsapp')}</Button>
            <div className="grid grid-cols-2 gap-2">
              <Button variant="secondary" size="lg" icon={Printer} onClick={() => window.print()}>{t('farmer.passport.print')}</Button>
              <Button variant="secondary" size="lg" icon={Copy} onClick={copy}>{copied ? t('farmer.passport.copiedShort') : t('farmer.passport.copy')}</Button>
            </div>
          </div>

          <pre className="print-only whitespace-pre-wrap rounded-lg border border-line p-3 font-mono text-sm">{p.text}</pre>

          <p className="rounded-lg bg-surface-2 p-3 text-sm text-ink-muted">{t('farmer.passport.honest')}</p>
          <p className="no-print text-sm"><Link to="/check-record" className="font-semibold text-forest underline">{t('farmer.passport.checkLink')}</Link></p>
        </>
      )}
    </div>
  );
}
