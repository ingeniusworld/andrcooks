# ANDRCOOKS app for Android and Fire TV

The ANDRCOOKS app is a stand-alone Android app that opens straight into
ANDRCOOKS. It is built from Kodi's official Android release and comes with
these already installed and turned on:

- the ANDRCOOKS add-on and the ANDRCOOKS repository (so it keeps updating)
- the ANDRCOOKS skin, set as the skin from the first launch
- CocoScrapers and everything the add-ons need

It has its own name, icon, TV banner and splash screen, and its own app id
(`com.andrcooks`), so it installs next to a normal Kodi without touching it.

## Which file to install

| Device | File |
| --- | --- |
| Phones, tablets and Android TV boxes | `ANDRCOOKS-<version>-arm64-v8a.apk` |
| Fire TV Sticks and Fire TV Cube, and older 32-bit Android boxes | `ANDRCOOKS-<version>-armeabi-v7a.apk` |

If one doesn't install, use the other.

## Installing

The app isn't in Google Play or the Amazon Appstore, so it installs from the
download link.

**Android phone or tablet:** open the download link, open the APK, and allow
your browser to install apps when Android asks.

**Fire TV:** install the free **Downloader** app from the Amazon Appstore.
Then go to Settings > My Fire TV > Developer Options > Install Unknown Apps
and turn it on for Downloader. (If Developer Options is missing, open
Settings > My Fire TV > About and click the device name seven times.) Open
Downloader, enter the download link and install.

Streams need a debrid or Easynews account, set up in ANDRCOOKS under
Tools > Settings, just like the Kodi add-on.

## How it is built

The **ANDRCOOKS app** workflow (`.github/workflows/andrcooks-app.yml`) builds
both APKs on GitHub. Run it from the Actions tab with **Run workflow**; the
APKs appear as downloads on the finished run. It also runs on pull requests
that change the app.

1. `find_kodi.py` finds the newest official Kodi 21 release for each CPU type.
2. `fetch_addons.py` gathers the ANDRCOOKS add-ons from this repository and
   their dependencies from the CocoScrapers repository and Kodi's official
   add-on repository.
3. `repack_apk.py` unpacks Kodi's APK with apktool and gives it the ANDRCOOKS
   app id, name and artwork. Kodi's code finds its own parts by the app id, so
   its Java parts move to `com.andrcooks` and the same name is swapped inside
   its native libraries (the id has the same length as `org.xbmc.kodi`, so the
   libraries keep their layout). The start screen messages say ANDRCOOKS,
   the picture behind them is the ANDRCOOKS logo instead of Kodi's, and its
   progress bar is red. It
   then calls `kodi_brand.py`, which preloads the
   add-ons and skin (plus `addons/service.andrcooks.autostart`, which opens
   the ANDRCOOKS add-on once the home screen is ready; Back leads to the home
   screen, and it can be turned off in its settings), makes the ANDRCOOKS skin
   the default, lets add-ons update
   from the ANDRCOOKS repository, names the device ANDRCOOKS and replaces the
   Kodi name in the interface text and add-on descriptions of everything in
   the app (license files and credits are kept). In the ANDRCOOKS add-on,
   skin and skin helper it also replaces the Umbrella and Umbrestuary names
   left on their screens, dialogs and log and changelog viewers, and the
   app leaves out System info > Privacy policy, which is Kodi's own policy.
   Names the add-on sends to outside services stay. Kodi's version check, which
   only offers Kodi updates, is left out. Then it rebuilds, aligns and signs the APK.
4. The "Start on Android" job installs the arm64 file and Kodi's own app on an
   Android 11 emulator, opens each one and reports whether it stays open.

### Signing key

Android only installs an update over the app when both are signed with the
same key. Builds use the key stored in the repository secrets
`ANDRCOOKS_KEYSTORE_B64` (the keystore file, base64) and `ANDRCOOKS_KS_PASS`
(its password), with the key alias `andrcooks`. Without those secrets the
build is signed with a one-off key, which is fine for testing but means the
next build has to be installed fresh.

### Checking on a computer

`kodi_brand.py` works on any unpacked Kodi folder, so the preload can be
checked on desktop Kodi:

```
python3 app/fetch_addons.py --codename nexus --out /tmp/addons
cp -a /usr/share/kodi /tmp/kodi
python3 app/kodi_brand.py /tmp/kodi /tmp/addons --art app/art
KODI_HOME=/tmp/kodi HOME=/tmp/home kodi
```

## Limits

- System info still gives the version number of the Kodi engine (21.3) and
  its build date, and the log still says Kodi, because that text is built
  into Kodi's program code.
- Windows and other systems aren't built yet.

## License and credits

Kodi is © Team Kodi / XBMC Foundation and licensed under the GNU General
Public License, version 2 or later. The ANDRCOOKS app is an unofficial,
modified build of Kodi and isn't made or supported by Team Kodi; it carries no
Kodi name or logo as its own. The exact Kodi source for each build is the
release tag of the same version at https://github.com/xbmc/xbmc (for example
`21.2-Omega`), and every change made to it is in this folder. ANDRCOOKS is
based on Umbrella (GPL-3.0); the skin is based on Umbrestuary and Estuary.
