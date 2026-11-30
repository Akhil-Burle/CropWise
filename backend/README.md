# backend/ – local ML API

FastAPI service that carries the farmer's **leaf photo** and **soil card** from the website to the
ML models and returns the result. Everything runs on this machine: no hosted services, binds to
`127.0.0.1` only, files are stored under `backend/storage/` (git-ignored).

```
Browser ──/api──▶ Vite proxy ──▶ FastAPI (:8000) ──▶ job queue (1 worker) ──▶ LeafClassifier (the CNN)
                                      │                                    └─▶ SoilCardReader (local OCR)
                                      ├─ storage/uploads, storage/analyses
                                      └─ advisory engine ──▶ knowledge base (data/*.json) ──▶ optional Gemini translation
```

## Run it

```bash
# once: install the API dependencies into the ML virtualenv (it already has PyTorch).
# This includes the soil-report OCR (RapidOCR + ONNX Runtime), PDF and HEIC support; no model downloads.
ml/.venv/bin/python -m pip install -r backend/requirements.txt

# terminal 1 – API (loads the CNN checkpoint, then listens on 127.0.0.1:8000)
backend/start.sh

# terminal 2 – website talking to it
cd app && npm run dev:local        # http://localhost:5173
```

Check it: `curl localhost:8000/api/health` shows the loaded leaf model, run id and device, and the soil reader
(`rapidocr-pp-ocrv6`, or `unavailable` with the reason in `soilDetail`).

Try the soil flow: upload a file from `images_test/soil_cards/` as the soil card in the website, or with curl:
`curl -F kind=soil_card -F file=@images_test/soil_cards/soil-card-hassan.pdf localhost:8000/api/uploads`.
Interactive docs: http://127.0.0.1:8000/docs

## What the website does

`VITE_DATA_SOURCE=local` (the `dev:local` script) sends **uploads and analysis** to this API and keeps
everything else (login, farms, learning content) on mock data. See `app/src/services/source.local.ts`.
The browser always calls `/api/...`; the Vite dev/preview server forwards it to `http://127.0.0.1:8000`
(override with `CROPWISE_API_URL`), so there is no CORS.

In this mode:

- **Crop picker** lists every crop the loaded model can diagnose (`GET /crops`), not the 3 demo crops.
  If the API is unreachable it falls back to the demo list.
- **Soil report review.** After upload and analysis, the farmer lands on a review page: the report image with the
  OCR's boxes highlighted next to a form. Read values are filled in, doubtful ones are highlighted with a reason,
  unreadable ones are empty. Empty boxes may stay empty ("not on my report"); at least one value is required.
  PDFs, HEIC and TIFF files get a JPEG preview. Photos up to 25 MB are accepted (they are shrunk before sending).
- **Sample buttons are hidden.** The bundled samples are SVGs the model cannot read; use real photos
  (for example from `ml/data/processed/releases/<release>/imagefolder/test/`).
- **Advice comes from the decision engine** (`GET /analysis/{id}/advisory`, see
  [docs/ADVICE_ENGINE.md](../docs/ADVICE_ENGINE.md)). It covers all 105 classes the model can name; the served setup
  offers 23 crops (87 classes), without lemon and malabar spinach. The old demo
  engine only answers for the seeded demo analyses that the backend does not know.
## Endpoints (prefix `/api`)

| Method & path | Purpose |
| --- | --- |
| `GET /health` | model, run id, device, soil reader, knowledge-base status (`draft` / `reviewed`), translation (`gemini` / `off`) |
| `GET /crops` | crops the loaded model can diagnose (the website's crop picker uses this) |
| `POST /uploads` | multipart `kind` (`leaf` \| `soil_card` \| `label`, a pesticide pack) + `file` → `UploadRef`. File type is checked from the bytes, not the browser's header |
| `GET /uploads/{id}/file` | the stored upload as sent |
| `GET /uploads/{id}/preview` | first page of a PDF / HEIC / TIFF as a JPEG a browser can show |
| `GET /uploads/{id}/card` | the upright page of a soil report that the OCR highlight boxes refer to |
| `POST /analysis` | `AnalysisInput` → `{jobId}` (202). `extraLeafUploadIds` (up to 2) adds more leaf photos; the model's answers are averaged |
| `GET /analysis/jobs/{jobId}` | `queued` / `processing(stage, progress)` / `completed(parts)` / `failed(error)` / `cancelled` |
| `GET /analysis/jobs/{jobId}/result` | `AnalysisResult` |
| `POST /analysis/jobs/{jobId}/cancel` · `/retry` | cancel, or re-run with the same input |
| `GET /analysis` · `GET /analysis/{id}` · `DELETE /analysis/{id}` | history |
| `PUT /analysis/{id}/soil` | the farmer's final answer for the review form (range-checked). A parameter left out means "not on my report"; at least one value is required |
| `GET /analysis/{id}/soil/model-input` | the confirmed values in the fixed form a soil model will consume (409 until confirmed) |
| `GET /analysis/{id}/advisory` (the answer also carries `inputs`: every input the engine can use and whether this advice used it; see [docs/ADVICE_ENGINE.md](../docs/ADVICE_ENGINE.md#what-the-advice-is-based-on)) | the decision engine's advice: headline, recommendation, doses for the field, safety, next steps, soil fixes. Query: `lang`, `area`, `areaUnit` (default: what the farmer entered), `spread` (`few` \| `some` \| `most`: how much of the field is affected) |
| `POST /analysis/{id}/advisory` | the same advice using what the farmer added on the phone. Body (all optional): `area`, `areaUnit`, `spread`, `harvestInDays`, `tankL`, `ownProduct` (a product id), `organicOnly` (no chemical is shown), `nearby` (`bees`, `water`, `livestock`: safety warnings and a safer product when there is a choice), `sprays` (`[{product, chemicalId?, type: chemical\|organic, daysAgo, outcome?: better\|same\|worse}]`). Query: `lang` |
| `GET /products` | the chemical products the advice knows (id, name, active, FRAC/IRAC group, waiting period, toxicity colour) |
| `POST /products/identify` | which product is on a pack: `{uploadId}` (a `label` upload, read by the local OCR) or `{text}`, with `cropId`. Answers `matched`, `strength_differs`, `banned`, `restricted`, `not_listed` or `unreadable`, with one sentence for the farmer |
| `GET /analysis/{id}/attention` | the leaf photo with the model's evidence painted on it (Grad-CAM, JPEG, made on first request). 404 when the check had no leaf photo |
| `POST /risk` | `{cropId, hours: [{time, tempC, rhPct, rainMm}], now}` (the farm's weather, last 2 days and next 3, local clock) → `none` / `moderate` / `high`, `recent` / `now` / `coming`, the numbers behind it, and the rule's citation. Rules in `advisory/data/disease_risk.json` |
| `POST /passport` | `{farmerName, place, cropId, area, areaUnit, sprays[]}` → the spray record as text with a check code, the safe-to-harvest day, a QR code (SVG data URI) |
| `POST /passport/verify` | `{text}` → is this record exactly as this server issued it? (HMAC; the key is `storage/passport.key`) |
| `POST /advisory/{advisoryId}/save` | marks the analysis as saved (`advisoryId` is `adv-<analysisId>`) |
| `GET /advisory/{advisoryId}/share?lang=` | plain text for WhatsApp, in the farmer's language when translation is on |

Payload shapes live in `cropwise_api/schemas.py` and mirror `app/src/services/schemas/`. FastAPI validates
every response against them. The exported spec is `contracts/openapi.json`; regenerate with
`curl localhost:8000/openapi.json | python3 -m json.tool > contracts/openapi.json`.

## How a diagnosis is produced

1. Upload bytes are verified (real image/PDF, size cap) and stored.
2. A job runs through the stages the UI already shows: `cleaning` → `reading_soil` → `analysing_leaf` → `matching_protocols`.
   One worker thread runs jobs in order, so the machine is never asked to run two inferences at once.
3. The served setup (`ml/configs/cnn_serving.json`) runs the ConvNeXt-Tiny model on the photo and on its mirror
   images and averages the probabilities. It drops the classes of crops the app does not offer (lemon, malabar
   spinach) and rescales the rest; the result is exactly what `ml/src/evaluation/ensemble.py` measured.
   It returns a probability for every remaining class. `diagnosis.py` then uses the **crop the farmer selected**:
   the disease is always chosen among that crop's classes. They are renormalised when the model puts at least
   `CROPWISE_MIN_CROP_MASS` (0.20) of its probability on that crop. Below that (the photo does not look like that
   crop to the model, or the wrong crop was picked) they are not, so the confidence stays low, the answer is "not
   sure" and a plain note says the photo does not look much like that crop. Measured on real-world validation photos,
   this is more accurate than answering for the crop the photo looks like (ml/results/CNN_TRAINING_LOG.md section 18).
   Only a crop the model has no classes for is diagnosed over all classes, and the result then carries the crop the
   photo looks like. Nothing is rejected: a photo that is not a leaf simply comes back with a low
   confidence (under `CROPWISE_CONFIDENCE_THRESHOLD`, 0.70), which the UI shows as "not sure, ask an expert". The advice engine also answers "not sure" for classes the model is often wrong about, even when it is confident (`advisory/data/class_reliability.json`, see [docs/ADVICE_ENGINE.md](../docs/ADVICE_ENGINE.md)).
4. With extra leaf photos (`extraLeafUploadIds`), the model runs on each photo and the probabilities are averaged before
   step 3's crop rule. The diagnosis then carries `photoCount` and `photosAgree` (each photo alone gives the same answer);
   photos that disagree are never "sure". A simulation of the gain is in ml/results/CNN_TRAINING_LOG.md section 20.
5. Each diagnosis carries `modelId` and `runId` so results stay traceable to a checkpoint.

Partial results work as the UI expects: if only one of leaf/soil succeeds the analysis completes with
`soilError` or `diagnosisError`; if neither does the job `failed`s (for example an unreadable soil card with no leaf photo).

## How a soil report is read

Upload a photo (camera or gallery), a scan or a PDF. `ml/soil/` then reads it entirely on this machine:

1. **Load.** JPEG (incl. Android MPO), PNG, WebP, HEIC/HEIF (iPhone), TIFF (multi-page scans) and PDF. Camera
   orientation (EXIF) is applied. A PDF with a text layer is read exactly from that text; a scanned PDF is
   rendered and OCR'd. Up to `CROPWISE_OCR_MAX_PAGES` pages (4) are read and the best page is shown.
2. **Straighten.** Photos taken at an angle are levelled, and sideways or upside-down cards are rotated upright
   (the orientation with the most recognisable parameters wins). Dark or washed-out photos get a contrast lift.
3. **OCR.** [RapidOCR](https://github.com/RapidAI/RapidOCR) with the PP-OCR models: the PaddleOCR model family on
   ONNX Runtime, CPU only, ~2 s per page. The models are inside the pip wheel, so nothing is downloaded or sent
   anywhere. (PaddleOCR itself needs PaddlePaddle, which has no wheel for current Python versions.)
4. **Extract.** `parser.py` is layout-independent. It finds parameter names (pH, EC / electrical conductivity,
   organic carbon, N, P, K, with common spellings and a few Hindi/Kannada words), then the value that belongs to each:
   inline (`pH : 6.8`), in the same table row, under the name (column-style tables), or in the column headed
   "Test value / Result". It ignores normal ranges, ratings, serial numbers, dates, method codes (`P2O5`, `1:2.5`)
   and fertiliser advice. It also reads the sampling date and the lab name.
5. **Normalise units** to what the app uses (N, P, K in kg/ha; EC in dS/m; OC in %): ppm / mg/kg, kg/acre, lb/acre,
   mg/100 g, µS/cm, mS/m and g/kg are converted, and organic matter is turned into organic carbon when that is all the
   report has. Anything converted or assumed is flagged for the farmer.
6. **Decide what to fill.** A value is filled in only if it is read with at least `CROPWISE_OCR_FILL_MIN_CONFIDENCE`
   (0.50) and is possible for soil. Anything else is left **blank** with a reason (`not_found`, `unreadable`,
   `low_confidence`, `ambiguous`, `out_of_range`, `unit_unclear`, ...), and the box where it was seen is highlighted on
   the card. Filled values below 0.75 confidence, or with a flagged reason, are marked "please check".

The website's review screen shows the card image with these highlights next to a form. Boxes the OCR could not fill
are empty, each with its reason; the farmer completes or corrects them, leaves empty what is not on the report, and
confirms (`PUT /analysis/{id}/soil`).

### What the OCR output looks like (read this before building the soil model)

The same soil data exists in three shapes, from rawest to ready-to-use. **A soil model should consume stage 3.**

| Stage | What it is | Where to get it | Exists when |
| --- | --- | --- | --- |
| 1. Reader output | what the OCR extracted, nothing decided yet | `record["soil"]` in `backend/storage/analyses/<id>.json` | right after the `reading_soil` step |
| 2. Review result | stage 1 + units, status, ranges, "please check" flags; this is what the website shows | `GET /api/analysis/{id}` → `soil` | right after the step (and after confirming, with the farmer's answers applied) |
| 3. **Model input** | the farmer-confirmed values in fixed units with provenance | `GET /api/analysis/{id}/soil/model-input` (also `record["soilModelInput"]`) | only after the farmer confirms the form (`409` before that) |

All numbers below are real output from the demo cards in `images_test/soil_cards/` (Hassan: clean; Kolar: smudged).

#### Stage 1: reader output (`record["soil"]`)

```json
{
  "readings": {
    "pH": { "value": 5.9,  "confidence": 1.0,   "region": [0.586, 0.4313, 0.0651, 0.0361], "reason": null },
    "EC": { "value": 1.86, "confidence": 0.999, "region": [0.5789, 0.4817, 0.083, 0.035],   "reason": null }
  },
  "labName": "District Soil Testing Laboratory, Hassan",
  "sampleDate": "2026-09-22",
  "engine": "rapidocr-pp-ocrv6",
  "pages": 1,
  "error": null
}
```

(Shortened to two of the six readings. `readings` has an entry for each parameter the report mentions. In Python this is
`SoilCardResult` / `SoilReading` in `ml/base.py`.) On the smudged Kolar card the same fields come back unfilled, with the
text location still known:

```json
"pH": { "value": null, "confidence": 0.866, "region": [0.5839, 0.4313, 0.068, 0.0376], "reason": "unreadable" }
```

| Field | Type | Meaning |
| --- | --- | --- |
| `readings.<key>.value` | number or `null` | value already converted to the app's unit (below). `null` = not filled in (see `reason`) |
| `readings.<key>.confidence` | 0-1 | OCR confidence of the number (`1.0` for a digital PDF's own text). It can be high while `value` is `null` (the text was seen but is not a usable number) |
| `readings.<key>.region` | `[x, y, w, h]` or `null` | box of the number on the card image, as fractions of its width/height |
| `readings.<key>.reason` | string or `null` | why it needs checking, see the reason codes below |
| `labName`, `sampleDate` | string / ISO date or `null` | read from the report; `null` when absent or unreadable |
| `engine`, `pages` | string, int | OCR engine used, pages read |
| `error` | object or `null` | set (with `code: "UNREADABLE_SOIL_CARD"`) when nothing usable was found; then `readings` is empty |

#### Stage 2: review result (`AnalysisResult.soil`)

One entry of `soil.values` (always all six, in the order pH, EC, OC, N, P, K; a parameter that was not found is
present with `value: null`):

```json
{ "key": "pH", "value": 5.9, "unit": "", "status": "deficient", "statusLabel": "Acidic",
  "range": { "low": 6.5, "high": 7.5 }, "confidence": 1.0,
  "needsReview": false, "reviewReason": null,
  "region": { "x": 0.586, "y": 0.4313, "w": 0.0651, "h": 0.0361 } }
```

A value the OCR could not read:

```json
{ "key": "pH", "value": null, "unit": "", "status": null, "statusLabel": null,
  "range": { "low": 6.5, "high": 7.5 }, "confidence": 0.866,
  "needsReview": true, "reviewReason": "unreadable", "region": { "x": 0.5839, "y": 0.4313, "w": 0.068, "h": 0.0376 } }
```

Around `values`: `{ "id", "farmId", "sampleDate", "labName", "cardImageUrl", "source": "ocr" | "manual", "confirmed": false }`.
Once the farmer confirms, their answers replace the OCR values here and `needsReview` is cleared for every field that
has a value.

#### Stage 3: model input (`GET /api/analysis/{id}/soil/model-input`)

A card that was read cleanly and confirmed unchanged:

```json
{
  "schemaVersion": 1,
  "analysisId": "an_d09807815b84409baf98261bc7bdfc9c",
  "farmId": "farm-1",
  "cropId": "tomato",
  "growthStage": "flowering",
  "sampleDate": "2026-09-22",
  "features": { "pH": 5.9, "EC": 1.86, "OC": 0.52, "N": 312.0, "P": 28.6, "K": 168.0 },
  "units":    { "pH": "", "EC": "dS/m", "OC": "%", "N": "kg/ha", "P": "kg/ha", "K": "kg/ha" },
  "status":   { "pH": "deficient", "EC": "excess", "OC": "sufficient", "N": "sufficient", "P": "excess", "K": "sufficient" },
  "provenance": {
    "pH": { "origin": "ocr", "confidence": 1.0 },   "EC": { "origin": "ocr", "confidence": 0.999 },
    "OC": { "origin": "ocr", "confidence": 0.998 }, "N":  { "origin": "ocr", "confidence": 0.996 },
    "P":  { "origin": "ocr", "confidence": 0.999 }, "K":  { "origin": "ocr", "confidence": 1.0 }
  },
  "complete": true,
  "source": "ocr",
  "ocrEngine": "rapidocr-pp-ocrv6",
  "confirmedAt": "2026-11-07T12:53:33+00:00"
}
```

A smudged card where the farmer typed pH, N and K and left the rest empty ("not on my report"):

```json
{
  "schemaVersion": 1, "analysisId": "an_…", "farmId": "farm-1", "cropId": "tomato", "growthStage": "flowering",
  "sampleDate": null,
  "features": { "pH": 6.4, "EC": null, "OC": null, "N": 230.0, "P": null, "K": 180.0 },
  "units":    { "pH": "", "EC": "dS/m", "OC": "%", "N": "kg/ha", "P": "kg/ha", "K": "kg/ha" },
  "status":   { "pH": "deficient", "EC": null, "OC": null, "N": "deficient", "P": null, "K": "sufficient" },
  "provenance": {
    "pH": { "origin": "farmer_edited", "confidence": null }, "EC": { "origin": "missing", "confidence": null },
    "OC": { "origin": "missing", "confidence": null },       "N":  { "origin": "farmer_edited", "confidence": null },
    "P":  { "origin": "missing", "confidence": null },       "K":  { "origin": "farmer_edited", "confidence": null }
  },
  "complete": false, "source": "manual", "ocrEngine": "rapidocr-pp-ocrv6", "confirmedAt": "2026-11-07T12:53:33+00:00"
}
```

| Field | Type | Meaning |
| --- | --- | --- |
| `schemaVersion` | int | `1`. Bumped if a field is renamed or its meaning changes; check it before reading |
| `analysisId`, `farmId`, `cropId`, `growthStage` | strings | context from the farmer's form. `cropId` is the crop the leaf photo was diagnosed as (e.g. `tomato`), or the crop the farmer picked if there was no leaf photo; `growthStage` is `vegetative` \| `flowering` \| `fruiting` |
| `sampleDate` | ISO date or `null` | date the soil was sampled, from the report. `null` when it was not readable; it is **never** filled with today's date |
| `features` | `{pH, EC, OC, N, P, K: number \| null}` | the confirmed values. **`null` = unknown; do not treat it as 0.** Always all six keys |
| `units` | strings | fixed: pH has none, EC dS/m, OC %, N/P/K kg/ha. Values are already converted, never the card's own unit |
| `status` | `"deficient"` \| `"sufficient"` \| `"excess"` \| `null` | the app's rule-of-thumb rating of each value against the table below (`null` when the value is). For pH, `deficient` means acidic and `excess` alkaline |
| `provenance.<key>.origin` | enum | `ocr` (read from the report, untouched), `farmer_edited` (OCR found something, the farmer changed it), `farmer_entered` (OCR found nothing, the farmer typed it), `missing` |
| `provenance.<key>.confidence` | 0-1 or `null` | OCR confidence; only set when `origin` is `ocr` |
| `complete` | bool | all six values present |
| `source` | `"ocr"` \| `"manual"` \| `"mixed"` | `ocr` = every value untouched OCR; `manual` = no OCR value used; `mixed` = both |
| `ocrEngine`, `confirmedAt` | string | which reader produced it, and when the farmer confirmed |

Parameters, units, accepted range and the rating thresholds used for `status` (all in `cropwise_api/soil.py`):

| Key | Unit | Accepted range | `deficient` below | `excess` above |
| --- | --- | --- | --- | --- |
| `pH` | none | 0 - 14 | 6.5 | 7.5 |
| `EC` | dS/m | 0 - 20 | (none) | 1.0 |
| `OC` | % | 0 - 5 | 0.5 | (never: above 0.75 is still `sufficient`) |
| `N` | kg/ha | 0 - 2000 | 280 | 560 |
| `P` | kg/ha | 0 - 500 | 10 | 25 |
| `K` | kg/ha | 0 - 3000 | 110 | 280 |

Using it from a model:

```python
import httpx

payload = httpx.get(f"http://127.0.0.1:8000/api/analysis/{analysis_id}/soil/model-input").json()
assert payload["schemaVersion"] == 1

ORDER = ["pH", "EC", "OC", "N", "P", "K"]               # fixed feature order
x = [payload["features"][k] for k in ORDER]             # floats, None where unknown
observed = [v is not None for v in x]                   # mask: impute or ignore the rest
trusted = [payload["provenance"][k]["origin"] != "missing" for k in ORDER]
```

Notes for the model:

- Expect gaps. Many reports lack EC or OC, and unreadable cards lose values, so the model needs a policy for
  `null` (mask, impute, or a model that tolerates missing inputs). `complete` tells you when there are none.
- `status` is a fixed rule of thumb, not ground truth; do not use it as a training label.
- `provenance` is optional signal. A value the farmer typed by hand and an OCR value at 0.55 confidence are not equally reliable.
- Values are not clipped to "typical" ranges: anything inside the accepted range above passes, including unusual ones
  (those were flagged for the farmer as `unusual_value`, then confirmed by them).
- Where to hook the model in: `confirm_soil` in `cropwise_api/routes.py`, right after `soil_rules.model_input(...)`
  builds and stores the payload. Nothing calls a soil model today.

#### Reason codes (`reason` / `reviewReason`)

Whether the value is left empty depends on the code. The website shows a message for each in English, Hindi and Kannada.

| Code | Meaning | `value` |
| --- | --- | --- |
| `not_found` | the parameter is not on the report | empty |
| `unreadable` | the number is there but smudged or cut off | empty |
| `low_confidence` | read with less than 0.50 confidence (`CROPWISE_OCR_FILL_MIN_CONFIDENCE`) | empty |
| `out_of_range` | the number read is impossible for that parameter (a misread digit) | empty |
| `unit_unclear` | printed in a unit that cannot be converted (e.g. N as %) | empty |
| `ambiguous` | the report shows two different values for it | filled (the more confident one) |
| `unit_converted` | converted from ppm, kg/acre, lb/acre or mg/100 g | filled |
| `unit_assumed` | no unit was printed, so the usual one was assumed | filled |
| `decimal_repaired` | a pH like `68` was read as 6.8 | filled |
| `digits_repaired` | letters such as `O` or `l` were read as digits | filled |
| `from_organic_matter` | organic carbon was derived from organic matter (÷ 1.724) | filled |
| `unusual_value` | possible but unusual for soil | filled |

Any filled value with a code, or with confidence below 0.75, shows as "please check" on the form. After the
farmer confirms, none of this is left on the values: the confirmed number is the answer.

### Known limits

- Labels must be printed in Latin script (English). Kannada/Hindi-only labels are not recognised by the bundled
  model; bilingual cards work because the English label is read. Devanagari/Kannada digits are converted if read.
- Only the six parameters the app uses are extracted (not S, Zn, Fe, B, Mn, Cu).
- Handwritten values are not supported. Multiple samples in one report: the first matching value is used and
  flagged `ambiguous` if the report repeats a parameter with a different value.
- Accuracy was measured on 26 synthetic reports covering different layouts, units, camera conditions and file types
  (all 153 fields correct, none silently wrong) plus the three demo cards. That is not a measure of accuracy on real
  field photos; the review form exists because real ones will be worse.

## Swapping or adding a model
The API only knows the protocols in `cropwise_api/ml/base.py`:
- `LeafClassifier`: `info`, `labels` (`<crop>__leaf__<disease>`) and `predict(image) -> {label: probability}`.
- `SoilCardReader`: `read(bytes, mime) -> SoilCardResult` (raise `MlError("UNREADABLE_SOIL_CARD", …)` when unreadable). The built-in one is `ml/soil/reader.py` (`LocalSoilCardReader`); another OCR engine only needs to implement `OcrEngine` in `ml/soil/engine.py`.
A new CNN run is served by `ml/tune_serving.py`, which rewrites `ml/configs/cnn_serving.json` and the reliability table.
If the OCR packages are missing (or `CROPWISE_SOIL_READER=unavailable`), `UnavailableSoilReader` takes over: cards are
stored, the analysis reports `UNREADABLE_SOIL_CARD`, and the website offers manual entry of N, P, K, pH, EC, OC.
`/health` shows which reader is active and why.

## Settings (environment variables)

| Variable | Default | Meaning |
| --- | --- | --- |
| `CROPWISE_LEAF_MODEL` | `cnn` | the leaf model (`cnn` is the only one) |
| `CROPWISE_LEAF_SERVING` | `ml/configs/cnn_serving.json` (run 3, ConvNeXt-Tiny trained with real-world photos, horizontal flip at 288 px, 23 crops: `run3_tta_23crops_v1`, chosen on validation by `ml/src/evaluation/ensemble.py`) | which checkpoints and test-time views the API averages, and which crops it does not offer (`excluded_crops`: lemon, malabar spinach). Leave it unset for normal use. |
| `CROPWISE_LEAF_CHECKPOINT` | unset | one weights file, for experiments; overrides the serving config. Any CNN run from `ml/src/models/cnn/train.py` works: the architecture, input size and score temperature are read from the checkpoint |
| `CROPWISE_DEVICE` | `cpu` | `cpu`, `auto` (cuda > xpu > cpu), or an explicit torch device |
| `CROPWISE_CONFIDENCE_THRESHOLD` | `0.70` | below this the UI asks the farmer to consult an expert |
| `CROPWISE_MIN_CROP_MASS` | `0.20` | below this share on the selected crop, the answer stays within that crop but is not renormalised, so it is "not sure" |
| `CROPWISE_STORAGE_DIR` | `backend/storage` | uploads + analysis records |
| `CROPWISE_MAX_UPLOAD_BYTES` | 25 MB | per-file cap (the website shrinks photos before sending) |
| `CROPWISE_SOIL_READER` | `rapidocr` | `rapidocr` (local OCR) or `unavailable` (type values by hand) |
| `CROPWISE_OCR_MAX_PAGES` | `4` | pages of a PDF / multi-page scan that are read |
| `CROPWISE_OCR_FILL_MIN_CONFIDENCE` | `0.50` | below this a read value is left blank for the farmer |
| `CROPWISE_CORS_ORIGINS` | Vite dev/preview ports and `https://localhost` (the Android app) | only needed when the browser or app calls the API directly |
| `CROPWISE_PRELOAD_MODEL` | `1` | `0` loads the model on the first analysis instead of at startup |
| `CROPWISE_PORT` | `8000` | used by `start.sh` |
| `CROPWISE_GEMINI_API_KEY` (or `GEMINI_API_KEY`) | none | turns on translation of the advice into hi, kn, ta, te, mr, bn, gu, ml, pa, or. Without it the advice is served in English and says so |
| `CROPWISE_GEMINI_MODEL` | `gemini-3.5-flash-lite` | any Gemini text model that your key can use |
| `CROPWISE_TRANSLATE` | `auto` | `off` never calls Gemini, even with a key |

## Tests
```bash
cd backend && ../ml/.venv/bin/python -m unittest discover -s tests -v    # engine, knowledge base, API, translation checks
```
No model, network or Gemini key is needed: the translation tests use a fake HTTP layer.
`tests/dump_fixtures.py` rewrites the advisories that the web app's tests render.

## Not built yet
- Accounts/OTP, farms, treatments and learning content are still mock. In the phone build (`device`) farms and the spray
  history are kept on the phone and sent with each advice request; the backend stores no spray history.
- **Agronomist review of the advice.** The decision engine is complete, but the doses, waiting periods, toxicity
  colours and wording in `cropwise_api/advisory/data/` are a draft that nobody has signed off. `/health` reports
  `knowledge: "draft"` and every advice screen says so, until `data/sources.json` is marked `reviewed`.
- The 3-year organic transition plan still comes from the demo engine (illustrative numbers, mock farms).
- A soil model (the confirmed values are ready for it, see above), micronutrients, and non-English card labels.
- Translation needs a Gemini key and internet. It was tested against a fake service only, not the live one.
- Android app: the same code works once the app can reach the API (it needs the computer's LAN address
  as `VITE_API_BASE_URL` and the matching `CROPWISE_CORS_ORIGINS`); not wired or tested here.
- Job records live in memory, so a restart drops in-flight jobs. Finished analyses are stored on disk and survive.
