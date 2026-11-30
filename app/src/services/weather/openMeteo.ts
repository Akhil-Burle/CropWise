/**
 * Live weather and spray-timing advice from Open-Meteo (https://open-meteo.com): free, no API key,
 * callable from the browser and the Android app. The farm's village/district is turned into
 * coordinates once with Open-Meteo's geocoder and remembered on the phone.
 *
 * The spray rules are the usual label and extension advice for foliar sprays:
 *   - no rain for 6 hours after spraying (it washes the spray off),
 *   - wind at most 12 km/h (drift onto people, water and the next field),
 *   - at most 32 °C (the spray dries before it works, and some products scorch leaves),
 *   - only in the cool part of the day: 6–10 AM or 4–6 PM.
 */
import i18n from 'i18next';
import type { Farm, HourlyWeather, Lang, WeatherCondition, WeatherReport } from '@/types';
import type { WeatherService } from '../contracts';
import { appError } from '../errors';

export const SPRAY_RULES = { rainFreeHours: 6, maxRainChancePct: 40, maxWindKph: 12, maxTempC: 32, hours: [6, 7, 8, 9, 16, 17] } as const;

const GEO_URL = 'https://geocoding-api.open-meteo.com/v1/search';
const FORECAST_URL = 'https://api.open-meteo.com/v1/forecast';
const GEO_CACHE = 'cw-geo:';
const TIMEOUT_MS = 10_000;

export interface Hourly {
  time: string[];
  precipitation_probability: (number | null)[];
  wind_speed_10m: (number | null)[];
  temperature_2m: (number | null)[];
}

export type SprayBlocker = 'rain' | 'wind' | 'heat';
export type SprayWindow =
  | { status: 'now' | 'later'; start: string; end: string }
  | { status: 'none'; blocker: SprayBlocker };

/** WMO weather code → the five pictures the app has. */
export function wmoToCondition(code: number | null | undefined): WeatherCondition {
  if (code === null || code === undefined) return 'cloudy';
  if (code === 0) return 'sunny';
  if (code === 1 || code === 2) return 'partly_cloudy';
  if (code >= 95) return 'storm';
  if ((code >= 51 && code <= 67) || (code >= 80 && code <= 82)) return 'rain';
  return 'cloudy';
}

const hourOf = (iso: string) => Number(iso.slice(11, 13));

/**
 * The first hour in the next 48 that passes every rule, extended for as long as the following hours
 * also pass. `nowIso` is local time like the forecast ("2026-11-28T15:45"). When no hour passes, the
 * blocker is whichever rule failed most often in the spray hours, so the farmer hears the real reason.
 */
export function findSprayWindow(h: Hourly, nowIso: string): SprayWindow {
  const nowHour = nowIso.slice(0, 13);
  const first = h.time.findIndex((t) => t.slice(0, 13) >= nowHour);
  if (first < 0) return { status: 'none', blocker: 'rain' };
  const last = Math.min(h.time.length, first + 48);
  const counts: Record<SprayBlocker, number> = { rain: 0, wind: 0, heat: 0 };
  const blockerAt = (i: number): SprayBlocker | null => {
    const rainAhead = h.precipitation_probability.slice(i, i + SPRAY_RULES.rainFreeHours).map((v) => v ?? 0);
    if (Math.max(0, ...rainAhead) >= SPRAY_RULES.maxRainChancePct) return 'rain';
    if ((h.wind_speed_10m[i] ?? 0) > SPRAY_RULES.maxWindKph) return 'wind';
    if ((h.temperature_2m[i] ?? 0) > SPRAY_RULES.maxTempC) return 'heat';
    return null;
  };
  const isSprayHour = (i: number) => (SPRAY_RULES.hours as readonly number[]).includes(hourOf(h.time[i]));
  for (let i = first; i < last; i++) {
    if (!isSprayHour(i)) continue;
    const blocker = blockerAt(i);
    if (blocker) {
      counts[blocker] += 1;
      continue;
    }
    let j = i;
    while (j + 1 < last && isSprayHour(j + 1) && hourOf(h.time[j + 1]) === hourOf(h.time[j]) + 1 && !blockerAt(j + 1)) j += 1;
    const end = h.time[j].slice(0, 11) + String(hourOf(h.time[j]) + 1).padStart(2, '0') + ':00';
    return { status: i === first ? 'now' : 'later', start: h.time[i], end };
  }
  const blocker = (Object.keys(counts) as SprayBlocker[]).reduce((a, b) => (counts[b] > counts[a] ? b : a), 'rain');
  return { status: 'none', blocker };
}

interface GeoResult {
  name: string;
  latitude: number;
  longitude: number;
  country_code?: string;
  admin1?: string;
  admin2?: string;
}

const norm = (s: string | null | undefined) => (s ?? '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/\s+district$/, '').trim();

/** Best match in India, preferring the farm's state and then its district. */
export function pickLocation(results: GeoResult[], place: { district?: string | null; state?: string | null }): GeoResult | null {
  const indian = results.filter((r) => !r.country_code || r.country_code === 'IN');
  if (!indian.length) return null;
  // Loose on purpose: the geocoder says "National Capital Territory of Delhi" where the farmer picked "Delhi".
  const sameState = (a: string, b: string) => Boolean(a && b) && (a === b || a.includes(b) || b.includes(a));
  const inState = place.state ? indian.filter((r) => sameState(norm(r.admin1), norm(place.state))) : [];
  const pool = inState.length ? inState : place.state ? [] : indian;
  if (!pool.length) return null;
  const inDistrict = place.district ? pool.find((r) => norm(r.admin2) === norm(place.district) || norm(r.name) === norm(place.district)) : null;
  return inDistrict ?? pool[0];
}

async function getJson<T>(url: string, fetchImpl: typeof fetch): Promise<T> {
  let res: Response;
  try {
    res = await fetchImpl(url, { signal: AbortSignal.timeout(TIMEOUT_MS) });
  } catch (e) {
    const timedOut = (e as Error)?.name === 'TimeoutError';
    throw appError(timedOut ? 'TIMEOUT' : 'NETWORK', `Weather request failed: ${(e as Error)?.message ?? e}`);
  }
  if (!res.ok) throw appError('SERVER', `Weather service HTTP ${res.status}`);
  return (await res.json()) as T;
}

type FarmPlace = Pick<Farm, 'id' | 'name' | 'village' | 'district' | 'state' | 'location'>;

async function locate(farm: FarmPlace, fetchImpl: typeof fetch): Promise<{ lat: number; lon: number }> {
  if (farm.location) return { lat: farm.location.lat, lon: farm.location.lng };
  const cacheKey = `${GEO_CACHE}${norm(farm.village)}|${norm(farm.district)}|${norm(farm.state)}`;
  try {
    const hit = localStorage.getItem(cacheKey);
    if (hit) return JSON.parse(hit);
  } catch {
    /* no storage */
  }
  for (const name of [farm.village, farm.district].filter((n): n is string => Boolean(n && n.trim()))) {
    const q = new URLSearchParams({ name: name.trim(), count: '10', language: 'en', format: 'json', countryCode: 'IN' });
    const json = await getJson<{ results?: GeoResult[] }>(`${GEO_URL}?${q}`, fetchImpl);
    const best = pickLocation(json.results ?? [], farm);
    if (best) {
      const point = { lat: best.latitude, lon: best.longitude };
      try {
        localStorage.setItem(cacheKey, JSON.stringify(point));
      } catch {
        /* best effort */
      }
      return point;
    }
  }
  throw appError('NOT_FOUND', `No location found for ${farm.village}, ${farm.district}`, { retryable: false });
}

const LOCALE: Record<Lang, string> = {
  en: 'en-IN', hi: 'hi-IN', kn: 'kn-IN', ta: 'ta-IN', te: 'te-IN', mr: 'mr-IN', bn: 'bn-IN', gu: 'gu-IN', ml: 'ml-IN', pa: 'pa-IN', or: 'or-IN',
};

/** Local wall-clock strings from the forecast, shown as "7 AM" / "Sunday" in the farmer's language. */
function wall(iso: string, lang: Lang, opts: Intl.DateTimeFormatOptions): string {
  const [d, t] = iso.split('T');
  const [y, m, day] = d.split('-').map(Number);
  const [hh, mm] = t.split(':').map(Number);
  return new Intl.DateTimeFormat(LOCALE[lang], { ...opts, timeZone: 'UTC' }).format(new Date(Date.UTC(y, m - 1, day, hh, mm)));
}

/** The one sentence under "Spray now?" in the farmer's language. */
export function sprayMessage(w: SprayWindow, nowIso: string, lang: Lang): string {
  const t = i18n.getFixedT(lang);
  if (w.status === 'none') return t(`weather.window.none.${w.blocker}`, { wind: SPRAY_RULES.maxWindKph, temp: SPRAY_RULES.maxTempC });
  const from = wall(w.start, lang, { hour: 'numeric' });
  const to = wall(w.end, lang, { hour: 'numeric' });
  if (w.status === 'now') return t('weather.window.now', { to });
  const sameDay = w.start.slice(0, 10) === nowIso.slice(0, 10);
  const day = sameDay ? t('weather.window.today') : wall(w.start, lang, { weekday: 'long' });
  return t('weather.window.later', { day, from, to });
}

interface Forecast {
  current: { time: string; temperature_2m: number; relative_humidity_2m: number; weather_code: number; wind_speed_10m: number };
  hourly: Hourly;
  daily: { time: string[]; weather_code: number[]; temperature_2m_max: number[]; temperature_2m_min: number[]; precipitation_probability_max: (number | null)[] };
}

export function toWeatherReport(farm: FarmPlace, f: Forecast, lang: Lang): WeatherReport {
  const window = findSprayWindow(f.hourly, f.current.time);
  const start = Math.max(0, f.hourly.time.findIndex((t) => t.slice(0, 13) >= f.current.time.slice(0, 13)));
  const next24 = f.hourly.precipitation_probability.slice(start, start + 24).map((v) => v ?? 0);
  return {
    farmId: farm.id,
    location: [farm.village, farm.district].filter(Boolean).join(', '),
    tempC: Math.round(f.current.temperature_2m),
    humidityPct: Math.round(f.current.relative_humidity_2m),
    rainChancePct: Math.round(Math.max(0, ...next24)),
    windKph: Math.round(f.current.wind_speed_10m),
    condition: wmoToCondition(f.current.weather_code),
    sprayWindow: { ok: window.status !== 'none', message: sprayMessage(window, f.current.time, lang) },
    forecast: f.daily.time.map((date, i) => ({
      date,
      condition: wmoToCondition(f.daily.weather_code[i]),
      maxC: Math.round(f.daily.temperature_2m_max[i]),
      minC: Math.round(f.daily.temperature_2m_min[i]),
      rainChancePct: Math.round(f.daily.precipitation_probability_max[i] ?? 0),
    })),
    isDemo: false,
    contentLang: lang,
  };
}

/**
 * The hourly series the disease-risk rules read: the last two days and the next three, local clock. Humidity and rain
 * are what a leaf-wetness rule needs; the rules themselves live in the backend (advisory/risk.py).
 */
export function toHourlyWeather(farmId: string, f: { current: { time: string }; hourly: { time: string[]; temperature_2m: (number | null)[]; relative_humidity_2m: (number | null)[]; precipitation: (number | null)[] } }): HourlyWeather {
  return {
    farmId,
    now: f.current.time,
    hours: f.hourly.time.map((time, i) => ({ time, tempC: f.hourly.temperature_2m[i], rhPct: f.hourly.relative_humidity_2m[i], rainMm: f.hourly.precipitation[i] })),
  };
}

export function createOpenMeteoWeather(getFarm: (id: string) => Promise<FarmPlace>, fetchImpl: typeof fetch = (...a) => fetch(...a)): WeatherService {
  return {
    async getForFarm(farmId, lang) {
      const farm = await getFarm(farmId);
      const { lat, lon } = await locate(farm, fetchImpl);
      const q = new URLSearchParams({
        latitude: lat.toFixed(4),
        longitude: lon.toFixed(4),
        current: 'temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m',
        hourly: 'precipitation_probability,wind_speed_10m,temperature_2m',
        daily: 'weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max',
        timezone: 'auto',
        forecast_days: '5',
        wind_speed_unit: 'kmh',
      });
      return toWeatherReport(farm, await getJson<Forecast>(`${FORECAST_URL}?${q}`, fetchImpl), lang);
    },
    async getHourly(farmId) {
      const farm = await getFarm(farmId);
      const { lat, lon } = await locate(farm, fetchImpl);
      const q = new URLSearchParams({
        latitude: lat.toFixed(4),
        longitude: lon.toFixed(4),
        current: 'temperature_2m',
        hourly: 'temperature_2m,relative_humidity_2m,precipitation',
        timezone: 'auto',
        past_days: '2',
        forecast_days: '4',
      });
      return toHourlyWeather(farm.id, await getJson(`${FORECAST_URL}?${q}`, fetchImpl));
    },
  };
}
