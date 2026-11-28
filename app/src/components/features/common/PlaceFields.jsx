import { useTranslation } from 'react-i18next';
import { Field, Select, TextInput } from '@/components/ui';

/**
 * State + district for anywhere in India. Where we have the state's district list it is a picker;
 * otherwise the farmer types the district (the weather forecast finds it by name).
 */
export default function PlaceFields({ regions, state, district, onChange, errors = {}, className }) {
  const { t } = useTranslation();
  const districts = regions.find((r) => r.state === state)?.districts ?? [];
  return (
    <div className={className ?? 'grid gap-4 sm:grid-cols-2'}>
      <Field label={t('farms.state')} error={errors.state ? t('wizard.required') : undefined} required>
        <Select value={state} onChange={(e) => onChange({ state: e.target.value, district: '' })}>
          <option value="">{t('farms.chooseState')}</option>
          {regions.map((r) => <option key={r.state} value={r.state}>{r.state}</option>)}
        </Select>
      </Field>
      <Field label={t('farms.district')} error={errors.district ? t('wizard.required') : undefined} required>
        {districts.length ? (
          <Select value={district} onChange={(e) => onChange({ district: e.target.value })} disabled={!state}>
            <option value="">{t('farms.chooseDistrict')}</option>
            {districts.map((d) => <option key={d} value={d}>{d}</option>)}
          </Select>
        ) : (
          <TextInput value={district} onChange={(e) => onChange({ district: e.target.value })} disabled={!state} autoComplete="address-level2" />
        )}
      </Field>
    </div>
  );
}
