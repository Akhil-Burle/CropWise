import { CloudRain, Droplets, Wind } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { useServiceQuery } from '@/hooks/useServiceQuery';
import { useLang } from '@/hooks/useLang';
import { Skeleton } from '@/components/ui';
import { WEATHER_ICON } from '@/components/features/common/WeatherWidget';
import { cx } from '@/utils/browser';

/**
 * "Can I spray today?" for the farmer home: one coloured answer from the live forecast, then the
 * three numbers behind it. Hidden when the forecast cannot be loaded, so it never blocks the screen.
 */
export default function SprayWeather({ farmId }) {
  const { t } = useTranslation();
  const lang = useLang();
  const q = useServiceQuery((s) => s.weather.getForFarm(farmId, lang), [farmId, lang], { enabled: Boolean(farmId) });
  if (!farmId) return null;
  if (q.loading) return <Skeleton className="h-28 rounded-xl" />;
  const w = q.data;
  if (q.error || !w) return null;
  const Icon = WEATHER_ICON[w.condition];
  return (
    <section
      aria-labelledby="spray-weather-h"
      className={cx('rounded-xl border-2 p-4', w.sprayWindow.ok ? 'border-success/60 bg-success/5' : 'border-warn bg-warn/10')}
    >
      <div className="flex items-start gap-3">
        <Icon className="h-10 w-10 shrink-0 text-clay" aria-hidden="true" />
        <div className="min-w-0 flex-1">
          <h2 id="spray-weather-h" className="text-lg font-bold">{w.sprayWindow.ok ? t('weather.sprayOk') : t('weather.sprayWait')}</h2>
          <p className="text-lg">{w.sprayWindow.message}</p>
        </div>
        <p className="font-display text-3xl font-semibold tabular">{w.tempC}°</p>
      </div>
      <dl className="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-sm text-ink-muted">
        <div className="flex items-center gap-1"><dt><CloudRain className="h-4 w-4" aria-label={t('weather.rain')} /></dt><dd className="tabular">{w.rainChancePct}%</dd></div>
        <div className="flex items-center gap-1"><dt><Wind className="h-4 w-4" aria-label={t('weather.wind')} /></dt><dd className="tabular">{w.windKph} km/h</dd></div>
        <div className="flex items-center gap-1"><dt><Droplets className="h-4 w-4" aria-label={t('weather.humidity')} /></dt><dd className="tabular">{w.humidityPct}%</dd></div>
        <div className="ml-auto text-xs">{w.location}{w.isDemo ? ` · ${t('demo.badge')}` : ` · ${t('weather.source')}`}</div>
      </dl>
    </section>
  );
}
