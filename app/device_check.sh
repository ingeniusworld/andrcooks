#!/usr/bin/env bash
# Install the ANDRCOOKS app on a running Android emulator, open it, and report
# whether it is still running a few minutes later, with the crash and the
# app's own log lines. Used by the "Start on Android" job of the workflow.
#
#   bash app/device_check.sh path/to/ANDRCOOKS.apk [app id] [label]
set -u
APK="$1"
PKG="${2:-com.andrcooks.tv}"
LABEL="${3:-ANDRCOOKS}"
OUT="build/device/$LABEL"
mkdir -p "$OUT"

note() {  # one GitHub notice per call, multi-line text allowed
  python3 -c "import sys;t=sys.stdin.read()[:6000];print('::notice title='+sys.argv[1]+'::'+t.replace('%','%25').replace('\r','').replace('\n','%0A'))" "$LABEL: $1"
}

adb wait-for-device
echo "Android $(adb shell getprop ro.build.version.release | tr -d '\r'), ABIs: $(adb shell getprop ro.product.cpu.abilist | tr -d '\r')" | note "Test phone"
adb logcat -c
if ! adb install -r -g "$APK" > "$OUT/install.txt" 2>&1; then
  note "Install failed" < "$OUT/install.txt"
  exit 1
fi
adb shell appops set "$PKG" MANAGE_EXTERNAL_STORAGE allow >/dev/null 2>&1 || true
adb shell monkey -p "$PKG" -c android.intent.category.LAUNCHER 1 >/dev/null 2>&1

# First start unpacks the app and add-ons, which is slow on an emulator.
ALIVE=no
for i in $(seq 1 48); do
  sleep 5
  if adb shell pidof "$PKG" >/dev/null 2>&1; then ALIVE=yes; else ALIVE=no; fi
  # the splash screen's message, while it shows
  adb shell uiautomator dump /sdcard/ui.xml >/dev/null 2>&1 &&
    adb shell cat /sdcard/ui.xml 2>/dev/null | grep -oE 'text="[^"]+"' | sort -u >> "$OUT/screen_text.txt"
  if [ $i -ge 12 ] && [ "$ALIVE" = no ]; then break; fi
done
sleep 20
if adb shell pidof "$PKG" >/dev/null 2>&1; then ALIVE=yes; else ALIVE=no; fi

adb logcat -d > "$OUT/logcat.txt" 2>&1
adb shell screencap -p /sdcard/screen.png && adb pull /sdcard/screen.png "$OUT/screen.png" >/dev/null 2>&1
LOGDIR="/sdcard/Android/data/$PKG/files/.kodi/temp"
adb shell cat "$LOGDIR/kodi.log" > "$OUT/app.log" 2>/dev/null || true

echo "Running after ~4 minutes: $ALIVE" | note "Result"
sort -u "$OUT/screen_text.txt" 2>/dev/null | head -40 | note "Text seen on screen"
# the reason for a crash, without the long stack dumps
grep -E " F |E AndroidRuntime|Abort message|JNI DETECTED|ClassNotFound|NoSuchMethod|UnsatisfiedLink" "$OUT/logcat.txt" \
  | grep -vE "native: #|  at |- (locked|waiting|sleeping)|\| (group|sCount|state|stack)=|^.{30,60}runtime.cc:[0-9]+\]   *$" \
  | head -50 | cut -c1-500 | note "Crash reason"
# Kodi's own messages go to the log under the name "Kodi"
grep -E " [VDIWEF] Kodi *:" "$OUT/logcat.txt" | cut -c1-300 | tail -70 | note "App messages"
if [ -s "$OUT/app.log" ]; then
  grep -nE 'ERROR|Loading skin|skin\.andrcooks|plugin\.video\.andrcooks|ANDRCOOKS|startup|Starting' "$OUT/app.log" | head -80 | note "App log"
else
  echo "No app log found at $LOGDIR" | note "App log"
fi
adb uninstall "$PKG" >/dev/null 2>&1 || true
[ "$ALIVE" = yes ]
