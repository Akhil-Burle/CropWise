# CropWise – Pesticide Usage Advisory & Organic Farming Awareness System

Website and Android app for a VTU community/societal project (RV Institute of Technology and Management).
Leaf disease classification uses a fine-tuned CNN; two backbones (EfficientNet-B0 and ConvNeXt-Tiny) were compared
on the same held-out images. See the [project synopsis](docs/SYNOPSIS.md) and the [ML folder](ml/README.md).
**CNN: complete, with one real-world retrain.** It was trained twice on the same split (internal test set of 11,616 images; source-split numbers, not field accuracy): EfficientNet-B0, run `d053c9012200c857` (accuracy 0.970, macro-F1 0.909), and ConvNeXt-Tiny, run `d053c9012200c857_convnext_tiny` (accuracy 0.976, macro-F1 0.928). A third ConvNeXt-Tiny run (`6c350e9162d24f3a_convnext_tiny`), trained with real-world photos and lab-background replacement, is what the app serves now, with a flip average for 23 crops; lemon and malabar spinach are not offered. The answer is always one of the crop the farmer picks. On the original internal test photos run 3 scores 0.995 (run 2: 0.995). On held-out web photos from its training sources it scores 0.82 (run 2: 0.48), but only 0.43 on an independent set of field photos (TriCrop-Field). The internal figures describe lab-style photos, not field use; see the [field evaluation](docs/FIELD_EVALUATION.md). Settings, every epoch, paired statistics, the label review, the field test and limits are in the [CNN training log](ml/results/CNN_TRAINING_LOG.md). See the [class review](docs/CLASS_REVIEW.md) and the [retraining checklist](ml/RETRAIN.md).
**Scope and exclusions.** The app covers 23 crops. Lemon and malabar spinach are excluded, after a data audit and weak results. The models were unreliable on them: test accuracy 75% (lemon) and 78% (malabar spinach), against 99.5% on the other 23 crops, and these two crops caused 217 of the 275 test errors. A manual audit of the 105 validation photos on which the models confidently disagreed with the label found 31 wrong labels (47 were correct, 27 could not be decided), and several classes in these two datasets look alike (healthy vs greening vs nutrient deficiency in lemon; bacterial spot vs pest damage vs healthy in malabar spinach). The audit covered flagged photos only, so it does not give an overall error rate for these datasets. The model itself was trained on all 105 classes; the exclusion is applied when answering. Results are reported for both scopes: all 25 crops and the 23 served crops.

For the expanded crop scope, see the [fruit and vegetable dataset plan](docs/FRUIT_VEGETABLE_DATASETS.md)
and [source catalog](ml/data/dataset_catalog.csv), which distinguishes candidates from admitted data.
The selected sources have been curated into shared, versioned training partitions. The dataset images
and prepared archive are **not stored in this GitHub repository**. See the
[dataset preparation report](docs/DATASET_PREPARATION_REPORT.md) for the release contents, counts,
exclusions and validation.

## Train the CNN from a fresh clone

The first run downloads the pinned public dataset archives from Mendeley Data and Hugging Face,
verifies them, prepares the training splits, installs dependencies and starts the CNN (ConvNeXt-Tiny by default):

```bash
git clone https://github.com/Akhil-Burle/CropWise.git
cd CropWise
python ml/run_cnn.py
```

Use Python 3.11 or newer. The initial setup needs an internet connection, about **8.5 GB of
downloads**, and roughly **35–40 GB of free disk space**. Later runs reuse the downloaded and
prepared data. PyTorch uses CUDA or Intel XPU when installed and available; otherwise training runs
on CPU and may take much longer. See the [CNN training guide](ml/src/models/cnn/README.md) for GPU setup
and options. Checkpoints
and the prepared data stay on the training machine and are not committed to the repository.

React 18 + Vite (JSX components, TypeScript services/types), Tailwind, React Router, Recharts (expert
screens only), Zustand, Zod, react-i18next, Capacitor for Android. No animation library. Runs fully
offline on mock data in the demo build; the production build is described under "Production".

## Repo layout

```
cropwise/
  app/          React app – the website AND the Android app (Capacitor) from one codebase
    src/
      farmer/       simple farmer screens (home, check my crop, answer, sprays, plan)
      pages/        expert/agronomist screens + shared pages (learn, help, settings, auth)
      platform/     device layer: web vs Android (camera, storage, speech, notifications)
      services/     data layer: contracts, Zod schemas, mappers, http stubs, offline cache
      mock/         mock data + engine (all agronomic maths) – delete when the backend is live
      components/   design system (ui/) and shared feature components
      i18n/         locales (English by hand; the other languages from tools/i18n)
    android/      generated Android project
  tools/i18n/   full-sentence translation pipeline + glossary
  contracts/    openapi.json from FastAPI goes here
  backend/      FastAPI local ML API (uploads, analysis jobs, leaf CNN, soil-report OCR) – see backend/README.md
  ml/           CNN training and evaluation; soil-card OCR lives in backend/cropwise_api/ml/soil/
    configs/    shared experiment specification
    data/       local datasets and shared split manifests
    src/        data preparation, evaluation, models/cnn/ and ocr/
    checkpoints/ local trained weights (not committed)
    results/    comparison metrics, matched predictions and review figures
  docs/         project synopsis and design brief
```

## Setup

```bash
cd app
npm install
npm run dev        # website at http://localhost:5173 (all mock data, fully offline)
npm run dev:local  # same site, but leaf photo + soil card go to the local ML backend (see below)
npm run dev:device # the production app against the local backend (see "Production")
npm run build      # demo build (mock data)
npm run build:prod # production website build (device mode)
npm test           # vitest --run
npm run typecheck
```

## Android app

Needs Android Studio (SDK) and JDK 17+ on your machine.

```bash
cd app
npm run android:sync     # build web + copy into android/
npm run android:open     # open in Android Studio → Run on a phone
npm run android:apk      # demo debug APK (sample data): android/app/build/outputs/apk/debug/app-debug.apk
npm run android:apk:prod # production debug APK, for testing on real phones
npm run android:sync:demo # laptop demo build into android/, then Run ▶ in Android Studio (see tools/demo/DEMO_SCRIPT.md)
npm run android:apk:demo # laptop demo APK: the real model, API on this laptop through adb reverse
npm run android:release  # production .aab for the Play Store (configure signing in Android Studio first)
```

The two production commands need `VITE_API_BASE_URL=https://<your-server>/api` (in `app/.env` or the shell).
The build stops with an error if it is missing, because the app's files are on the phone and a relative
`/api` would point at the phone itself.

**Laptop demo (real model, no hosting):** start the emulator in Android Studio, then run `tools/demo/run-demo.sh`.
It starts the API, connects the device with `adb reverse`, installs the app and copies demo photos. Walk-through and
checklist: [tools/demo/DEMO_SCRIPT.md](tools/demo/DEMO_SCRIPT.md).

Every change in `app/src` appears in both the website and the app after `android:sync`.
In the app: native camera, login token kept in native storage (log in once), Android text-to-speech,
real local notifications when a crop becomes safe to harvest, and an offline outbox.

## Production

`VITE_DATA_SOURCE=device` (`npm run build:prod`, `android:apk:prod`, `android:release`) is the build for
real farmers:

- **Real:** leaf diagnosis, soil-card reading and advice from the CropWise backend; the weather and
  "can I spray today?" from [Open-Meteo](https://open-meteo.com) (free, no key; the village or district is
  geocoded once and remembered).
- **On the phone:** the farmer's profile, fields, sprays, harvest countdowns and soil history start empty
  and stay on the phone. Setup is one short form (name, state, district, village, main crop, field size),
  with no phone number and no OTP. Settings → "Delete my data from this phone" erases it; "Save a copy"
  exports it as a file.
- **Switched off:** demo accounts, sample farms and photos, the demo banner, the demo chat assistant,
  placeholder helpline numbers, the expert/admin screens, notification switches that send nothing, and
  "Wrong translation?" reports (there is no server to receive them yet).
- **Leaf photo check:** before a leaf photo is sent, the app checks it on the phone and warns if it is too
  dark, too bright, blurry or too small (limits measured on the training photos; see
  `src/services/upload/quality.ts`). The farmer can retake it with one tap or send it anyway.

**Deploying.** Host the backend (`backend/`) on a server with HTTPS. Set its `CROPWISE_CORS_ORIGINS` to the
website's origin and `https://localhost` (the Android app). Build the app with
`VITE_API_BASE_URL=https://<your-server>/api npm run build:prod` and upload `app/dist/` to any static host
(`vercel.json` and `public/_redirects` are included). Put the college team in
`app/src/content/project.ts` for the website footer.

**What still needs the backend.** The backend has no user accounts yet. It lists every analysis it holds,
and anyone who knows an analysis id can open or delete it. The app shows each phone only its own fields'
checks, but that is a convenience, not access control. Before a public launch, the backend needs accounts
(phone + OTP through an SMS provider), per-user data and rate limits; the `http` data source then takes
over from `device` (see "Connecting a real backend").

## Two experiences, same data

The role returned at login decides the view.

- **Farmer** (default): home with one alert + 4 big buttons (Check my crop, My sprays, Learn, Call for
  help); "Check my crop" = stage picture + leaf photo (soil card optional, farm/crop remembered); a soil card is read by OCR and shown as a review form
  (values filled in, doubtful ones left empty for the farmer);
  answer screen = what's wrong (sure / likely / not sure), what to do today for *their* field
  (organic and chemical as equal choices, dose only after the safety promise), soil in plain sentences,
  "Remind me to spray". No charts, no animations, large text by default, read-aloud everywhere.
- **What the farmer can add, and what it changes** (all optional, details in
  [docs/ADVICE_ENGINE.md](docs/ADVICE_ENGINE.md#what-the-farmer-can-add)):
  - up to 3 leaf photos per check: the model's answers are averaged (simulated: independent field accuracy
    43% → 58% with 3 photos);
  - the spray history (every spray marked done, plus "Add a spray you already did"): no back-to-back sprays of the
    same resistance group, no more than the season's maximum, the earliest day for the next chemical spray, and
    an earlier spray's waiting period counted in the safe-to-pick date;
  - "Did the spray help?" a few days later: an organic spray that did not help means "spray today" next time; a
    chemical that did not help is not suggested again and an expert comes first;
  - "When will you pick next?" (a few choices, or an exact date): products whose waiting period runs past it are not offered;
  - "Have a pesticide at home?": a photo of the pack (read on the server with the same OCR as soil cards) or the list
    says whether it fits this problem, crop, picking date and history, and warns when the ingredient is banned in
    India or not allowed on the crop;
  - the sprayer tank size (Settings), for the amount per tank;
  - "Organic farming only" (Settings, or on the answer screen): no chemical product is shown;
  - "Is any of this near your field?" (bees, a pond, canal or well, cattle): safety warnings, and a product that is
    safer for bees and water life when there is a choice.
  Two more things come from outside the check: a **disease-risk warning** on Home from the farm's weather (published
  rules: Smith/Hutton for late blight, Mills for apple scab, 10-10-10 for grape downy mildew, a rule of thumb for the
  rest), and a **spray passport**: the record of every spray with the safe-to-harvest day, as a QR code a buyer can read
  with any phone camera and check at `/check-record` (any change to it is detected; it is self-reported).
  The photo has a **"Where we looked"** button that paints the model's evidence on the leaf; it was tested as an
  error warning and does not work as one, so it is only an explanation.
  The answer screen ends with **"What this advice is based on"**: the twelve inputs the engine can use, which of them
  this advice used, what each one changes, and what is *not* used (village and district only give the spray-time
  weather; irrigation, previous crop, fertiliser, variety and budget are not asked). The full table is in
  [docs/ADVICE_ENGINE.md](docs/ADVICE_ENGINE.md#what-the-advice-is-based-on).
- **Agronomist / admin**: the full dashboard, wizard, OCR/diagnosis detail, transition charts, soil
  trends, analytics, rules library, farmer lookup (`/app/admin/farmers/:id`) with "send advice", and a
  review queue (`/app/admin/review`) of low-confidence / unconfirmed / partial checks. Advice appears on
  the farmer's home screen.

## Offline

- `services/offline.ts` caches farms, checks, advisories, sprays, guides and expert notes; a network
  failure shows the last saved copy.
- `hooks/useOutbox.ts`: a crop check taken with no network is kept on the phone and sent
  automatically when the network returns.

## Languages

The picker offers every language that has a file in `app/src/i18n/locales/` (first launch, each name in
its own script); files load on demand and fonts for all 11 scripts are bundled. Only English is written by
hand. Everything else comes from a machine-translation provider, once, at build time: the result is plain
JSON in the app, so it works offline and the key never reaches a phone.

1. Copy `tools/i18n/.env.example` to `tools/i18n/.env` (git-ignored) and fill in **one** key:
   `BHASHINI_API_KEY` (Government of India, free, built for Indian languages) or `GOOGLE_TRANSLATE_KEY`
   (Cloud Translation API; the whole app is about 27,000 characters, so 10 languages fit the free tier).
2. Run `cd app && npm run i18n:translate`. It fills every missing sentence in Hindi, Kannada, Tamil,
   Telugu, Marathi, Bengali, Gujarati, Punjabi, Malayalam and Odia, keeps existing translations, saves after
   every batch (a rerun continues), and retries rate limits. After you add English text, run it again.

```bash
npm run i18n:translate -- --lang=ta,te                  # only some languages
node tools/i18n/translate.mjs review-export --lang=ta     # safety sentences → CSV for a native speaker
node tools/i18n/translate.mjs review-import --lang=ta --file=review-ta.csv
node tools/i18n/translate.mjs check                       # coverage + reviewed safety text
```

Placeholders such as `{{dose}}` and protected terms (product names, PHI…) are tokenised before
translation; a sentence that loses one is kept in English, so a translation can never change a dose.
`tools/i18n/glossary.json` maps terms to the local words farmers use. Have a native speaker check the
safety sentences (`review-export`) before a language goes to farmers. Farmers can tap "Wrong translation?"
on key screens (demo and local builds).

## Running the demo

1. Pick a language → Login → "Continue as Ramesh Gowda · Farmer" for the farmer app, or
   "Dr. Kavya Shetty · Agronomist" for the expert app. OTP demo code: `123456`.
2. **Run full demo** (top bar) walks the whole pipeline with sample data.
3. Farmer: Home → Check my crop → choose stage → "Use sample leaf" → Get advice. (With `dev:local` there are no sample buttons: upload a real leaf photo.)
4. Expert: Review queue → Advise farmer → log in as the farmer to see the message on Home.
5. Settings → Demo tools: reset data, simulate session expiry.

## Design system overview

Tokens are CSS variables in `src/styles/index.css` (light/dark), mapped in `tailwind.config.js`.
Fraunces (display) + Noto Sans / Noto Sans Devanagari / Noto Sans Kannada (body), bundled offline.
Chemical = slate, organic = moss, equal weight. Toxicity colours (red/yellow/blue/green) appear only in
the toxicity band. 48px minimum targets, 3px focus ring, reduced-motion respected, A−/A+ text sizes.

## Running the website against the local ML backend

The leaf photo and soil report can go to the models on this machine (nothing is hosted). Start the API with
`backend/start.sh`, then `cd app && npm run dev:local`. Uploads, analysis, the crop list and the **advice** are real; accounts, farms, learning content and the 3-year plan
stay mock. The advice (what is wrong, what to do today, doses for the farmer's field, safety, next steps, soil fixes)
comes from a rule-based decision engine over a knowledge base for all 105 classes the model can name (the app offers 23
crops, 87 of those classes), with optional
Gemini translation. The knowledge base is a **draft until an agronomist reviews it**; the app says so on every advice
screen. Use real photos: the bundled sample buttons are hidden in this mode. See [backend/README.md](backend/README.md)
and [docs/ADVICE_ENGINE.md](docs/ADVICE_ENGINE.md).

**Soil report flow.** Upload the report as a camera photo, a scan or a PDF (JPG, PNG, WebP, HEIC, TIFF, PDF).
Local OCR reads pH, EC, organic carbon, N, P and K (converting ppm, kg/acre, µS/cm etc.), and the next page shows
the report next to a form: values it is sure of are filled in, doubtful ones are highlighted with a reason, and
anything it could not read is left empty. The farmer completes or corrects the form, leaves empty what is not on
the report, and confirms. The confirmed values are then stored in a fixed, model-ready format
(`GET /api/analysis/{id}/soil/model-input`); no soil model uses it yet.
Sample files to try: `images_test/soil_cards/` (PNG, PDF, a tilted photo, and a smudged card that should come back
mostly empty). The demo SVG cards in `app/public/samples/` are mock-mode only; the app does not accept SVG uploads.

## Connecting a real backend

Layering: **component → hook → service interface → adapter**. Components never import `src/mock` or
call fetch (checked with grep). The adapter is chosen once in `src/services/index.ts` from
`VITE_DATA_SOURCE` (`mock` | `local` | `device` | `http`; `local` = real uploads/analysis, mock for the rest, see `src/services/source.local.ts`; `device` = production, see "Production" and `src/services/source.device.ts`). Base URL: `VITE_API_BASE_URL` (used only in `app/src/services/http`). For FastAPI, export
`openapi.json` into `contracts/` and run `npm run api:types` (see `contracts/README.md`).

To connect a backend, implement the methods in `src/services/http/index.ts` (each has a TODO). For each
method: call your API, then `decode(Schema, raw, mapper)` so malformed data becomes an
`INVALID_RESPONSE` error. If your API shape differs, change only `schemas/` and `mappers/`.
Every method must reject with `AppError` (`src/services/errors.ts`).

| Interface | Must return (types in `src/types`) |
| --- | --- |
| `AuthService` | `OtpChallenge` from requestOtp/register; `Session` from verifyOtp/refresh/loginAsDemo; `User \| null` from getCurrentUser. Token storage (cookie or bearer via `tokenStore`) is private to the adapter. Emit `sessionEvents.emitUnauthorized()` on 401 (done by `http/client.ts`). |
| `ProfileService` | `Profile`, `DataExport` |
| `FarmService` | `Paginated<Farm>`, `Farm`, `Crop[]`, `Region[]`, `SeasonTimelineItem[]` |
| `UploadService` | Built with `createUploadService(transport)` – supply a multipart or pre-signed-URL transport; resolves `UploadRef`, reports progress, supports abort. **Implemented** (multipart to the local API). Accepts JPG, PNG, WebP, HEIC, TIFF and PDF for soil cards (HEIC/TIFF are recognised by file extension when the browser gives no type); photos are shrunk before sending. |
| `AnalysisService` | `submit → {jobId}`, `getStatus → AnalysisJobStatus` (queued / processing(stage, progress) / completed(parts) / failed(error) / cancelled), `getResult/get/confirmSoil → AnalysisResult` (partial results via `soilError`/`diagnosisError`), `list → Paginated<AnalysisSummary>`. **Implemented** against the local API; `confirmSoil` takes only the values the farmer typed (a missing parameter means "not on my report"). |
| `SoilService` | `Paginated<SoilReport>`, `SoilReport \| null`, `SoilTrend`, `SoilComparison` |
| `AdvisoryService` | `DualAdvisory` with doses already computed for the requested area, using the farmer's sprays, next picking, tank size and product at home when given; `{saved}`; `AdvisoryReport` (`url` or `unavailable` → print fallback); `ShareMessage`; `Product[]` (the product list) and `ProductIdentity` (what is on a pack). **Implemented** against the local API. |
| `TransitionService` | `TransitionPlan` (years, ROI, break-even, yield, SOC, seasons) for a speed; `SeasonTask` |
| `TreatmentService` | `Paginated<Treatment>` with status and harvest-safe date computed; `HarvestSafeResult`; `PhiAlert[]`; `setOutcome` stores "did it help?" (better / same / worse) on a done spray |
| `LearnService` | `Paginated<ArticleSummary>`, `Article`, `GlossaryTerm[]`, `MythFact[]`, `QuizQuestion[]`, `QuizAnswerResult` |
| `ChatService` | `ChatMessage[]`, `ChatMessage`, `Helpline[]`, `ExpertNote[]`; `reportTranslation` |
| `WeatherService` | `WeatherReport` |
| `AdminService` | `Paginated<FarmerSummary>`, `AdminAnalytics`, `Paginated<RuleEntry>`, `FarmerDetail`, `Paginated<ReviewItem>`, `ExpertNote` (sendAdvice) |
| `DemoService` | Return empty lists / no-ops in production. |

Content methods receive `lang` and return `contentLang` (the language actually served). Lists accept
`page`, `pageSize`, `search`, `sort` and filters. All agronomic maths (dose per area, dilution, PHI,
ROI, SOC, transition shares) lives in the service; `src/mock/engine/` is deleted with the mock.
When `http` is complete, delete `app/src/mock/` and its import in `src/services/index.ts`.

## Tests

`app/src/test/services.test.jsx` renders a page against the mock services, swaps in a fake
`AnalysisService` with no component change, checks the uniform error state, checks Zod boundary
validation and checks dose scaling with acreage, and renders the farmer home (harvest alert + expert message).
`app/src/test/production.test.jsx` covers the production build: spray-timing rules, geocoding, the live
weather report, the photo check, the on-phone store (empty start, no data loss across versions), each
phone seeing only its own checks, the setup screen and the blurry-photo warning.
`app/src/test/advisory.test.jsx` renders the answer screen from decision-engine fixtures, including the spray history,
the picking date and a product at home; `app/src/test/history.test.jsx` covers stored sprays, "did it help?" and the
advice request the app posts.

> Demo data – not for real agricultural use. Always consult your local Krishi Vigyan Kendra or
> agriculture officer.
