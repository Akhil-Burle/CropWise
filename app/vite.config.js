import { loadEnv } from 'vite';
import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';
import { VitePWA } from 'vite-plugin-pwa';
import { fileURLToPath, URL } from 'node:url';

export default defineConfig(({ mode }) => {
  // Shell variables win over .env files, the same precedence Vite uses for import.meta.env.
  const env = { ...loadEnv(mode, process.cwd(), ''), ...process.env };
  // Build-time data source (see src/config.ts): mock (default, offline demo), local (real ML backend + demo
  // data, for development), device (production: real ML backend, the farmer's data on the phone) or http.
  const dataSource = ['http', 'local', 'device'].includes(env.VITE_DATA_SOURCE) ? env.VITE_DATA_SOURCE : 'mock';
  const apiBase = env.VITE_API_BASE_URL || '/api';
  // The Android app serves its files from the phone, so a relative /api would point at the phone itself. A real server
  // needs https. The one exception is the phone's own loopback address, which `adb reverse` forwards to a laptop
  // (the demo setup, tools/demo/run-demo.sh); the Android network config allows plain http only there.
  const loopback = /^http:\/\/(localhost|127\.0\.0\.1)(:\d+)?\//.test(apiBase);
  if (env.CROPWISE_TARGET === 'android' && dataSource !== 'mock' && !/^https:\/\//.test(apiBase) && !loopback) {
    throw new Error(
      `Android build with VITE_DATA_SOURCE=${dataSource} needs VITE_API_BASE_URL=https://<your-server>/api, or ` +
        `http://localhost:8000/api for the laptop demo (got "${apiBase}"). See tools/demo/README.md.`,
    );
  }
  return {
    plugins: [
      react(),
      // Installable web app + offline app shell. The Android app loads files locally and skips this.
      VitePWA({
        registerType: 'autoUpdate',
        injectRegister: null,
        includeAssets: ['favicon.svg', 'icons/apple-touch-icon.png', 'samples/*.svg'],
        manifest: {
          name: 'CropWise – crop advice',
          short_name: 'CropWise',
          description: 'Check your crop, read your soil card and get safe chemical and organic advice.',
          lang: 'en-IN',
          start_url: '/app',
          scope: '/',
          display: 'standalone',
          orientation: 'portrait',
          background_color: '#F6F2E9',
          theme_color: '#1F4D33',
          categories: ['productivity', 'education'],
          icons: [
            { src: '/icons/icon-192.png', sizes: '192x192', type: 'image/png' },
            { src: '/icons/icon-512.png', sizes: '512x512', type: 'image/png' },
            { src: '/icons/maskable-512.png', sizes: '512x512', type: 'image/png', purpose: 'maskable' },
          ],
        },
        workbox: {
          globPatterns: ['**/*.{js,css,html,svg,png}'],
          // Fonts are split per script; only the ones a page actually uses are downloaded and kept.
          runtimeCaching: [
            {
              urlPattern: ({ request }) => request.destination === 'font',
              handler: 'CacheFirst',
              options: { cacheName: 'fonts', expiration: { maxEntries: 40, maxAgeSeconds: 60 * 60 * 24 * 365 } },
            },
          ],
          navigateFallback: '/index.html',
          maximumFileSizeToCacheInBytes: 3 * 1024 * 1024,
          // API calls must never be served from the app-shell cache.
          navigateFallbackDenylist: [/^\/api\//],
        },
      }),
    ],
    resolve: {
      alias: {
        '@data-source': fileURLToPath(new URL(`./src/services/source.${dataSource}.ts`, import.meta.url)),
        '@': fileURLToPath(new URL('./src', import.meta.url)),
      },
    },
    // Dev + preview: forward /api to the local ML backend, so the browser sees one origin (no CORS).
    server: { proxy: { '/api': { target: env.CROPWISE_API_URL || 'http://127.0.0.1:8000' } } },
    preview: { proxy: { '/api': { target: env.CROPWISE_API_URL || 'http://127.0.0.1:8000' } } },
    build: {
      target: 'es2019',
      sourcemap: 'hidden',
      chunkSizeWarningLimit: 900,
      rollupOptions: {
        output: {
          manualChunks: {
            react: ['react', 'react-dom', 'react-router-dom'],
            charts: ['recharts'],
            i18n: ['i18next', 'react-i18next'],
            validation: ['zod'],
          },
        },
      },
    },
    test: {
      environment: 'jsdom',
      globals: true,
      setupFiles: ['./src/test/setup.ts'],
      css: false,
    },
  };
});
