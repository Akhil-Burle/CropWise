# CropWise demo: script and checklist

Everything runs on this laptop. The Android app runs in the emulator (or on a phone over USB) and talks to the
CropWise API on the laptop through `adb reverse`. No hosting is needed. Only the weather card needs internet
(Open-Meteo); everything else works offline.

## Run from Android Studio with your phone on a cable (instead of run-demo.sh)

1. Phone: Settings → About phone → tap *Build number* 7 times; then Developer options → turn on *USB debugging*.
   Plug it in and tap *Allow* on the phone.
2. Laptop, in the project folder: `backend/start.sh` (leave this terminal open; it is the model).
3. Second terminal: `cd app && npm run android:sync:demo` (puts the demo build into the Android project; only needed
   again after you change the app).
4. `~/Android/Sdk/platform-tools/adb reverse tcp:8000 tcp:8000` (lets the phone reach the laptop's API; redo it after
   every replug).
5. Android Studio → open `app/android` → pick your phone at the top → Run ▶.
6. The demo photos: `tools/demo/run-demo.sh` copies them, or copy `tools/demo/photos/` to the phone by hand.

## The day before

- [ ] Charge the laptop and bring the charger.
- [ ] Open Android Studio → Device Manager → start **Medium Phone API 37**. The first time, accept the
      *Allow USB debugging?* prompt on the emulator screen (tick "Always allow").
- [ ] Run `tools/demo/run-demo.sh` from the project folder. It must end with **Ready**.
- [ ] Walk through the whole script below once, start to finish. Then reset the app (see *Fresh start*).
- [ ] Also install the backup once (`tools/demo/run-demo.sh --backup`) to see that it opens, then run the normal
      command again so the demo app is installed.

## 15 minutes before

1. Start the emulator in Android Studio and wait for the home screen.
2. `tools/demo/run-demo.sh` → wait for **Ready**. The API takes about 20 seconds to load the model.
3. Turn off notifications and set the laptop not to sleep.

## Fresh start

Settings → *Delete my data from this phone*, or `~/Android/Sdk/platform-tools/adb shell pm clear in.rvitm.cropwise`.
The app then opens on the language choice again.

## Script (about 7 minutes; skip the optional rows for 5)

| Time | Show | Say |
|---|---|---|
| 0:00 | Language choice → English (or हिन्दी / ಕನ್ನಡ) | Works in English, Hindi and Kannada, with large text and read-aloud. |
| 0:30 | Setup: name, state, district, village → crop **Tomato**, 1 acre → Start | No account, no OTP. The farmer's records stay on the phone. |
| 1:00 | Home: weather and the spray window (needs internet; skip it if offline) | Live weather for the village tells the farmer when spraying is safe (no rain, low wind). |
| 1:30 | *Check my crop* → stage → upload `tomato-early-blight.jpg` from **Pictures/CropWise-demo** → Get advice | The photo goes to the CNN on the laptop. ConvNeXt-Tiny, 87 classes, about 0.3 s per photo. |
| 2:00 | Home: the **disease-risk** line under the weather (needs internet) | A warning before the disease shows up, from the farm's weather and a published rule (Smith/Hutton for late blight). On most days it says "not right for it"; in a humid spell it turns red with what to do. |
| 2:15 | Answer: "Your tomato has early blight", the organic way, the chemical way behind the safety check, *Read aloud* | The advice comes from rules a person can read and correct, never from a language model. Doses are for this field's size, with the waiting time before harvest. |
| 2:30 | Tap **Where we looked** on the photo, then **Show my photo**; then the **Organic way / Chemical way** tabs | The first screen is only the verdict and one sentence on what to do; organic and chemical are two tabs, one at a time, and the rest is in closed sections. The picture shows what the answer is based on: tested as an error warning and it does not work as one, so it only explains. |
| 2:45 | Open **Make this advice fit your field**: *When will you pick next?* → **Within 3 days**, then **Not for a while** | The chemical option disappears when its waiting period runs past the picking, and comes back. The app never suggests a spray that would leave residue on what the farmer is about to sell. |
| 3:00 | *Have a pesticide at home?* → *Check my pesticide* → photo `pack-endosulfan.jpg`, then `pack-mancozeb.jpg` → *Use this product* | The pack is read on the laptop with the same OCR as the soil cards, by its active ingredient, not its brand. Endosulfan is banned in India and the app says so; mancozeb fits early blight, so the dose shown becomes the dose for it. (The packs are drawings made for the demo.) |
| 3:25 | Same screen, *About your field*: tick **Bee boxes** and **Pond, canal, well or stream**; then switch **I farm organically** on and off | Safety warnings appear on the chemical card for what is near the field; with organic farming on, no chemical is shown at all. |
| 3:50 | At the bottom, open **What this advice is based on** | Every input the advice can use, which ones it used for *this* answer, what each one changes, and what it does not use (the village only gives the weather on Home). Nothing is guessed: what the farmer did not give is skipped. |
| 4:05 | **Spray passport** (My sprays, or More): the safe-to-harvest day and the QR code; then open `/check-record`, paste the record, then change a word and check again | The farmer's spray record as a QR a buyer can read with any camera. It was changed after issue? The check code fails. It is self-reported and says so. |
| 4:25 | *My sprays* → *Add a spray you already did* → Mancozeb, **7 days ago** → Save; then Home → *Did the spray help?* → **Same** | Sprays from before the app count too. On the next check the app does not suggest mancozeb again, keeps to the season's spray limit, and gives the earliest day for the next chemical spray. A spray that did not help sends the farmer back to check, and to an expert if it keeps failing. |
| 4:50 | Check again with `field-hard-tomato-healthy.jpg` (crop Tomato) | A real field photo from a dataset the model never saw. It answers "Not sure – get it checked" and sends the farmer to an expert instead of guessing. |
| 5:20 | Check with a soil card: *Add soil health card* → `soil-card-kolar.png` | The soil card is read on the laptop (OCR), and the farmer confirms the values before they are used. |
| 5:50 | Optional: a check with two leaf photos (*More leaves (optional)*) | The model's answers are averaged; the answer says "From 2 photos". In a simulation, three photos raised independent field accuracy from 43% to 58% (`docs/FIELD_EVALUATION.md`). |
| 6:20 | Open the field-accuracy figure (`ml/results/figures/fig09_field_accuracy.png`) on the laptop | 99.5% on held-out photos like the training photos, 43% on an independent field dataset. Why, and what would close the gap (`docs/FIELD_EVALUATION.md`). |

Say plainly that the leaf photos are **test photos the model was never trained on**, picked from the held-out test set.
The other demo photos (other crops) are in `photos/photos.csv` with the crop to choose for each.

## If something goes wrong

| Problem | Fix |
|---|---|
| The answer never arrives, or "could not reach the server" | Run `tools/demo/run-demo.sh` again (it restarts nothing that works, and redoes `adb reverse`). |
| `unauthorized` | Accept the *Allow USB debugging?* prompt on the device screen, then run the script again. |
| Demo photos are not in the gallery | In the photo picker choose *Browse* / *Files* → Pictures → CropWise-demo. |
| Anything else, no time to fix | `tools/demo/run-demo.sh --backup` installs the app on sample data. Everything works without the API, and the answers are sample answers; say so. |

## What the demo does not show

The model is not ready for farmers' own photos (43% on independent field photos). The advice text is in English in
every language: only the app's own screens are translated. The advice rules are drafts that an agronomist has not
reviewed.
