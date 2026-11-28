import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ServicesProvider } from '@/services';
import { createMockServices } from '@/mock';
import { deviceAuth } from '@/mock/adapters/account';
import { db, emptyDb, migrateDeviceDb } from '@/mock/db';
import { scopeAnalysisList } from '@/services/source.device';
import { createOpenMeteoWeather, findSprayWindow, pickLocation, toWeatherReport, wmoToCondition } from '@/services/weather/openMeteo';
import { judgePhoto, QUALITY_LIMITS, statsFromPixels } from '@/services/upload/quality';
import { allRegions, INDIAN_STATES } from '@/utils/india';
import Setup from '@/pages/auth/Setup';

/* ---------------- spray timing ---------------- */

/** 72 local hours from midnight, every hour calm, dry and mild unless `patch` says otherwise. */
function hours(patch = () => ({})) {
  const h = { time: [], precipitation_probability: [], wind_speed_10m: [], temperature_2m: [] };
  for (let i = 0; i < 72; i++) {
    const day = 28 + Math.floor(i / 24);
    const time = `2026-11-${String(day).padStart(2, '0')}T${String(i % 24).padStart(2, '0')}:00`;
    const p = { rain: 0, wind: 5, temp: 24, ...patch(i % 24, i, time) };
    h.time.push(time);
    h.precipitation_probability.push(p.rain);
    h.wind_speed_10m.push(p.wind);
    h.temperature_2m.push(p.temp);
  }
  return h;
}

describe('spray window', () => {
  it('says "now" inside a good spray hour, and runs to the end of the calm stretch', () => {
    const w = findSprayWindow(hours(), '2026-11-28T07:20');
    expect(w).toEqual({ status: 'now', start: '2026-11-28T07:00', end: '2026-11-28T10:00' });
  });

  it('points to the next morning when it is midday now', () => {
    const w = findSprayWindow(hours(), '2026-11-28T12:05');
    expect(w).toMatchObject({ status: 'later', start: '2026-11-28T16:00', end: '2026-11-28T18:00' });
  });

  it('refuses an hour with rain coming within 6 hours of the spray', () => {
    // Rain at 10:00 falls within 6 h of every morning hour (6–9 AM), but not of 4 PM.
    const w = findSprayWindow(hours((hh, i) => (i === 10 ? { rain: 80 } : {})), '2026-11-28T06:00');
    expect(w).toMatchObject({ status: 'later', start: '2026-11-28T16:00' });
  });

  it('names the real reason when nothing works for two days', () => {
    expect(findSprayWindow(hours(() => ({ rain: 90 })), '2026-11-28T06:00')).toEqual({ status: 'none', blocker: 'rain' });
    expect(findSprayWindow(hours(() => ({ wind: 25 })), '2026-11-28T06:00')).toEqual({ status: 'none', blocker: 'wind' });
    expect(findSprayWindow(hours(() => ({ temp: 38 })), '2026-11-28T06:00')).toEqual({ status: 'none', blocker: 'heat' });
  });

  it('maps WMO weather codes onto the five pictures', () => {
    expect([0, 2, 3, 45, 61, 81, 95, null].map(wmoToCondition)).toEqual(['sunny', 'partly_cloudy', 'cloudy', 'cloudy', 'rain', 'rain', 'storm', 'cloudy']);
  });
});

describe('finding the farm on the map', () => {
  const kolar = [
    { name: 'Kolar', latitude: 23.16, longitude: 77.41, country_code: 'IN', admin1: 'Madhya Pradesh', admin2: 'Bhopal District' },
    { name: 'Kolār', latitude: 13.13, longitude: 78.12, country_code: 'IN', admin1: 'Karnataka', admin2: 'Kolar district' },
  ];
  it('prefers the farm state, so Kolar in Karnataka is not confused with Kolar near Bhopal', () => {
    expect(pickLocation(kolar, { state: 'Karnataka', district: 'Kolar' }).latitude).toBe(13.13);
  });
  it('gives up rather than guess a place in another state', () => {
    expect(pickLocation(kolar, { state: 'Kerala', district: 'Kolar' })).toBeNull();
  });
  it('accepts the geocoder long state names', () => {
    const delhi = [{ name: 'Najafgarh', latitude: 28.6, longitude: 76.9, country_code: 'IN', admin1: 'National Capital Territory of Delhi' }];
    expect(pickLocation(delhi, { state: 'Delhi', district: 'South West Delhi' })).not.toBeNull();
  });
});

const FORECAST = {
  current: { time: '2026-11-28T12:00', temperature_2m: 27.6, relative_humidity_2m: 58, weather_code: 2, wind_speed_10m: 6.4 },
  hourly: hours(),
  daily: {
    time: ['2026-11-28', '2026-11-29', '2026-11-30', '2026-12-01', '2026-12-02'],
    weather_code: [2, 0, 61, 3, 95],
    temperature_2m_max: [29.4, 30.1, 26, 27, 25],
    temperature_2m_min: [17.2, 18, 19, 18, 17],
    precipitation_probability_max: [5, 0, 70, 20, 85],
  },
};
const FARM = { id: 'farm-1', name: 'Home field', village: 'Hosahalli', district: 'Kolar', state: 'Karnataka', location: null };

describe('live weather report', () => {
  beforeEach(() => localStorage.clear());

  it('fills every field the screens use, with the spray sentence in the farmer language', () => {
    const r = toWeatherReport(FARM, FORECAST, 'en');
    expect(r).toMatchObject({ farmId: 'farm-1', location: 'Hosahalli, Kolar', tempC: 28, humidityPct: 58, windKph: 6, condition: 'partly_cloudy', isDemo: false });
    expect(r.forecast).toHaveLength(5);
    expect(r.forecast[2]).toMatchObject({ condition: 'rain', rainChancePct: 70 });
    expect(r.sprayWindow.ok).toBe(true);
    expect(r.sprayWindow.message).toMatch(/^Best time to spray: today, 4\spm to 6\spm\.$/i);
  });

  it('looks the village up once, then remembers it on the phone', async () => {
    const calls = [];
    const fakeFetch = async (url) => {
      calls.push(String(url));
      const body = String(url).includes('geocoding')
        ? { results: [{ name: 'Hosahalli', latitude: 13.1, longitude: 78.1, country_code: 'IN', admin1: 'Karnataka', admin2: 'Kolar' }] }
        : FORECAST;
      return { ok: true, json: async () => body };
    };
    const weather = createOpenMeteoWeather(async () => FARM, fakeFetch);
    await weather.getForFarm('farm-1', 'en');
    await weather.getForFarm('farm-1', 'en');
    expect(calls.filter((u) => u.includes('geocoding'))).toHaveLength(1);
    expect(calls.filter((u) => u.includes('/v1/forecast'))).toHaveLength(2);
    expect(calls[1]).toContain('latitude=13.1000');
  });

  it('reports no network as NETWORK, so the screen shows the offline message', async () => {
    const weather = createOpenMeteoWeather(async () => ({ ...FARM, location: { lat: 13, lng: 78 } }), async () => {
      throw new TypeError('Failed to fetch');
    });
    await expect(weather.getForFarm('farm-1', 'en')).rejects.toMatchObject({ code: 'NETWORK' });
  });
});

/* ---------------- photo check ---------------- */

/** RGBA pixels of a w×h image from a luma function. */
function image(w, h, luma) {
  const px = new Uint8ClampedArray(w * h * 4);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    const i = (y * w + x) * 4;
    const v = luma(x, y);
    px[i] = px[i + 1] = px[i + 2] = v;
    px[i + 3] = 255;
  }
  return px;
}
const leafLike = (x, y) => 110 + 60 * Math.sin(x / 2) * Math.cos(y / 3); // mid-bright, lots of edges

describe('photo check', () => {
  it('passes a sharp, well-lit photo', () => {
    const s = statsFromPixels(image(64, 64, leafLike), 64, 64, 1200);
    expect(s.sharpness).toBeGreaterThan(QUALITY_LIMITS.blurry);
    expect(judgePhoto(s)).toEqual([]);
  });

  it('flags a flat, featureless photo as blurry', () => {
    const s = statsFromPixels(image(64, 64, (x) => 120 + x / 8), 64, 64, 1200);
    expect(judgePhoto(s)).toEqual(['blurry']);
  });

  it('asks for light first: a dark photo is "dark", not also "blurry"', () => {
    const s = statsFromPixels(image(64, 64, (x, y) => leafLike(x, y) / 5), 64, 64, 1200);
    expect(judgePhoto(s)).toEqual(['dark']);
  });

  it('flags a washed-out photo and a tiny one', () => {
    expect(judgePhoto({ mean: 245, std: 30, sharpness: 400, shortSide: 1200 })).toEqual(['bright']);
    expect(judgePhoto({ mean: 210, std: 8, sharpness: 400, shortSide: 1200 })).toEqual(['bright']);
    expect(judgePhoto({ mean: 150, std: 40, sharpness: 400, shortSide: 160 })).toEqual(['small']);
  });

  it('names at most two problems', () => {
    expect(judgePhoto({ mean: 248, std: 5, sharpness: 2, shortSide: 100 })).toHaveLength(2);
  });
});

/* ---------------- data kept on the phone ---------------- */

describe('device store', () => {
  it('starts a new phone with no sample farmers, farms, sprays or expert notes', () => {
    const e = emptyDb();
    expect([e.users, e.farms, e.treatments, e.analyses, e.expertNotes, e.soilRecords].every((x) => x.length === 0)).toBe(true);
    expect(e.sessionUserId).toBeNull();
  });

  it('keeps every stored record through a version change and fills new fields', () => {
    const stored = { version: 1, users: [{ id: 'u1' }], farms: [{ id: 'f1' }], treatments: [{ id: 't1' }], sessionUserId: 'u1', pendingOtp: { code: '1' }, extra: 7 };
    const m = migrateDeviceDb(stored);
    expect(m.farms).toEqual([{ id: 'f1' }]);
    expect(m.treatments).toEqual([{ id: 't1' }]);
    expect(m.sessionUserId).toBe('u1');
    expect(m.analyses).toEqual([]);
    expect(m.pendingOtp).toBeNull();
    expect(m.extra).toBe(7);
    expect(m.version).toBe(emptyDb().version);
  });

  it('survives unreadable storage', () => {
    expect(migrateDeviceDb(null).farms).toEqual([]);
    expect(migrateDeviceDb({ farms: 'oops' }).farms).toEqual([]);
  });
});

describe("this phone's analysis history", () => {
  const item = (id, farmId, day) => ({ id, farmId, farmName: null, cropId: 'tomato', cropName: 'Tomato', createdAt: `2026-11-${day}T09:00:00Z` });
  const server = {
    list: vi.fn(async ({ farmId }) => {
      const all = [item('a1', 'f-mine', '20'), item('a2', 'f-other', '21'), item('a3', 'f-mine2', '22'), item('a4', 'f-mine', '23')];
      return { items: all.filter((a) => a.farmId === farmId), page: 1, pageSize: 100, total: null, hasMore: false };
    }),
  };

  it("asks only for this phone's farms, newest first, with pages", async () => {
    server.list.mockClear();
    const list = scopeAnalysisList(server, () => ['f-mine', 'f-mine2']);
    const p1 = await list({ lang: 'en', page: 1, pageSize: 2 });
    expect(server.list.mock.calls.map(([q]) => q.farmId).sort()).toEqual(['f-mine', 'f-mine2']);
    expect(p1.items.map((a) => a.id)).toEqual(['a4', 'a3']);
    expect(p1).toMatchObject({ total: 3, hasMore: true });
    const p2 = await list({ lang: 'en', page: 2, pageSize: 2 });
    expect(p2.items.map((a) => a.id)).toEqual(['a1']);
  });

  it("never returns another farmer's farm, even when asked for it", async () => {
    const list = scopeAnalysisList(server, () => ['f-mine']);
    expect((await list({ lang: 'en', farmId: 'f-other' })).items).toEqual([]);
    expect((await scopeAnalysisList(server, () => [])({ lang: 'en' })).items).toEqual([]);
  });
});

describe('regions', () => {
  it('offers every state and union territory, keeping the known district lists', () => {
    const r = allRegions([{ state: 'Karnataka', districts: ['Kolar'] }]);
    expect(r).toHaveLength(36);
    expect(r.find((x) => x.state === 'Karnataka').districts).toEqual(['Kolar']);
    expect(r.find((x) => x.state === 'Punjab').districts).toEqual([]);
    expect(new Set(INDIAN_STATES).size).toBe(INDIAN_STATES.length);
  });
});

/* ---------------- first run on a real phone ---------------- */

describe('setup screen (device mode)', () => {
  beforeEach(() => {
    db.users = [];
    db.farms = [];
    db.sessionUserId = null;
  });

  it('creates the profile and the first field in two steps, with no phone number or OTP', async () => {
    const services = { ...createMockServices(), auth: deviceAuth };
    render(
      <ServicesProvider services={services}>
        <MemoryRouter initialEntries={['/login']}>
          <Routes>
            <Route path="/login" element={<Setup />} />
            <Route path="/app" element={<p>home screen</p>} />
          </Routes>
        </MemoryRouter>
      </ServicesProvider>,
    );
    expect(screen.queryByLabelText(/phone/i)).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Next' }));
    expect(await screen.findByText('Please write your name.')).toBeInTheDocument();
    expect(screen.getAllByText('Please choose an option.').length).toBeGreaterThan(0);

    fireEvent.change(screen.getByLabelText(/Your name/), { target: { value: 'Lakshmi' } });
    fireEvent.change(screen.getByLabelText(/^State/), { target: { value: 'Punjab' } });
    fireEvent.change(screen.getByLabelText(/^District/), { target: { value: 'Ludhiana' } });
    fireEvent.change(screen.getByLabelText(/^Village/), { target: { value: 'Raikot' } });
    fireEvent.click(screen.getByRole('button', { name: 'Next' }));

    const crop = await screen.findByRole('radio', { name: 'Tomato' });
    expect(screen.getByRole('button', { name: 'Start' })).toBeDisabled();
    fireEvent.click(crop);
    fireEvent.click(screen.getByRole('button', { name: 'Start' }));

    await screen.findByText('home screen');
    expect(db.users).toHaveLength(1);
    expect(db.users[0]).toMatchObject({ name: 'Lakshmi', state: 'Punjab', district: 'Ludhiana', village: 'Raikot', roles: ['farmer'] });
    const farm = db.farms.find((f) => f.ownerId === db.users[0].id);
    expect(farm).toMatchObject({ name: 'Raikot field', cropIds: ['tomato'], district: 'Ludhiana' });
  });

  it('refuses OTP and demo logins outright', async () => {
    await expect(deviceAuth.requestOtp('9845012345')).rejects.toMatchObject({ code: 'FORBIDDEN' });
    await expect(deviceAuth.loginAsDemo('user-ramesh')).rejects.toMatchObject({ code: 'FORBIDDEN' });
    expect(await deviceAuth.getDemoAccounts('en')).toEqual([]);
  });
});

/* ---------------- upload warning ---------------- */

vi.mock('@/services/upload/quality', async (importOriginal) => ({
  ...(await importOriginal()),
  checkPhoto: vi.fn(async () => ({ stats: {}, issues: ['blurry'] })),
}));

describe('leaf photo warning', () => {
  it('warns about a blurry photo, and still sends it when the farmer insists', async () => {
    const { default: UploadPanel } = await import('@/components/features/analysis/UploadPanel');
    const services = createMockServices();
    const upload = vi.spyOn(services.uploads, 'upload').mockResolvedValue({ id: 'up-1', kind: 'leaf', fileName: 'leaf.jpg', mimeType: 'image/jpeg', sizeBytes: 10, previewUrl: null, isSample: false });
    URL.createObjectURL ??= () => 'blob:preview';
    URL.revokeObjectURL ??= () => undefined;
    const onChange = vi.fn();
    const { container } = render(
      <ServicesProvider services={services}>
        <MemoryRouter>
          <UploadPanel kind="leaf" value={null} onChange={onChange} />
        </MemoryRouter>
      </ServicesProvider>,
    );
    const input = container.querySelector('input[type="file"]');
    fireEvent.change(input, { target: { files: [new File([new Uint8Array(2048)], 'leaf.jpg', { type: 'image/jpeg' })] } });

    expect(await screen.findByText('This photo may give a wrong answer')).toBeInTheDocument();
    expect(screen.getByText('Blurry')).toBeInTheDocument();
    expect(upload).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: 'Send this photo anyway' }));
    await waitFor(() => expect(onChange).toHaveBeenCalledWith(expect.objectContaining({ id: 'up-1' })));
  });
});
