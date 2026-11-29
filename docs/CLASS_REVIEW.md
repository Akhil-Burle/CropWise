# Class review of the first CNN run (`d053c9012200c857`)

Question: should any of the 105 classes be merged, dropped or relabelled before the next training run?

Evidence used for decisions: validation results (`scored_validation.csv`, `class_review.csv`,
`validation_confusions.csv`) and sample photos from the training and validation splits. The test split was not used to
decide anything. (I read the test per-class table once while summarising the run. Its weakest classes are the same ones
that validation flags.) The per-class record is `ml/configs/class_decisions.csv`.

## Update, 29 Nov 2026: the app no longer offers lemon and malabar spinach

The two weakest crops were taken out of the app after a data audit and weak results (test accuracy 75% and 78%;
31 of 105 flagged labels were wrong); the training data and the model keep all 105 classes. On test the other 23 crops score 0.995 accuracy, and no photo of them was ever
answered as lemon or malabar spinach. 31 of 105 flagged validation labels were corrected by hand (release
`57b84ac26435c2a8`). See section 13 of `ml/results/CNN_TRAINING_LOG.md`. The original decision follows.

## Decision: keep all 105 classes, and make the app cautious about the weak ones

- **The weak classes are real diseases that need different treatment.** Lemon greening, canker, melanose, anthracnose and
  black spot, or malabar spinach bacterial spot, downy mildew and anthracnose, are managed differently. Merging them
  would raise the scores and make the advice worse. A merge needs an agronomist's decision, not a metric.
- **Dropping a class does not remove the problem.** Without `yardlong_bean__leaf__healthy` (18 training photos) a healthy
  yardlong bean leaf would be forced into a disease class. Without the lemon classes the app could not answer for lemon.
- **The errors stay inside one crop.** 300 of 307 validation errors are between classes of the same crop, so the crop is
  almost always right. The weakness is telling similar problems apart on a few crops.
- **The class list does not change,** so the knowledge base, the tests and the app need no change.

What changes instead: the advice engine answers "not sure" for the 10 low classes and never "sure" for the 25 moderate
ones (`docs/ADVICE_ENGINE.md`, *Class reliability*). Classes with an F1 near 1.00 but only 10 to 14 validation photos
(snake gourd healthy, several yardlong bean classes) are "moderate", because ten correct photos do not show reliability.
Real improvement needs more and better labelled photos.

## What the weak classes look like (sample photos, viewed by a non-expert)

- **Lemon** (`lemon_v6`): single leaves on plain paper. Several classes differ only by mild yellowing, small spots or
  drying (healthy, bacterial blight, greening, nutrient deficiency, dry leaf). With 66 to 170 training photos per class
  the model cannot separate them reliably.
- **Malabar spinach**: a leaf labelled *healthy* in the confident-error list clearly shows small white-ringed spots.
  Some labels are wrong, and some photos show more than one problem.
- **Papaya ringspot vs bacterial spot**: field photos with yellow-green spots that look alike to a non-expert. This is the
  largest single confusion (13 of 74 ringspot validation photos are called bacterial spot). One is a virus and the other
  bacterial, so they are not merged. An agronomist should decide whether the photos can be told apart at all.
- **Guava "whitefly"**: the confident error is a leaf covered in black sooty mould, which follows whitefly. The label
  names the cause and the model names what it sees. Labels of this kind (a pest and the damage it leaves) overlap.
- **Tomato late blight** predicted healthy at 0.99 on a plain grey leaf: either a hard photo or a wrong label.

## What needs a person

`ml/checkpoints/cnn/d053c9012200c857/high_confidence_errors_validation.csv` lists the 98 validation errors where the
model was at least 85% sure (35 malabar spinach, 30 lemon, 14 papaya, 11 tomato, others). These are the best candidates
for wrong labels. Reviewing 98 photos is a short sitting:

```bash
ml/.venv/bin/python ml/src/data/review_images.py --csv ml/checkpoints/cnn/d053c9012200c857/high_confidence_errors_validation.csv
# the label is shown first and the prediction only on request; choose keep / uncertain / needs expert / relabel / exclude
ml/.venv/bin/python ml/src/data/apply_review.py --decisions ml/checkpoints/cnn/d053c9012200c857/manual_review_decisions.csv
```

`apply_review.py` writes only `propose_relabel` and `exclude_candidate` decisions to `ml/configs/image_overrides.csv`,
with reviewer and reason. It refuses test images, unknown labels and missing notes. `prepare.py` reads that file.
Nothing is deleted from disk. Have an agronomist look at the "needs expert" photos before relying on any relabel.

This only reaches wrong labels in validation photos. The training split probably has the same kind of errors, and the
model learned from them. Cleaning 98 photos will not by itself fix the lemon classes.

## Rebuilding the dataset without moving the test set

`prepare.py --inherit-splits d053c9012200c857` keeps every image in the split it had before. A related group of
images takes the safest split, test first. Checked on the real data:

- With no overrides, the rebuilt release has the same 65,978 images, the same split for every image and the same class map.
- With one exclusion and one relabel, exactly one image disappeared and exactly one label changed. No image changed split.

So a retrained model is tested on the same test photos as the first one, and the results are comparable. Without the
flag a rebuild reshuffles the groups, and old test photos could become training photos. (The two trial releases were
moved to `/tmp/verify_releases/`; `data/processed/latest.json` still points at `d053c9012200c857`.)

## Settings of training run 2

Run 2 used the trainer's defaults (ConvNeXt-Tiny, class weights, label smoothing, strong augmentation, cosine
schedule, moving-average weights, CutMix; details in `ml/RETRAIN.md`, results in `ml/results/CNN_TRAINING_LOG.md`).
It lifted papaya most (test accuracy 0.865 → 0.955); lemon (0.711 → 0.749) and malabar spinach stayed weak, because
none of these settings changes labels.
`--image-size 288` remains available for lemon, whose lesions are small. It is slower, and the backend reads the size from
the checkpoint, so no serving change is needed. Judge any variant by validation macro-F1, not by the test split.
