# Field evaluation of the leaf-disease CNN

A summary for the project report. Full record, with every file named: sections 15 to 20 of
[`ml/results/CNN_TRAINING_LOG.md`](../ml/results/CNN_TRAINING_LOG.md). Figure:
[`ml/results/figures/fig09_field_accuracy.png`](../ml/results/figures/fig09_field_accuracy.png).

## Summary

The served CNN (ConvNeXt-Tiny, 23 crops, 87 classes) is 99.5% accurate on held-out photos from the datasets it was trained
on. On photos from a source it never saw it is far less accurate: 43% on TriCrop-Field.
Adding about 2,000 real-world web photos to training (run 3) raised accuracy on held-out web photos from the same
sources from 48% to 82%, and on the independent TriCrop-Field set from 39% to 43%. The internal accuracy
therefore describes photos like the training photos and must not be quoted as field accuracy.

## Test sets

| Set | Photos | Relation to training | Source and licence |
|---|---|---|---|
| Internal test, 23 crops | 10,697 | Held out from the same 11 sources; mostly one leaf on a plain surface | See `docs/DATASET_SELECTION.md` |
| PlantDoc held-out | 498 | 30% of PlantDoc; run 3 trained on the other 70% (duplicate groups kept apart) | Singh et al., CoDS-COMAD 2020, CC BY 4.0 |
| PlantWild held-out | 606 | 30% of PlantWild v2, as above | Wei et al., arXiv:2408.03120, CC BY-NC-ND 4.0 |
| TriCrop-Field | 2,976 | Never trained or tuned on | Jain, Jain and Nain (MNIT Jaipur), Mendeley Data, doi:10.17632/m4m6j2tjfj.5, CC BY 4.0 |

Only leaf photos of classes the app serves were kept. Photos that duplicate any training, validation or test photo (same
pixels, or perceptual hash within distance 2 under rotation and flip) were removed: for example 4,164 of TriCrop-Field's
photos, mostly near-copies of photos in two training sources (Krishna chilli, BD papaya). Publisher folders were mapped to our class names one by one
(`ml/configs/field_test_mapping.csv`), and three mappings are approximate (PlantDoc's bell pepper "leaf spot" to bacterial spot and tomato "yellow virus" to
yellow leaf curl virus, PlantWild's "black leaf streak" to banana sigatoka).

## Method

Each model was scored once per set with its frozen served setup (views and temperature chosen on validation), with the
crop given, as in the app: the answer is always one of the picked crop's diseases (or healthy). When the model gives the
picked crop under 20% of its probability, the app still answers within that crop but says "not sure". Intervals are 95% bootstrap intervals over photos. Run 2 against run 3 is an exact McNemar test
on the same photos. Nothing was tuned on a test set.

## Results (accuracy, crop given)

| Set | Run 2 (lab-style training) | Run 3 (+ real-world photos, background swap) | Paired test |
|---|---|---|---|
| Internal test | 0.995 (0.994 to 0.996) | 0.995 (0.993 to 0.996) | p = 0.75, no difference |
| PlantDoc held-out | 0.502 (0.458 to 0.546) | 0.795 (0.761 to 0.829) | p < 1e-30 |
| PlantWild held-out | 0.469 (0.427 to 0.507) | 0.847 (0.817 to 0.876) | p < 1e-50 |
| TriCrop-Field | 0.391 (0.375 to 0.409) | 0.429 (0.412 to 0.447) | p = 3e-6 |

Confidence does not protect on field photos: of run 3's answers at 90% confidence or more, 339 of 1,107 on TriCrop-Field
are wrong.

Answering only within the picked crop was decided on real-world validation photos (accuracy 0.777 with the earlier rule,
which answered another crop when the picked one got under 20%, against 0.823; 26 photos better, none worse). On the test sets it raised run 3 by
6 to 8 points on the real-world photos and by 0.05 points on the internal test; it was never worse on any photo.

## Why field accuracy is low

- **The model often does not recognise the crop.** On 37% of TriCrop-Field photos run 3 gives the picked crop
  under 20% of its probability; on its own it would name another crop. On the internal test this happens on 6 of 10,697
  photos. The app now keeps the picked crop and says "not sure" on these photos, which helps accuracy, but the answers
  are guesses.
- **The training photos are narrow.** 42,225 of the 47,304 training photos (89%) come from sources that photograph one
  leaf on a plain surface. The model learns those sources well, and about 2,000 web photos are too few to cover the
  variety of real fields: phones, light, leaf age and variety, disease stage.
- **How the photo is taken matters little now.** Run 3 is as accurate on busy backgrounds as on plain ones (real-world
  validation: 0.829 against 0.815). Photos the app's photo check warns about are less accurate (0.76 against 0.83), but it
  warns on only 1 to 9% of photos. On TriCrop-Field, photos with a plain background score 0.44 (busy: 0.41)
  and photos that pass the check 0.43.
- **Labels are imperfect.** Publisher labels were not reviewed, and some classes look alike across crops (chilli and bell
  pepper leaves). A perfect model would still score below 100% on these sets.

## Limits of this evaluation

- The PlantDoc and PlantWild held-out photos come from the same web sources as run 3's real-world training photos, so
  their 80% and 85% partly reflect familiarity with those sources.
- One training seed per run. The two run-3 changes (real-world oversampling, background swap) were not tested separately.
- The independent set covers 3 crops (chilli, papaya, tomato), not all 23.
- 544 of TriCrop-Field's 2,976 photos (18%) are rotated copies, which the duplicate check does not catch, so its effective
  sample is smaller and its interval somewhat too narrow.
- It is not a sample of farmers' own phone photos, which may be harder or easier.

## More photos per check (simulated)
Without training, the app can also ask for more than one photo: the farmer may add up to two more leaves from other
plants with the same signs, and the model's answers are averaged (`docs/ADVICE_ENGINE.md`, *Several photos*). Simulated by
drawing the extra photos from other photos with the same label (log section 20):

| Set | 1 photo | 2 photos | 3 photos |
|---|---|---|---|
| TriCrop-Field, accuracy | 0.429 | 0.512 | 0.577 |
| TriCrop-Field, accuracy of answers given (confidence at least 0.70) | 0.611 | 0.751 | 0.844 |
| TriCrop-Field, share answered | 0.506 | 0.424 | 0.369 |
| Web held-out, accuracy | 0.823 | 0.875 | 0.918 |

The extra photos come from other plants, days and cameras, so this estimates the direction of the effect, not its size
on a farmer's photos from one field.

## Where the model looks
The app can show a farmer where the model looked (Grad-CAM). It was tested as an error warning on 566 + 900 real-world
photos and does not work as one: the statistics of the map predict a wrong answer no better than chance (AUC about 0.5),
while confidence reaches 0.76 to 0.79. So it is an explanation only (log section 21).

## What would close the gap

Field photos of the served crops, from the region where the app is used, labelled by plant pathologists, added to training,
with a separate set of such photos kept back as the test. Stricter photo instructions would not: the measured photo conditions explain at most about 1 point. Run 3 kept run 2's
architecture and recipe; its gains came from the added photos and the augmentation of the plain-surface ones.

## Wording for the report

Suggested sentences, all supported by the numbers above:

- "On held-out photos from its training sources the CNN is 99.5% accurate; on an independent field dataset it is 43%
  accurate."
- "Adding real-world web photos to training improved accuracy on similar web photos from 48% to 82%, but improved
  independent field accuracy by only 4 points."
- "Restricting the answer to the crop the farmer names raised real-world validation accuracy from 78% to 82%."
- "High confidence does not indicate a correct answer on field photos: 31% of the answers given with 90% confidence or
  more were wrong."
- "In a simulation, averaging three photos per check raised independent field accuracy from 43% to 58%, and the
  accuracy of the answers the app gives with confidence from 61% to 84%."
- "The model is not ready for use on farmers' photos without field training data and expert review."
