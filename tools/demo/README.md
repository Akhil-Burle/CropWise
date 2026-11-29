# Laptop demo

`run-demo.sh` starts the CropWise API on this laptop, connects the emulator (or a phone over USB) to it with
`adb reverse`, installs the app and copies the demo photos. No hosting or Wi-Fi is needed; the weather card alone
needs internet. `DEMO_SCRIPT.md` is the walk-through and the checklist.

- `build/cropwise-demo.apk`: the app on the real model (`npm run android:apk:demo` in `app/`: device mode, API at
  `http://localhost:8000/api`). The Android network config allows plain http only to the phone's own loopback
  address (`app/android/app/src/main/res/xml/network_security_config.xml`), which `adb reverse` forwards here.
- `build/cropwise-backup-sample-data.apk`: the same app on sample data (`npm run android:apk`), for when the API
  cannot be used. `build/` is not committed; `run-demo.sh --build` recreates both.
- `photos/`: demo leaf photos, two demo soil cards and two drawn pesticide packs (`pack-mancozeb.jpg`, a product the
  advice knows, and `pack-endosulfan.jpg`, a banned one; drawn by `make_pack_labels.py`, no real brand). `photos.csv` lists, for every leaf photo, the crop to pick,
  the true label, the source dataset and the answer the served model gave when this folder was made.

The leaf photos come from the **test** split of release `57b84ac26435c2a8` (never trained on) and from TriCrop-Field
(independent, never trained on); they were chosen among photos the model gets right, except
`field-hard-tomato-healthy.jpg`, which shows the "not sure" answer. Present them as test photos, not as typical field
results. Sources and licences: PlantVillage (CC BY-SA 3.0), Krishna chilli, vegetables, gourds and okra, Bangladesh
vegetables, BananaLSD and TriCrop-Field (CC BY 4.0); see `ml/data/dataset_catalog.csv`. The soil cards are synthetic
demo cards made for this project (`app/scripts/generate-samples.py`).
