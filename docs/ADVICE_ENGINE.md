# Advice engine

How the results page gets its words, doses and next steps. Code: `backend/cropwise_api/advisory/`.
Data: `backend/cropwise_api/advisory/data/*.json`. Tests: `backend/tests/`.

## Principle

The CNN only says *what the leaf looks like* (crop, disease, confidence). It does not decide what to do.
Decisions come from **rules over a knowledge base**, so every dose, waiting period and sentence can be traced to a
line in a data file that an agronomist can read and correct. A language model never writes advice. Gemini is used
only to *translate* finished English sentences, and every translated sentence is checked in code (see below).

```
CNN       ─▶ crop, disease, confidence, close alternatives (averaged over up to 3 leaf photos)
Farmer    ─▶ crop, stage, area, "how much of the field has this"                     ┐
Phone     ─▶ earlier sprays (product, days ago, did it help), next picking (a date),  │
             sprayer tank size, a pesticide already at home (pack photo or list),     ├─▶ engine.py ─▶ advisory (English)
             organic farming only, what is near the field (bees, water, animals)      │
Soil card ─▶ confirmed N, P, K, pH, EC, OC                                            │        │
Knowledge base (data/*.json) ────────────────────────────────────────────────────────┘        │
                                                                    translate.py (optional) ◀──┘─▶ farmer's language
```

## What the advice is based on

This is the complete list. The decision engine reads these twelve inputs and no others. Each advisory carries an
`inputs` list saying which of them *this* advice used, and the app shows it on the answer screen under **"What this
advice is based on"**, with what each input changes. An input the farmer has not given is skipped, never guessed.

| Input | Where it comes from | What it changes | If it is missing |
| --- | --- | --- | --- |
| Crop | the farmer's field | which diseases and products are possible; products never offered on some crops (sulphur on gourds, copper on peach, mancozeb on guava, chlorothalonil on leafy crops, any spray on malabar spinach) | required |
| Growth stage | the check | spray water per acre (70%, 85%, 100% of the crop's volume); "pick ripe fruit first" when fruiting | required |
| Field size | the check, or the answer screen | total amount, water and number of tanks | required |
| Leaf photos (1 to 3) | the check | what the problem is, and how sure we are; photos that disagree are never "sure" | a soil-only advice, no spray |
| How much of the field | the answer screen | organic first, or spray now | treated as "not known": fast-moving diseases still spray today |
| Soil health card (confirmed values) | the check, then the review form | the soil advice and its reasons; unconfirmed values are ignored | no soil advice |
| Earlier sprays (product, days ago, did it help) | *My sprays* and the sprays marked done | season limit, resistance group, earliest next chemical spray, waiting period still running, failed products dropped, organic spray that failed means "spray today" | no history assumed |
| Next picking (a day, or a date) | the answer screen | products whose waiting period runs past it are not offered | no limit |
| A pesticide at home | the answer screen | whether it fits this problem, crop, picking date and history; used when it fits | the engine's own first choice |
| Sprayer tank size | Settings | the amount to mix per tank, and the number of tanks | a 16 litre knapsack is assumed, and the panel says so |
| Organic farming only | Settings, or the answer screen | no chemical product is shown (`chemicalUnavailableReason: organic_only`); the recommendation is organic, "spray today" for fast diseases | off: both options are shown |
| Near the field: bees, water, animals | the answer screen | warnings on the chemical card; a product that is not dangerous to bees or water life is put first when there is a choice (sulphur before abamectin for mites; no alternative for whitefly, so thiamethoxam stays with a strong warning); animals: keep out for the re-entry hours, no feeding of leaves or grass for the waiting period | no extra warnings |

**Not used by the advice, even though the app has or could have the data:**
- the village and district. They only give the weather on Home: the spray time (rain, wind, heat) and the disease-risk warning (see *Warning before the disease shows up*). Neither is part of the advice for a leaf check;
- the weather forecast itself, for the same reason;
- the crop variety, the sowing date, irrigation, the previous crop, fertiliser use, the farmer's budget and local
  availability of a product. The app does not ask for them yet.

The app says this in the same panel. Two of them are left out on purpose: the sowing date would only duplicate the growth stage
the farmer already gives, until there is a reviewed crop calendar for each of the 23 crops to turn it into something
else; variety and previous crop change nothing in the knowledge base today, so asking would only look thorough.

**What can never change the answer.** None of the optional inputs unlocks a chemical. When the diagnosis is not trusted,
the plant looks healthy, the crop takes no sprays, or the farmer farms organically, no chemical is shown, whatever else
was given. They can only make the advice more careful or swap in an equally suitable product.

## The answer screen

The advice above is long: a diagnosis, two ways to treat, safety, dates, soil and notes. The farmer's screen
(`app/src/farmer/FarmerAnswer.jsx`) shows it in three layers, so that a farmer reading on a small phone in the field
gets the point in a few seconds:

1. **The verdict, the whole first screen.** The leaf photo (with a "Where we looked" button), how sure we are, what is
   wrong, and **one sentence on what to do** (the first sentence of the recommendation in large type, the rest smaller).
   Read aloud and Retake sit under it. When we are not sure, this is a warning box with a Call button and a Retake
   button instead, and nothing else competes with it.
2. **What to do today.** Organic way and chemical way are **two tabs, one shown at a time**, never both stacked. The
   tab the advice leans to is open first. Each tab shows the product, the amount for the field in a highlighted chip,
   when and how often. The chemical tab keeps the safety steps and the safety promise before the dose, and puts the waiting
   period before harvest first, in red.
3. **Everything else, closed until asked for:** *Make this advice fit your field* (next picking, a pesticide at home, organic
   only, what is near the field, with a count of how many of these you gave), *What to do in the next days*, *What to watch,
   and when to call*, *Your soil*, *About this problem*, then *What this advice is based on* and *See all details*.

How much shorter, at 360 px width and the same photos: a tomato early blight answer was 6,700 px tall and is 3,200 px;
a healthy answer was 3,900 px and is 1,800 px; a "not sure" answer was 4,300 px and is 2,000 px. The verdict is the first 700 px.
Nothing was removed from the advice: the draft banner, the doses, the safety gear, the toxicity colour and the
waiting period are all still there; only what the farmer does not need first moved into a closed section.

## Where the model looked (`attention.py`, `GET /analysis/{id}/attention`)

The farmer can tap **Where we looked** on the photo. The picture shows the whole photo, darkens the edge the model
never sees (it looks at a centre crop), and paints in yellow to red where the evidence for the answer is strongest. It is
Grad-CAM (Selvaraju et al. 2017) on the last feature map of the served ConvNeXt-Tiny, for the class that was answered,
made on the first request (about 0.4 s on the laptop CPU) and kept next to the upload.

It is an explanation, and it changes nothing. Before using it for anything more, it was tested against real errors
(`ml/src/evaluation/attention_check.py`, log section 21): on 566 real-world validation photos the attention statistics
(how concentrated the map is, how much of it lies on plain background, how much at the frame) predict a wrong answer no
better than chance (AUC 0.51, 0.52 and 0.55; 0.5 is chance), and on 900 TriCrop-Field photos they are weak and inconsistent
(0.50, 0.42, 0.44), while plain confidence reaches 0.79 and 0.76. So the app does **not** turn "the model looked at the
background" into a warning: that was tested and does not work. The picture is there so the farmer can see what the
answer is based on, and can notice if the computer is looking at the wrong thing.

## Warning before the disease shows up (`risk.py`, `POST /risk`)

Home shows a **disease risk** line for the farm's crop, from the weather. The phone fetches the farm's hourly
temperature, humidity and rain (the last two days and the next three, Open-Meteo, as it already did for the spray window),
sends it to the backend, and the backend applies one rule from `data/disease_risk.json` and answers `none`,
`moderate` or `high`, `recent`, `now` or `coming`, with the numbers behind it. A high risk also schedules a reminder
for 7 AM the next morning (Android; the web build shows only the card).

| Rule | Crops | The rule | Source |
| --- | --- | --- | --- |
| Late blight | potato, tomato | **High**: two days in a row, each with a minimum temperature of at least 10 °C and at least 11 hours of humidity at 90% or more (the Smith period). **Moderate**: the same with at least 6 hours (the Hutton criteria). | Smith (1956) and Hutton, UK; widely used to time late blight sprays |
| Apple scab | apple | A wet spell (humidity at 90% or more, or rain) at least as long as the table needs for its mean temperature: 6 hours at 16 to 24 °C, 7 at 14 to 15 °C, 8 at 12 to 13 °C, 11 at 10 °C, 28 at 4 °C, nothing below 1 °C. **High**: the spell is long enough; **moderate**: three quarters of it. | Mills table revised by MacHardy and Gadoury, as amended by Stensvand et al. 1997, as printed by Penn State Extension |
| Grape downy mildew | grape | At least 10 mm of rain in a day and a mean temperature of at least 10 °C. **Moderate**: one such day (start scouting); **high**: two in a row. | The 10-10-10 rule (Michigan State University Extension). The model cannot diagnose this disease, so the card sends the farmer to an expert |
| General | every other crop | Three days in a row with at least 10 wet hours and a mean temperature of 15 to 30 °C. Only ever **moderate**. | A rule of thumb, not a published model, and labelled as one |

What the rules cannot do. Leaf wetness is not forecast, so "wet" is read from the humidity (and the rain, where noted); that
over-calls in a dewy valley and under-calls under a drip line. The published rules come from the UK, the US and
Europe, and none was checked against disease in Indian fields. The card says so, in the farmer's language, under
"More to do, and why we say this". The late blight rule's temperature floor (10 °C) is always met in the Indian lowlands, so there
the humidity alone decides; `risk.py` does not invent a heat ceiling the published rules do not have. A crop with no
rule of its own gets the general rule. Without internet, or without the server, the card is not shown.

Tests: `backend/tests/test_risk.py` (every rule, the edges of the day, a spell in the past or coming).

## The spray passport (`passport.py`, `POST /passport`, `POST /passport/verify`)

*My sprays* and the More menu lead to **Spray passport**: the farm's spray record, the safe-to-harvest day, and a QR code
that holds the whole record as plain text with a check code, so that a buyer, a mandi agent or an organic certifier
can read it with any phone camera and no app.

```
CROPWISE SPRAY RECORD
Farmer: Ramesh Gowda, Hosahalli, Kolar, Karnataka
Crop: Tomato, 2 acres
Issued: 1 Dec 2026
Status: NOT safe to harvest before 8 Dec 2026
Sprays (newest first):
1. 1 Dec 2026 - Mancozeb 75% WP (chemical), wait 7 days, safe from 8 Dec 2026
2. 28 Nov 2026 - Neem oil (organic)
Self-reported by the farmer. The check code shows this record was not changed after it was issued.
Check: BVJU-SS4U-J2XO
```

- **The waiting periods come from the knowledge base**, never the phone, for every product it knows; a product it does not
  know uses the period the app saved with the spray, and without one the status is "waiting period not known", never "safe".
- **The check code** is an HMAC-SHA256 (a secret 32-byte key in `backend/storage/passport.key`, created on first use, git-ignored) of every
  line above it. `/check-record` (public, no sign-in) takes the pasted text and says whether it matches: any change to a name,
  a date, a product or a status makes it fail. Copies with different line endings or trailing spaces still pass.
- **What it proves and what it does not.** It proves the record was not changed after this server issued it, and only this
  server can say so. It does not prove the farmer sprayed what is written: the record is self-reported, and the text, the
  screen and the checker all say so. A KVK, college or cooperative that runs the server could stand behind the records it
  issues; this project does not claim to.
- The QR code is made by the backend (segno, pure Python) as an SVG, so the phone needs no library and the print page shows it.

Tests: `backend/tests/test_passport.py`.

## What the engine decides (`engine.py`)

1. **Gate.** The diagnosis is only used when it can be trusted. It is not trusted when confidence is below the
   threshold, when the top two answers are within 0.15 and need *different* treatment (for example early blight
   and late blight), or when the photo looks like a different crop than the farmer chose (for a known crop the model
   now always answers within it, with low confidence when the photo does not look like it; only a crop the model has no
   classes for can still come back as another crop). In those cases there is
   no spray at all: the advice is to show the plant to an agriculture officer, with what to photograph.
   It is also not trusted when the model is known to be often wrong about the class it named, whatever its
   confidence (see *Class reliability* below).
2. **Look up.** `disease → group → organic agents, chemical options, cultural steps, what to watch, when to call`.
   A disease the knowledge base does not know is treated as an unexplained symptom, with no spray.
3. **Filter by crop.** Sulphur is never offered on gourds, copper never on peach, mancozeb (alone or in a mix) never on
   guava, where it is banned (S.O. 4294(E), October 2023), chlorothalonil only on vegetables and climbers, and no spray
   on malabar spinach (picked and eaten every few days). A virus gets an insect spray only when an insect (whitefly,
   aphid) carries it.
   **Then by what the farmer told us** (step 3b, see *What the farmer can add* below): products sprayed the season's
   maximum number of times, products whose waiting period runs past the next picking, and products that did not work
   are dropped; a product from the same resistance group as the last spray moves to the back; a product the farmer
   already has moves to the front when it fits.
4. **Decide.** One of eight recommendations (`monitor`, `organic_first`, `combined`, `chemical_advised`,
   `remove_and_protect`, `investigate`, `see_expert`, `soil_only`) and an urgency (`none`, `low`, `medium`, `high`).
   Fast-moving diseases (late blight, downy mildew, bacterial spots, mites, whitefly) never wait. For the others the
   farmer's answer to "how much of your field has this?" moves the advice from organic first to chemical advised, and an
   organic spray that did not help moves it from organic first to "spray today".
5. **Compute.** Spray volume from the crop and growth stage, dose for the field area, tank mixes for the farmer's
   sprayer (16 L knapsack unless set in Settings), the earliest day for the next chemical spray, the first safe harvest
   date (that day plus the waiting period, and never before an earlier spray's waiting period ends), cost, and soil
   fixes. Soil advice uses only values the farmer has confirmed.
6. **Write.** Headline, summary, recommendation, the next-steps timeline (today, day 3, day 7, day 14), what to watch and
   when to call an expert, and `planNotes`: one plain sentence for each way the farmer's own information changed the
   advice (also in the rationale, source `history`). All glue sentences are in `text.py`; sentences about a disease or
   product are in the data files.

The engine is deterministic: the same input always gives the same advice. It makes no network call.

## The knowledge base

| File | Holds |
| --- | --- |
| `crops.json` | per crop: name, kind, spray litres per acre, whether chemical sprays are offered |
| `diseases.json` | one record per model class (`<crop>_<disease>`): group, name, symptoms, extra steps, virus vector |
| `groups.json` | 16 kinds of problem: what it is, how it spreads, cultural steps, organic and chemical options in order of preference, watch-for and call-an-expert lists, soil links |
| `chemicals.json` | active ingredient, dose per litre, interval, maximum sprays, waiting period (PHI), re-entry, toxicity colour, FRAC/IRAC resistance group and risk, hazards to bees and water life, price, crops to avoid |
| `products.json` | what the pack-label reader looks for: active-ingredient names (with OCR-tolerant spellings), which combination and strength is which product in `chemicals.json`, and actives that are banned in India or not allowed on a crop |
| `agents.json` | organic and biological options with dose, method, timing, price |
| `recipes.json` | farm-made preparations (NSKE, Bordeaux mixture, garlic-chilli extract, starch wash, Jeevamrut) |
| `amendments.json` | soil fixes by nutrient and status |
| `sources.json` | review status, reviewer, and the documents the reviewer checks against |

`kb.load()` checks every cross reference, unit and required field when the API starts, and the tests check that every
class the model can name has a record. A typo fails at start-up, not in front of a farmer.

### Status: DRAFT

Nothing in the knowledge base has been reviewed by an agronomist. The values come from widely published extension
practice and are meant to be checked, not trusted. The main things a reviewer must confirm, per product:

- the dose per litre and the number of days between sprays,
- the **waiting period before harvest**. Values are on the cautious side (the longer, safer number),
- the toxicity colour. It is derived from the active ingredient's oral LD50 using the CIB&RC colour bands, and the
  pack's own colour is final,
- that the product is registered for the crop and the problem (CIB&RC label claims),
- the organic doses and prices.

Until `sources.json` has `"status": "reviewed"` with `reviewedBy` and `reviewedOn`, the API reports `knowledge: "draft"`,
every advice screen shows a draft banner, and the disclaimer says the advice has not been checked.

### Adding or changing a disease

1. Add a record to `diseases.json` with the `diseaseId` the model produces (`crop_disease`) and pick its `group`.
2. If it needs a new product, add it to `chemicals.json` or `agents.json` and list it in the group.
3. `cd backend && ../ml/.venv/bin/python -m unittest discover -s tests`. A missing record, a bad reference or an
   unsuitable product on a crop fails a test.

## What the farmer can add

Everything here is optional: without it the advice is the same as before. The app sends it with
`POST /api/analysis/{id}/advisory` (the GET stays for links and the share text). Tests: `backend/tests/test_farmer_inputs.py`
and `test_farmer_inputs_api.py`.

| Input | Where the farmer gives it | What it changes |
| --- | --- | --- |
| Earlier sprays: product, days ago | Every spray marked done in *My sprays*, plus "Add a spray you already did" for sprays from before the app | Sprays older than 120 days do not count. A product already sprayed its maximum number of times this season is not offered. A product sharing a single-site resistance group (FRAC 4, 27, 40, 3; IRAC 4A, 6) with a chemical sprayed in the last 30 days moves behind the alternatives, so metalaxyl is not followed by metalaxyl. Multi-site groups (FRAC M01, M02, M03, M05) may follow each other. The last product's spray interval sets the earliest day for the next chemical spray (`chemical.waitUntil`), and an earlier spray's waiting period that is still running pushes the safe-to-pick date out. |
| Did it help? (better, same, worse) | A card on Home and a row in *My sprays*, 4 to 21 days after a spray | Only answers from the last 21 days count. An organic spray that did not help turns "organic first" into "spray today". A chemical that did not help is not offered again, nor anything sharing its single-site group, and "the last spray did not help" becomes the first reason to call an expert. |
| Next picking: within 3 days, about a week, 2 weeks, not for a while, or an exact date | The answer screen, when the crop is flowering or fruiting | A product whose waiting period, plus any wait before the next spray is allowed, runs past the picking is not offered. When none is left, there is no chemical (`harvest_soon`): pick first, or use the organic option. A date is turned into whole days from today. |
| A pesticide at home | "Have a pesticide at home?" on the answer screen: a photo of the pack, or the list | `ownProduct` says whether it fits: use it (and the dose shown is for it), same group as the last spray, not for this problem, not for this crop, season limit, did not work last time, waiting period too long, not needed (healthy), or not sure what the problem is. A product that fits replaces the engine's first choice; one that does not leaves the advice unchanged and says why. |
| Sprayer tank size (10, 15, 16, 20 or 200 L) | Settings | The amount per tank and the number of tanks. Until it is chosen, a 16 L knapsack is assumed. |
| Organic farming only | Settings, or "About your field" on the answer screen | No chemical product is shown. The recommendation stays organic, and fast-moving diseases still say "spray today" with the organic option. A pack the farmer owns is answered "you farm organically, so we do not show chemical products". |
| Near the field: bee boxes or many bees, a pond, canal, well or stream, cattle, goats or poultry | "About your field" on the answer screen | Safety warnings on the chemical card (`chemical.nearbyWarnings`). `chemicals.json` flags which products are toxic to bees or to water life (`hazards`); with a choice the engine puts the safer one first, and says so. These flags come from general hazard classifications of each active ingredient, not from a check of each formulation: the pack label and an agronomist decide. |
| Up to 3 leaf photos | *Check my crop*, "More leaves (optional)" | See *Several photos* below. |

The history can only make the advice more careful (fewer products, later dates, an earlier expert) or swap in an
equally suitable product. It never unlocks a chemical: when the diagnosis is not trusted, the crop takes no sprays, or
the plant is healthy, the answer stays the same whatever the farmer adds.

### Pack labels (`products.py`, `POST /api/products/identify`)

Indian pesticide packs must print the active ingredient and its strength ("Mancozeb 75% WP"), so the reader matches
those and never a brand name. The photo is read by the same local OCR engine as the soil cards (RapidOCR, on the
machine, nothing sent out), trying the photo upright and then turned, because packs are often photographed sideways.
Typed text goes through the same matcher. The answer is one of:

| Status | Meaning |
| --- | --- |
| `matched` | exactly the actives of a product in `chemicals.json`, at the same strength or with no strength shown |
| `strength_differs` | the same actives at another strength (for example Metalaxyl-M 4% + Mancozeb 64%): it may be used only with the dose on its own pack |
| `banned` | an active that may not be sold or used in India (for example endosulfan, phorate, triazophos, methyl parathion, dichlorvos) |
| `restricted` | an active that is not allowed on this crop (mancozeb on guava, dimethoate on fruit and vegetables eaten raw, monocrotophos on vegetables, chlorpyrifos on citrus, malathion on apple and grape, carbofuran except 3% granules) |
| `not_listed` | a known active the knowledge base has no checked advice for, or a mix in which one active is unknown (carbendazim + mancozeb is not treated as mancozeb) |
| `unreadable` | no active ingredient found; the farmer can take a sharper photo or use the list |

Banned and restricted actives are checked before any match, so a mix that contains one is never accepted. The lists
follow the CIB&RC list of pesticides banned, refused registration and restricted in use (ppqs.gov.in, as of 31 March
2024) and the Insecticides (Prohibition) Order 2023 (S.O. 4294(E)); they cover the actives a farmer is likely to still
have, not every entry, and must be checked against the current list. Matching allows one or two OCR slips in a long
name ("Mancozab"). `tools/demo/photos/pack-*.jpg` are two drawn demo packs (one listed, one banned).

### Several photos

The farmer can add up to two more photos of leaves from other plants with the same signs. The backend runs the model
on each and averages the class probabilities before the crop rule and the confidence threshold, the same way the
served model already averages two views of one photo. The diagnosis carries `photoCount` and `photosAgree` (whether
each photo alone gives the same answer); photos that disagree are never "sure", and the advice says so.

No public set has real multi-photo checks, so the effect was simulated (`ml/src/evaluation/multi_photo.py`,
`ml/results/CNN_TRAINING_LOG.md` section 20): extra photos were drawn from other photos with the same label.

| Set | 1 photo | 2 photos | 3 photos |
| --- | --- | --- | --- |
| TriCrop-Field (independent field photos), accuracy with the crop given | 0.429 | 0.512 | 0.577 |
| TriCrop-Field, accuracy on the answers given (not "not sure") | 0.611 | 0.751 | 0.844 |
| Web held-out (PlantDoc + PlantWild), accuracy with the crop given | 0.823 | 0.875 | 0.918 |

The simulated extra photos come from other plants and other days, so they disagree with each other more than a
farmer's leaves from one field would; the size of the gain on real checks is not known.

## Translation (`translate.py`)

Set `CROPWISE_GEMINI_API_KEY` to translate the advice into hi, kn, ta, te, mr, bn, gu, ml, pa and or. The checks are:

- every number in the English sentence must appear unchanged in the translation, and no new number may appear
  (digits in other scripts are accepted),
- product, chemical and abbreviation names from `tools/i18n/glossary.json` must be kept,
- the translation must be in the target script, not English echoed back,
- a sentence that fails keeps its English text; if more than 20% fail, or Gemini is unreachable, the whole advisory is
  served in English with `contentLang: "en"`, and the app says so.

Words that farmers use (`glossary.json` "preferred") are added to the prompt. Translated advice carries
`machineTranslated: true`, and the app tells the farmer to check numbers against the product label.
The checks cannot tell whether "days" became "weeks": a native speaker should review the safety sentences
(`node tools/i18n/translate.mjs review-export`) before real use.

Only advice text is sent: no photos, names, phone numbers or soil cards. Free-tier content may be used by Google to
improve its products (see Google's current terms). Translations are cached per sentence in `storage/translations/`;
`python -m cropwise_api.advisory.prewarm --lang hi,kn` translates the standard sentences ahead of time
(about 800 per language). The reliability sentences are new: they are translated on first use when Gemini is configured, and otherwise appear in English.

## Class reliability (`reliability.py`)
A model can be 97% confident and still wrong about a class it has seen few examples of. `data/class_reliability.json`
records, for every class, how often the model was right when it named that class on the **validation** photos
(precision), its recall, F1 and the number of photos. It is produced by `ml/src/evaluation/reliability.py`, not written
by hand, and is only used for the checkpoint it was measured on (its `run_id` must equal the diagnosis's `runId`;
after a retrain the old table is ignored until a new one is installed).

| Tier | Rule | What the engine does |
| --- | --- | --- |
| low | precision below 0.70 (below 0.85 for a "healthy" class) | Answers "not sure": no spray, see an expert, even at 97% confidence |
| moderate | F1 below 0.85, or the 95% lower bound of precision below 0.85 (few photos) | Never "sure"; advice is still given as "likely" |
| reliable | everything else | No change |

Precision decides "low" because it is the chance that the answer shown to the farmer is right. A class the model
rarely names (low recall) is not distrusted on that account, because the photos it misses lower the precision of the
classes they are assigned to instead. A "healthy" answer has the stricter limit because it tells the farmer to do
nothing. The check can only make the answer more cautious, never more confident, and it does nothing for a run that
has no table. For the run 2 setup `run2_tta_23crops_v1` (run 2 with flip averaging, 23 crops; the app now serves `run3_tta_23crops_v1`, rated on validation that includes real-world photos and scored within the picked crop: 67 reliable, 19 moderate, 1 low (potato healthy); lemon and malabar spinach are
not offered) it affects 1 low and 14 moderate classes, mostly papaya, yardlong bean and a few small classes
(on all 25 crops: run 2 with flips had 8 and 24, run 2 alone 7 and 27, the first run 10 and 25). The rationale list on the advice shows the measured
figure ("right about 40 times in 100"), rounded down to the nearest 5.
These figures come from the same public datasets as the training photos, and the validation split also chose the best
epoch, so they are optimistic for photos taken on a farm.

## Known limits

- The leaf model does not measure severity, so the farmer is asked how much of the field is affected.
- Doses assume the typical spray volumes in `crops.json`; only the tank size can be changed.
- The spray history lives on the phone. Sprays done on another phone, or not entered, are unknown to the engine.
- Product matching knows the 10 products in `chemicals.json` and the banned and restricted actives in `products.json`.
  Any other product is "not listed": the app does not judge it.
- Prices are rough, used only to compare the two options.
- Weather is not used yet (no spraying before rain). It is the most useful next input.
- The 3-year transition plan is not part of this engine yet.
