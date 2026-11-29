# Advice engine

How the results page gets its words, doses and next steps. Code: `backend/cropwise_api/advisory/`.
Data: `backend/cropwise_api/advisory/data/*.json`. Tests: `backend/tests/`.

## Principle

The CNN or ViT only says *what the leaf looks like* (crop, disease, confidence). It does not decide what to do.
Decisions come from **rules over a knowledge base**, so every dose, waiting period and sentence can be traced to a
line in a data file that an agronomist can read and correct. A language model never writes advice. Gemini is used
only to *translate* finished English sentences, and every translated sentence is checked in code (see below).

```
CNN / ViT ─▶ crop, disease, confidence, close alternatives
Farmer    ─▶ crop, stage, area, "how much of the field has this"   ┐
Soil card ─▶ confirmed N, P, K, pH, EC, OC                          ├─▶ engine.py ─▶ advisory (English)
Knowledge base (data/*.json) ──────────────────────────────────────┘        │
                                                                              └─▶ translate.py (optional) ─▶ farmer's language
```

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
3. **Filter by crop.** Sulphur is never offered on gourds, copper never on peach, chlorothalonil only on vegetables and
   climbers, and no spray on malabar spinach (picked and eaten every few days). A virus gets an insect spray only when
   an insect (whitefly, aphid) carries it.
4. **Decide.** One of eight recommendations (`monitor`, `organic_first`, `combined`, `chemical_advised`,
   `remove_and_protect`, `investigate`, `see_expert`, `soil_only`) and an urgency (`none`, `low`, `medium`, `high`).
   Fast-moving diseases (late blight, downy mildew, bacterial spots, mites, whitefly) never wait. For the others the
   farmer's answer to "how much of your field has this?" moves the advice from organic first to chemical advised.
5. **Compute.** Spray volume from the crop and growth stage, dose for the field area, tank mixes (16 L knapsack),
   the first safe harvest date (today plus the waiting period), cost, and soil fixes. Soil advice uses only values the
   farmer has confirmed.
6. **Write.** Headline, summary, recommendation, the next-steps timeline (today, day 3, day 7, day 14), what to watch and
   when to call an expert. All glue sentences are in `text.py`; sentences about a disease or product are in the data files.

The engine is deterministic: the same input always gives the same advice. It makes no network call.

## The knowledge base

| File | Holds |
| --- | --- |
| `crops.json` | per crop: name, kind, spray litres per acre, whether chemical sprays are offered |
| `diseases.json` | one record per model class (`<crop>_<disease>`): group, name, symptoms, extra steps, virus vector |
| `groups.json` | 16 kinds of problem: what it is, how it spreads, cultural steps, organic and chemical options in order of preference, watch-for and call-an-expert lists, soil links |
| `chemicals.json` | active ingredient, dose per litre, interval, maximum sprays, waiting period (PHI), re-entry, toxicity colour, price, crops to avoid |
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
- Doses assume a knapsack sprayer and the typical spray volumes in `crops.json`.
- Prices are rough, used only to compare the two options.
- Weather is not used yet (no spraying before rain). It is the most useful next input.
- The 3-year transition plan is not part of this engine yet.
