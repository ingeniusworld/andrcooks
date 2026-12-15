#!/usr/bin/env bash
# Install the ANDRCOOKS app on a running Android emulator, open it, and report
# whether it is still running a few minutes later, with the crash and the
# app's own log lines. Used by the "Start on Android" job of the workflow.
#
#   bash app/device_check.sh path/to/ANDRCOOKS.apk [app id] [label]
set -u
APK="$1"
PKG="${2:-com.andrcooks}"
LABEL="${3:-ANDRCOOKS}"
OUT="build/device/$LABEL"
mkdir -p "$OUT"

# tap the "Got it" button of the full screen dialog, found on screen
tap_got_it() {
  local xy
  xy=$(adb shell cat /sdcard/ui.xml 2>/dev/null | tr '>' '\n' | grep 'text="Got it"' \
    | grep -oE 'bounds="\[[0-9]+,[0-9]+\]\[[0-9]+,[0-9]+\]"' | head -1 \
    | grep -oE '[0-9]+' | paste -sd' ' | awk '{print int(($1+$3)/2), int(($2+$4)/2)}')
  if [ -n "$xy" ]; then adb shell input tap $xy || true; else adb shell input keyevent KEYCODE_ENTER || true; fi
}

note() {  # one GitHub notice per call, multi-line text allowed
  python3 -c "import sys;t=sys.stdin.read()[:6000];print('::notice title='+sys.argv[1]+'::'+t.replace('%','%25').replace('\r','').replace('\n','%0A'))" "$LABEL: $1"
}

adb wait-for-device
echo "Android $(adb shell getprop ro.build.version.release | tr -d '\r'), ABIs: $(adb shell getprop ro.product.cpu.abilist | tr -d '\r')" | note "Test phone"
adb logcat -G 16M >/dev/null 2>&1 || true
adb logcat -c
# keep the whole log from the start, since Kodi writes a lot
adb logcat > "$OUT/logcat.txt" 2>&1 &
LOGPID=$!
# a full install, as on a phone; a streamed install can still be copying the
# app's files when it first opens
if ! adb install --no-incremental -r -g "$APK" > "$OUT/install.txt" 2>&1; then
  note "Install failed" < "$OUT/install.txt"
  exit 1
fi
adb shell appops set "$PKG" MANAGE_EXTERNAL_STORAGE allow >/dev/null 2>&1 || true
# Android shows a "Viewing full screen ... Got it" dialog the first time an app
# goes full screen. It covered the app in the screenshots of the Android 15 and
# 16 checks, so turn it off before opening the app.
adb shell settings put secure immersive_mode_confirmations confirmed >/dev/null 2>&1 || true
echo "Memory page size: $(adb shell getconf PAGE_SIZE | tr -d '\r') bytes" | note "Page size"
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
  # pictures of what is on screen during the first two minutes, to look for leftover Kodi branding
  if [ "$PKG" = com.andrcooks ] && [ $i -le 30 ]; then
    mkdir -p "$OUT/shots"
    adb exec-out screencap -p > "$OUT/shots/$(printf %02d $i).png" 2>/dev/null || true
  fi
  # if the full screen dialog still shows, press its "Got it"
  if adb shell cat /sdcard/ui.xml 2>/dev/null | grep -q 'text="Viewing full screen"'; then
    tap_got_it
  fi
  # ANDRCOOKS's skin shows a help note on first start: press its OK, as a person
  # would, once it has had time to show, and again if it is still open
  if [ "$PKG" = com.andrcooks ] && [ $i -ge 18 ] && [ $((i % 6)) -eq 0 ]; then
    if ! grep -q "opening ANDRCOOKS" "$OUT/logcat.txt"; then adb shell input keyevent KEYCODE_DPAD_CENTER || true; fi
  fi
done
sleep 20
if adb shell pidof "$PKG" >/dev/null 2>&1; then ALIVE=yes; else ALIVE=no; fi

kill $LOGPID 2>/dev/null; sleep 1
adb shell screencap -p /sdcard/screen.png && adb pull /sdcard/screen.png "$OUT/screen.png" >/dev/null 2>&1

echo "Running after ~4 minutes: $ALIVE" | note "Result"
sort -u "$OUT/screen_text.txt" 2>/dev/null | head -40 | note "Text seen on screen"
# the reason for a crash, without the long stack dumps
grep -E " F |E AndroidRuntime|Abort message|JNI DETECTED|ClassNotFound|NoSuchMethod|UnsatisfiedLink" "$OUT/logcat.txt" \
  | grep -vE "native: #|  at |- (locked|waiting|sleeping)|\| (group|sCount|state|stack)=|^.{30,60}runtime.cc:[0-9]+\]   *$" \
  | head -50 | cut -c1-500 | note "Crash reason"
# Kodi's own messages go to the log under the name "Kodi"
grep -E " [VDIWEF] Kodi *:" "$OUT/logcat.txt" | cut -c1-300 | tail -25 | note "App messages"
# which skin loaded and what the add-ons did, from Kodi's own messages
grep -E " [VDIWEF] Kodi *:" "$OUT/logcat.txt" \
  | grep -E "Loading skin|andrcooks\.autostart|Activating window ID: 10025|skin\.andrcooks|lookandfeel|plugin\.video\.andrcooks|repository\.andrcooks|cocoscrapers.*(Starting|Finished)|error <general>: .*andrcooks" \
  | cut -c1-300 | head -40 | note "Skin and add-ons"
# small copies of the start-up pictures, printed so they can be read from the job log
if [ -d "$OUT/shots" ]; then
  echo "== $LABEL start-up pictures: $(ls "$OUT/shots" | wc -l)"
  python3 -c "import PIL" 2>/dev/null || python3 -m pip install --quiet --user pillow >/dev/null 2>&1 || python3 -m pip install --quiet --break-system-packages --user pillow >/dev/null 2>&1 || true
  python3 - "$OUT/shots" <<'PY' || echo "pictures could not be printed"
import base64, glob, io, os, sys
from PIL import Image
for f in sorted(glob.glob(os.path.join(sys.argv[1], "*.png"))):
    try:
        im = Image.open(f).convert("RGB")
    except Exception as e:
        print("SHOTERR", os.path.basename(f), e); continue
    im.thumbnail((420, 420))
    b = io.BytesIO(); im.save(b, "JPEG", quality=55)
    print("SHOT", os.path.basename(f)[:-4], base64.b64encode(b.getvalue()).decode())
PY
fi
# whether the start-up add-on opened ANDRCOOKS (printed in full, not as a notice)
echo "== $LABEL start-up messages"
grep -E " [VDIWEF] Kodi *:" "$OUT/logcat.txt" \
  | grep -E "andrcooks\.autostart|plugin://plugin\.video\.andrcooks|plugin\.video\.andrcooks.*(Starting|Running|Invoking|script)" \
  | cut -c1-300 | head -40 || true
# the first start's crash lines in full, since notices get cut short
echo "== $LABEL first start: running $ALIVE"
grep -E " F |E AndroidRuntime|Abort message|JNI DETECTED|ClassNotFound|NoSuchMethod|UnsatisfiedLink" "$OUT/logcat.txt" \
  | grep -vE "native: #|  at |- (locked|waiting|sleeping)" | head -30 | cut -c1-400 || true

# the end of the app's own log, which names what it was doing when it stopped
KLOG=/sdcard/Android/data/$PKG/files/.kodi/temp/kodi.log
if [ "$ALIVE" = no ]; then
  echo "== $LABEL log at the stop"
  adb shell tail -n 40 "$KLOG" 2>/dev/null | cut -c1-300 || true
fi

# Close the app and open it again, as a person does the next time they tap it,
# since some problems only show once the first start has set things up.
adb shell am force-stop "$PKG" >/dev/null 2>&1 || true
sleep 3
adb logcat -c
adb logcat > "$OUT/logcat2.txt" 2>&1 &
LOGPID=$!
adb shell monkey -p "$PKG" -c android.intent.category.LAUNCHER 1 >/dev/null 2>&1
ALIVE2=no
for i in $(seq 1 18); do
  sleep 5
  if adb shell pidof "$PKG" >/dev/null 2>&1; then ALIVE2=yes; else ALIVE2=no; fi
  if [ $i -ge 6 ] && [ "$ALIVE2" = no ]; then break; fi
done
kill $LOGPID 2>/dev/null; sleep 1
echo "== $LABEL second start: running $ALIVE2"
grep -E " F |E AndroidRuntime|Abort message|JNI DETECTED|ClassNotFound|NoSuchMethod|UnsatisfiedLink" "$OUT/logcat2.txt" \
  | grep -vE "native: #|  at |- (locked|waiting|sleeping)" | head -30 | cut -c1-400 || true
grep -E " [VDIWEF] Kodi *:" "$OUT/logcat2.txt" | grep -E "error|ERROR|autostart" | cut -c1-300 | head -20 || true
echo "Running after opening it a second time: $ALIVE2" | note "Second start"

# ANDRCOOKS should get past the skin's first-start note to a real screen: the
# start-up add-on logs "opening ANDRCOOKS" once the home screen is ready, and
# then the ANDRCOOKS add-on opens. Keep a picture of that screen.
REACHED=yes
if [ "$PKG" = com.andrcooks ]; then
  REACHED=no
  for i in $(seq 1 12); do
    if grep -q "autostart\] opening ANDRCOOKS" "$OUT/logcat2.txt" "$OUT/logcat.txt"; then REACHED=yes; break; fi
    adb shell input keyevent KEYCODE_DPAD_CENTER >/dev/null 2>&1 || true
    sleep 5
  done
  mkdir -p "$OUT/shots"
  adb exec-out screencap -p > "$OUT/shots/after-start.png" 2>/dev/null || true
  adb exec-out screencap -p > "$OUT/screen-after-start.png" 2>/dev/null || true
  HOW=""
  if [ "$REACHED" = yes ]; then
    HOW="the start-up add-on logged opening ANDRCOOKS"
  else
    # The log line is only written when the add-on opens ANDRCOOKS from the home
    # screen. The screen itself also shows whether the app got into the
    # ANDRCOOKS skin: the app runs in landscape, while the launcher and a
    # crashed app show the portrait home screen. Count that as reaching the skin.
    SKIN=no
    if grep -qE "load skin from: .*skin\.andrcooks" "$OUT/logcat2.txt" "$OUT/logcat.txt" 2>/dev/null; then SKIN=yes; fi
    LAND=no
    if [ -s "$OUT/shots/after-start.png" ] && python3 -c "import sys; from PIL import Image; w,h=Image.open(sys.argv[1]).size; sys.exit(0 if w>h else 1)" "$OUT/shots/after-start.png" 2>/dev/null; then LAND=yes; fi
    FOCUS=$(adb shell dumpsys window 2>/dev/null | grep -E "mCurrentFocus|mFocusedApp" | tr -d '\r' | head -2 | tr '\n' ' ')
    echo "Skin loaded: $SKIN; screen in landscape: $LAND; focus: $FOCUS"
    if [ "$ALIVE2" = yes ] && [ "$SKIN" = yes ] && [ "$LAND" = yes ] && echo "$FOCUS" | grep -q "$PKG"; then
      REACHED=yes
      HOW="the ANDRCOOKS skin is on screen (landscape, app in front)"
    fi
  fi
  echo "Reached the ANDRCOOKS skin: $REACHED ($HOW)" | note "Reached the ANDRCOOKS skin"
  echo "Got past the first-start note to ANDRCOOKS: $REACHED"
  grep -E "autostart\] (window|opening)" "$OUT/logcat2.txt" | cut -c1-200 | tail -3 || true
  if grep -q 'text="Viewing full screen"' "$OUT/screen_text.txt" 2>/dev/null; then
    echo "The full screen dialog was seen during the check" | note "Full screen dialog"
  fi
fi

adb uninstall "$PKG" >/dev/null 2>&1 || true
[ "$ALIVE" = yes ] && [ "$ALIVE2" = yes ] && [ "$REACHED" = yes ]
