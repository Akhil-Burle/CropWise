import { useEffect } from 'react';
import { CheckCircle2, CloudRain, ScanLine, ShieldAlert } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { useServiceQuery } from '@/hooks/useServiceQuery';
import { useLang } from '@/hooks/useLang';
import { platform } from '@/platform';
import { Button, Disclosure } from '@/components/ui';
import { formatDate, formatNumber } from '@/utils/format';
import { cx } from '@/utils/browser';

/**
 * "Disease risk this week": a warning before the disease shows up. The phone fetches the farm's hourly weather (the last two
 * days and the next few), the backend applies a published forecasting rule for the crop (backend/cropwise_api/advisory/risk.py,
 * rules in data/disease_risk.json) and says none, moderate or high. Hidden when there is no live weather or no server.
 */

const DO_COUNT = { late_blight: 4, apple_scab: 3, grape_downy_mildew: 3, wet_weather: 3 };

/** Today's date in the phone's local time, as yyyy-mm-dd. */
const today = () => new Date(Date.now() - new Date().getTimezoneOffset() * 60_000).toISOString().slice(0, 10);

export function useDiseaseRisk(farm) {
  const cropId = farm?.cropIds?.[0] ?? null;
  return useServiceQuery(
    async (s) => {
      const weather = await s.weather.getHourly(farm.id);
      return s.advisory.getRisk({ cropId, weather });
    },
    [farm?.id, cropId, today()],
    { enabled: Boolean(farm && cropId) },
  );
}

/** One plain sentence with the numbers behind the answer, in the farmer's language. */
export function riskFacts(t, lang, risk) {
  const f = risk.facts ?? {};
  const list = (xs) => (Array.isArray(xs) ? xs.map((x) => formatNumber(x, lang)).join(', ') : '');
  switch (risk.ruleId) {
    case 'late_blight':
      return t('farmer.risk.facts.wetDays', { days: f.days, hours: list(f.wetHours), temp: formatNumber(f.minTempC, lang) });
    case 'apple_scab':
      return t('farmer.risk.facts.wetSpell', { hours: formatNumber(f.spellHours, lang), temp: formatNumber(f.meanTempC, lang), needed: formatNumber(f.neededHours, lang) });
    case 'grape_downy_mildew':
      return t('farmer.risk.facts.rain', { days: f.days, rain: list(f.rainMm), temp: formatNumber(f.meanTempC, lang) });
    default:
      return t('farmer.risk.facts.humid', { days: f.days, hours: formatNumber(f.neededHours, lang) });
  }
}

export default function RiskCard({ farm, cropName: name0 }) {
  const { t } = useTranslation();
  const lang = useLang();
  const cropName = name0 ? name0.toLocaleLowerCase(lang) : null; // "your potato", not "your Potato"
  const q = useDiseaseRisk(farm);
  const risk = q.data;

  // A reminder for tomorrow morning when the risk is high now or coming, once per day. Best effort; web does nothing.
  useEffect(() => {
    if (!risk || risk.level !== 'high' || risk.phase === 'recent') return;
    const key = `cw-risk-notified:${farm.id}:${today()}`;
    try {
      if (localStorage.getItem(key)) return;
      localStorage.setItem(key, '1');
    } catch {
      /* no storage: at worst the reminder repeats */
    }
    const at = new Date();
    at.setDate(at.getDate() + 1);
    at.setHours(7, 0, 0, 0);
    platform.notifications
      .schedule({
        id: 70_000_000 + (Math.floor(Date.now() / 86_400_000) % 1_000_000),
        title: t('farmer.risk.notifyTitle'),
        body: t('farmer.risk.notifyBody', { disease: t(`farmer.risk.rule.${risk.ruleId}.name`), crop: cropName ?? '' }),
        at,
      })
      .catch(() => undefined);
  }, [risk, farm?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!risk) return null;
  const name = t(`farmer.risk.rule.${risk.ruleId}.name`);

  if (risk.level === 'none') {
    return (
      <p className="flex items-center gap-2 rounded-xl border border-success/30 bg-success/5 px-4 py-3 text-sm font-semibold" role="status">
        <CheckCircle2 className="h-5 w-5 shrink-0 text-success" aria-hidden="true" />
        {t('farmer.risk.none', { crop: cropName ?? '', disease: name })}
      </p>
    );
  }

  const high = risk.level === 'high';
  const from = risk.fromDate ? formatDate(risk.fromDate, lang, { day: 'numeric', month: 'short', year: undefined }) : '';
  const to = risk.toDate ? formatDate(risk.toDate, lang, { day: 'numeric', month: 'short', year: undefined }) : '';
  return (
    <section className={cx('rounded-xl border-2 p-4', high ? 'border-danger bg-danger/10' : 'border-warn bg-warn/10')} aria-labelledby="risk-h" role="status">
      <div className="flex items-start gap-3">
        <span className={cx('grid h-12 w-12 shrink-0 place-items-center rounded-full text-white dark:text-forest-deep', high ? 'bg-danger' : 'bg-warn')} aria-hidden="true">
          <ShieldAlert className="h-7 w-7" />
        </span>
        <div className="min-w-0">
          <h2 id="risk-h" className="font-sans text-lg font-bold leading-snug">
            {t(high ? 'farmer.risk.high' : 'farmer.risk.moderate', { disease: name, crop: cropName ?? '' })}
          </h2>
          <p className="font-semibold">{t(`farmer.risk.when.${risk.phase}`, { from, to })}</p>
        </div>
      </div>
      <p className="mt-3 flex gap-2 text-sm"><CloudRain className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />{riskFacts(t, lang, risk)}</p>
      <ul className="mt-3 list-disc space-y-1.5 pl-5 text-lg">
        {Array.from({ length: Math.min(2, DO_COUNT[risk.ruleId]) }, (_, i) => <li key={i}>{t(`farmer.risk.rule.${risk.ruleId}.do${i + 1}`)}</li>)}
      </ul>
      <div className="mt-4 grid gap-2">
        {risk.canDiagnose ? <Button size="lg" icon={ScanLine} to="/app/check" fullWidth>{t('farmer.risk.check')}</Button> : <Button size="lg" variant="secondary" to="/app/help" fullWidth>{t('farmer.risk.askExpert')}</Button>}
      </div>
      <Disclosure summary={t('farmer.risk.why')} className="mt-3">
        {DO_COUNT[risk.ruleId] > 2 ? (
          <ul className="mb-3 list-disc space-y-1.5 pl-5">
            {Array.from({ length: DO_COUNT[risk.ruleId] - 2 }, (_, i) => <li key={i}>{t(`farmer.risk.rule.${risk.ruleId}.do${i + 3}`)}</li>)}
          </ul>
        ) : null}
        <p className="text-sm">{t(`farmer.risk.basis.${risk.basis}`)}</p>
        <p className="mt-2 text-xs text-ink-muted">{risk.citation}</p>
      </Disclosure>
    </section>
  );
}
