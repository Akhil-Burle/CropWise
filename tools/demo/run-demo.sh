#!/usr/bin/env bash
# Demo on this laptop: the CropWise API runs here, the Android app runs in the emulator (or on a phone plugged in over
# USB) and reaches the API through `adb reverse`, so no Wi-Fi, hosting or internet is needed.
#
#   tools/demo/run-demo.sh            start the API, connect the device, install the demo app, copy the demo photos
#   tools/demo/run-demo.sh --backup   install the backup app instead (sample data, no API needed)
#   tools/demo/run-demo.sh --build    rebuild both APKs first (needs Node and the Android SDK)
#   tools/demo/run-demo.sh --stop     stop the API this script started
#
# Start the emulator from Android Studio (Device Manager → ▶) before running this, or plug in a phone with
# USB debugging on. Only one device should be connected.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
DEMO="$ROOT/tools/demo"
ADB="${ADB:-$HOME/Android/Sdk/platform-tools/adb}"
APP_ID="in.rvitm.cropwise"
PID_FILE="$DEMO/build/backend.pid"
LOG="$DEMO/build/backend.log"
mkdir -p "$DEMO/build"

say() { printf '\n== %s\n' "$*"; }

if [[ "${1:-}" == "--stop" ]]; then
  if [[ -f "$PID_FILE" ]] && kill "$(cat "$PID_FILE")" 2>/dev/null; then echo "API stopped."; else echo "No API started by this script."; fi
  rm -f "$PID_FILE"
  exit 0
fi

if [[ "${1:-}" == "--build" ]]; then
  say "Building the backup app (sample data) and the demo app (real model on this laptop)"
  export ANDROID_HOME="${ANDROID_HOME:-$HOME/Android/Sdk}"
  OUT="$ROOT/app/android/app/build/outputs/apk/debug/app-debug.apk"
  (cd "$ROOT/app" && npm run android:apk) && cp "$OUT" "$DEMO/build/cropwise-backup-sample-data.apk"
  (cd "$ROOT/app" && npm run android:apk:demo) && cp "$OUT" "$DEMO/build/cropwise-demo.apk"
  shift
fi

APK="$DEMO/build/cropwise-demo.apk"
if [[ "${1:-}" == "--backup" ]]; then APK="$DEMO/build/cropwise-backup-sample-data.apk"; fi
[[ -f "$APK" ]] || { echo "Missing $APK. Run: tools/demo/run-demo.sh --build"; exit 1; }

if [[ "${1:-}" != "--backup" ]]; then
  say "API"
  if curl -s --max-time 2 http://localhost:8000/api/health >/dev/null; then
    echo "already running"
  else
    nohup "$ROOT/backend/start.sh" >"$LOG" 2>&1 &
    echo $! >"$PID_FILE"
    for _ in $(seq 1 60); do curl -s --max-time 2 http://localhost:8000/api/health >/dev/null && break; sleep 2; done
  fi
  curl -s --max-time 5 http://localhost:8000/api/health | grep -q '"status":"ok"' || { echo "API did not start; see $LOG"; exit 1; }
  curl -s http://localhost:8000/api/health | sed -e 's/,/\n  /g' | grep -E 'runId|numClasses|soilReader'
fi

say "Device"
"$ADB" start-server >/dev/null
STATE="$("$ADB" get-state 2>/dev/null || true)"
if [[ "$STATE" != "device" ]]; then
  "$ADB" devices
  echo "No usable device. Start the emulator in Android Studio, or plug in the phone and allow USB debugging."
  echo "If it says 'unauthorized', accept the 'Allow USB debugging?' prompt on the device screen."
  exit 1
fi
"$ADB" wait-for-device
echo "$("$ADB" shell getprop ro.product.model | tr -d '\r') connected"
if [[ "${1:-}" != "--backup" ]]; then
  "$ADB" reverse tcp:8000 tcp:8000 >/dev/null
  echo "phone's localhost:8000 → this laptop's API"
fi

say "App"
"$ADB" install -r "$APK" >/dev/null
echo "installed $(basename "$APK")"

say "Demo photos"
"$ADB" shell mkdir -p /sdcard/Pictures/CropWise-demo
for f in "$DEMO"/photos/*.jpg "$DEMO"/photos/*.jpeg "$DEMO"/photos/*.png; do
  [[ -f "$f" ]] || continue
  "$ADB" push "$f" /sdcard/Pictures/CropWise-demo/ >/dev/null
done
# Ask the gallery to index them (the method differs between Android versions; failures are harmless).
"$ADB" shell content call --method scan_volume --uri content://media --arg external_primary >/dev/null 2>&1 || true
"$ADB" shell am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE -d file:///sdcard/Pictures/CropWise-demo >/dev/null 2>&1 || true
echo "copied to Pictures/CropWise-demo"

"$ADB" shell monkey -p "$APP_ID" -c android.intent.category.LAUNCHER 1 >/dev/null 2>&1 || true
say "Ready. The app is open on the device. Script: tools/demo/DEMO_SCRIPT.md"
