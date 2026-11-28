import { useMemo, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { ArrowLeft, ArrowRight, Check, Lock, Sprout, UserRound } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { toAppError, useServices } from '@/services';
import { useAuthActions } from '@/hooks/useAuth';
import { useRegions } from '@/hooks/useRegions';
import { useServiceQuery } from '@/hooks/useServiceQuery';
import { useLang } from '@/hooks/useLang';
import { useErrorMessage } from '@/hooks/useErrorMessage';
import { usePrefs } from '@/store/prefsStore';
import { Button, Field, NumberInput, SearchInput, SegmentedControl, Skeleton, TextInput } from '@/components/ui';
import AuthLayout from '@/components/features/auth/AuthLayout';
import PlaceFields from '@/components/features/common/PlaceFields';
import ReadAloudButton from '@/components/features/common/ReadAloudButton';
import { cx } from '@/utils/browser';

/** With more crops than this, a search box appears above the buttons. */
const SEARCH_FROM = 12;

/**
 * Production first run (device mode). Two short steps instead of phone number + OTP:
 *   1. name and place (the place also gives the weather forecast),
 *   2. the main crop and the size of the field, which becomes the first farm.
 * Afterwards the farmer lands on the home screen with "Check my crop" ready to use.
 */
export default function Setup() {
  const { t } = useTranslation();
  const lang = useLang();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const services = useServices();
  const toMessage = useErrorMessage();
  const { createLocalProfile } = useAuthActions();
  const { regions } = useRegions();
  const crops = useServiceQuery((s) => s.farms.listCrops(lang), [lang]);
  const defaultUnit = usePrefs((s) => s.areaUnit);
  const setAreaUnit = usePrefs((s) => s.setAreaUnit);
  const setActiveFarmId = usePrefs((s) => s.setActiveFarmId);
  const [step, setStep] = useState(1);
  const [form, setForm] = useState({ name: '', village: '', state: '', district: '' });
  const [cropId, setCropId] = useState(null);
  const [area, setArea] = useState(1);
  const [unit, setUnit] = useState(defaultUnit);
  const [search, setSearch] = useState('');
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const set = (p) => setForm((f) => ({ ...f, ...p }));
  const fe = error?.fieldErrors ?? {};

  const shown = useMemo(() => {
    const all = crops.data ?? [];
    const q = search.trim().toLowerCase();
    return q ? all.filter((c) => c.name.toLowerCase().includes(q) || c.id.includes(q)) : all;
  }, [crops.data, search]);

  const step1Errors = {
    name: form.name.trim().length < 2,
    state: !form.state,
    district: !form.district.trim(),
  };
  const step1Ok = !Object.values(step1Errors).some(Boolean);

  const next = (e) => {
    e.preventDefault();
    if (!step1Ok) {
      setError({ fieldErrors: Object.fromEntries(Object.entries(step1Errors).filter(([, bad]) => bad).map(([k]) => [k, 'required'])) });
      return;
    }
    setError(null);
    setStep(2);
  };

  const finish = async (e) => {
    e.preventDefault();
    if (!cropId || !(area > 0)) return;
    setBusy(true);
    setError(null);
    try {
      const place = { village: form.village.trim(), state: form.state, district: form.district.trim() };
      await createLocalProfile({ ...place, name: form.name.trim(), lang });
      const farm = await services.farms.create({
        ...place,
        name: t('setup.farmName', { place: place.village || place.district }),
        area,
        areaUnit: unit,
        cropIds: [cropId],
        soilType: null,
      });
      setAreaUnit(unit);
      setActiveFarmId(farm.id);
      navigate(params.get('returnTo') || '/app', { replace: true });
    } catch (err) {
      setError(toAppError(err));
      setBusy(false);
    }
  };

  const spoken = () =>
    step === 1
      ? [t('setup.title'), t('setup.subtitle'), t('setup.nameLabel'), t('farms.state'), t('farms.district')].join('. ')
      : [t('setup.cropQ'), t('setup.cropHint'), t('setup.areaQ')].join('. ');

  return (
    <AuthLayout title={t('setup.title')} subtitle={t('setup.subtitle')}>
      <div className="mb-5 flex items-center justify-between gap-3">
        <p className="flex items-center gap-2 text-sm font-semibold text-ink-muted" aria-live="polite">
          {step === 1 ? <UserRound className="h-5 w-5" aria-hidden="true" /> : <Sprout className="h-5 w-5" aria-hidden="true" />}
          {t('setup.stepOf', { step, total: 2 })} · {step === 1 ? t('setup.step1') : t('setup.step2')}
        </p>
        <ReadAloudButton getText={spoken} size="sm" />
      </div>

      {step === 1 ? (
        <form onSubmit={next} className="space-y-4" noValidate>
          <Field label={t('setup.nameLabel')} error={fe.name ? t('setup.nameRequired') : undefined} required>
            <TextInput value={form.name} onChange={(e) => set({ name: e.target.value })} autoComplete="name" className="text-lg" />
          </Field>
          <PlaceFields regions={regions} state={form.state} district={form.district} onChange={set} errors={fe} />
          <Field label={t('setup.villageLabel')} hint={t('setup.villageHint')}>
            <TextInput value={form.village} onChange={(e) => set({ village: e.target.value })} autoComplete="address-level3" />
          </Field>
          <Button type="submit" size="lg" fullWidth iconRight={ArrowRight}>{t('setup.next')}</Button>
        </form>
      ) : (
        <form onSubmit={finish} className="space-y-5" noValidate>
          <fieldset>
            <legend className="text-xl font-semibold">{t('setup.cropQ')}</legend>
            <p className="mb-3 text-ink-muted">{t('setup.cropHint')}</p>
            {(crops.data?.length ?? 0) > SEARCH_FROM ? (
              <SearchInput value={search} onChange={setSearch} label={t('setup.cropSearch')} placeholder={t('setup.cropSearch')} className="mb-3" />
            ) : null}
            {crops.loading ? (
              <Skeleton className="h-40 rounded-xl" />
            ) : (
              <div className="grid max-h-[360px] grid-cols-2 gap-2 overflow-y-auto pr-1 sm:grid-cols-3" role="radiogroup" aria-label={t('setup.cropQ')}>
                {shown.map((c) => (
                  <button
                    key={c.id}
                    type="button"
                    role="radio"
                    aria-checked={cropId === c.id}
                    onClick={() => setCropId(c.id)}
                    className={cx(
                      'flex min-h-[64px] items-center gap-2 rounded-xl border-2 px-3 text-left text-base font-bold transition-colors',
                      cropId === c.id ? 'border-forest bg-forest text-on-forest' : 'border-line bg-surface hover:border-forest/60',
                    )}
                  >
                    {/* Only the chosen crop gets an icon: the names need the full width on a small phone. */}
                    {cropId === c.id ? <Check className="h-5 w-5 shrink-0" aria-hidden="true" /> : null}
                    <span className="min-w-0 hyphens-auto" lang={lang}>{c.name}</span>
                  </button>
                ))}
              </div>
            )}
          </fieldset>

          <div className="space-y-2">
            <p className="text-xl font-semibold">{t('setup.areaQ')}</p>
            <SegmentedControl
              label={t('farms.unit')}
              value={unit}
              onChange={setUnit}
              options={[{ value: 'acre', label: t('units.acre_other') }, { value: 'hectare', label: t('units.hectare_other') }]}
            />
            <NumberInput value={area} onChange={setArea} step={0.5} min={0.1} max={500} unit={t(`units.${unit}`, { count: area ?? 0 })} aria-label={t('setup.areaQ')} />
          </div>

          <p className="flex gap-2 rounded-lg bg-surface-2 p-3 text-sm text-ink-muted">
            <Lock className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            {t('setup.privacy')}
          </p>
          {error && !error.fieldErrors ? <p className="font-semibold text-danger" role="alert">{toMessage(error)?.title}</p> : null}
          <div className="flex gap-2">
            <Button type="button" variant="secondary" size="lg" icon={ArrowLeft} onClick={() => setStep(1)} disabled={busy}>{t('setup.back')}</Button>
            <Button type="submit" size="lg" fullWidth icon={Check} loading={busy} disabled={!cropId || !(area > 0)}>{t('setup.start')}</Button>
          </div>
        </form>
      )}
    </AuthLayout>
  );
}
