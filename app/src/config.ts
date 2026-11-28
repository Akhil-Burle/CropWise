/**
 * Runtime configuration and feature flags. This is the only place that reads env variables.
 * Both variables are optional: with no .env file the app runs fully offline on mock data.
 */
/**
 * mock   = offline demo with sample farms, sample photos and the demo accounts (presentations).
 * local  = real ML backend for uploads/analysis/advice, demo data for the rest (development).
 * device = production: real ML backend, real weather, and the farmer's own farms, sprays and
 *          soil history kept on the phone. No demo data, no demo accounts, no OTP.
 * http   = everything from the backend (only partly implemented; see services/http).
 */
export type DataSource = 'mock' | 'local' | 'device' | 'http';

const rawSource = import.meta.env.VITE_DATA_SOURCE;
const dataSource: DataSource = rawSource === 'http' || rawSource === 'local' || rawSource === 'device' ? rawSource : 'mock';
const isMock = dataSource === 'mock';
const isDevice = dataSource === 'device';

export const config = {
  dataSource,
  /** Used only by src/services/http/*. Must be an absolute https URL in the Android app. */
  apiBaseUrl: (import.meta.env.VITE_API_BASE_URL as string | undefined) || '/api',
  polling: {
    intervalMs: 700,
    /** Give up on an analysis job after this long and show a timeout state. */
    timeoutMs: 90_000,
  },
  /** Debounce before re-requesting an advisory or plan when an input changes. */
  inputDebounceMs: 450,
  flags: {
    /** "Run full demo", sample-data buttons and scenario picker. */
    demoMode: isMock,
    /** "Demo data – not for real agricultural use" notice. Shown in mock and local, where accounts are samples. */
    demoBanner: isMock || dataSource === 'local',
    readAloud: true,
    /** Expert and admin screens. Off in device mode: there is no shared server to review farmers on. */
    adminArea: !isDevice,
    /**
     * Profile kept on the phone: a short setup form instead of phone number + OTP, and "delete my data"
     * instead of sign out. Real OTP login needs an SMS provider on the backend.
     */
    deviceProfile: isDevice,
    /** Features that only make sense with a server to receive them (translation reports, the chat assistant). */
    serverFeedback: !isDevice,
  },
} as const;

export type AppConfig = typeof config;
