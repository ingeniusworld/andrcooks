"""Build the ANDRCOOKS Android app from Kodi's official Android app.

Kodi is open source (GPL-2.0-or-later). This unpacks the official APK with
apktool, gives it its own app id (com.andrcooks), name and artwork so it
installs beside a normal Kodi without clashing, preloads the ANDRCOOKS add-ons and skin into
its assets, then rebuilds, aligns and signs it.

  python3 app/repack_apk.py --apk kodi.apk --addons build/addons \
      --apktool apktool.jar --build-tools $ANDROID_HOME/build-tools/35.0.0 \
      --keystore key.jks --key-alias andrcooks --out ANDRCOOKS.apk

Passwords come from the ANDRCOOKS_KS_PASS (and optional ANDRCOOKS_KEY_PASS)
environment variables.
"""
import argparse
import glob
import os
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import art  # noqa: E402
import kodi_brand  # noqa: E402
import align16k  # noqa: E402

ANDROID = "http://schemas.android.com/apk/res/android"
A = "{%s}" % ANDROID


def run(*cmd, **kw):
    print("+ " + " ".join(cmd), flush=True)
    return subprocess.run(cmd, check=True, **kw)


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def write(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


# ---------------------------------------------------------------- app id

PKG_RE = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$")


def rename_package(work, old_pkg, new_pkg):
    """Give the app its own id so it installs beside a normal Kodi.

    Kodi's code finds its own Java parts both by its built-in name
    (org.xbmc.kodi) and by the app id, so the two must stay the same. The
    Java parts are moved to the new id, and the name is swapped inside
    Kodi's native libraries too. The new id has the same length as Kodi's,
    so the libraries keep their exact layout."""
    if not PKG_RE.match(new_pkg) or len(new_pkg) != len(old_pkg):
        raise SystemExit("app id %r must be a valid id of %d characters, like %r"
                         % (new_pkg, len(old_pkg), old_pkg))
    old_dir, new_dir = old_pkg.replace(".", "/"), new_pkg.replace(".", "/")
    pairs = [(old_pkg, new_pkg), (old_dir, new_dir)]

    # Java parts: move the folders, then fix every reference
    moved = 0
    for root in glob.glob(os.path.join(work, "smali*")):
        src = os.path.join(root, old_dir)
        if not os.path.isdir(src):
            continue
        dst = os.path.join(root, new_dir)
        for path in glob.glob(os.path.join(src, "**", "*"), recursive=True):
            if os.path.isfile(path):
                target = os.path.join(dst, os.path.relpath(path, src))
                os.makedirs(os.path.dirname(target), exist_ok=True)
                shutil.move(path, target)
                moved += 1
        shutil.rmtree(src)
        parent = os.path.dirname(src)
        while parent != root and not os.listdir(parent):
            os.rmdir(parent)
            parent = os.path.dirname(parent)
    print("Java parts moved to %s: %d" % (new_pkg, moved))

    files = [os.path.join(work, "AndroidManifest.xml")]
    files += glob.glob(os.path.join(work, "res", "**", "*.xml"), recursive=True)
    files += glob.glob(os.path.join(work, "smali*", "**", "*.smali"), recursive=True)
    touched = 0
    for path in files:
        text = read(path)
        new = text
        for old, rep in pairs:
            new = new.replace(old, rep)
        if new != text:
            write(path, new)
            touched += 1
    print("files with the app id changed: %d" % touched)

    # native libraries
    libs = glob.glob(os.path.join(work, "lib", "**", "*.so"), recursive=True)
    if not libs:
        raise SystemExit("no native libraries found in the APK")
    for path in libs:
        with open(path, "rb") as f:
            data = f.read()
        if (b"Java_" + old_pkg.replace(".", "_").encode()) in data:
            # names of this kind are looked up by a hash and can't be swapped
            raise SystemExit("%s links Java by name; this way of renaming won't work"
                             % os.path.basename(path))
        count = 0
        for old, rep in pairs:
            count += data.count(old.encode())
            data = data.replace(old.encode(), rep.encode())
        if count:
            with open(path, "wb") as f:
                f.write(data)
            print("%s: app id changed in %d places" % (os.path.relpath(path, work), count))

    manifest = read(os.path.join(work, "AndroidManifest.xml"))
    if ET.fromstring(manifest).get("package") != new_pkg:
        raise SystemExit("manifest does not carry the new app id")


# ---------------------------------------------------------------- name in code

CONST_STRING = re.compile(r'^(\s*const-string(?:/jumbo)? [vp]\d+, )"(.*)"$')


def rename_in_code(work, pkg, name):
    """Messages Kodi's Android screens show, such as "Starting Kodi...",
    are written into its code. Swap the name in those text strings only."""
    changed = set()
    for path in glob.glob(os.path.join(work, "smali*", pkg.replace(".", "/"), "**", "*.smali"),
                          recursive=True):
        lines = read(path).split("\n")
        hit = False
        for i, line in enumerate(lines):
            m = CONST_STRING.match(line)
            if m and kodi_brand.KODI_WORD.search(m.group(2)):
                text = kodi_brand.KODI_WORD.sub(name, m.group(2))
                lines[i] = '%s"%s"' % (m.group(1), text)
                changed.add(text)
                hit = True
        if hit:
            write(path, "\n".join(lines))
    for text in sorted(changed):
        print("app text: %s" % text[:100])
    print("app text strings renamed: %d" % len(changed))


# ---------------------------------------------------------------- name

def rename_app(work, name):
    changed = 0
    for path in glob.glob(os.path.join(work, "res", "values*", "strings.xml")):
        text = read(path)
        new = re.sub(r"(<string [^>]*>)([^<]*)(</string>)",
                     lambda m: m.group(1) + kodi_brand.KODI_WORD.sub(name, m.group(2)) + m.group(3), text)
        if new != text:
            write(path, new)
            changed += 1
    print("string files renamed: %d" % changed)


# ---------------------------------------------------------------- artwork

RASTER = (".png", ".webp", ".jpg", ".jpeg")


def res_files(work, ref):
    """All files for a resource reference such as @mipmap/ic_launcher."""
    m = re.match(r"@(\w+)/([\w.]+)$", ref or "")
    if not m:
        return []
    kind, name = m.groups()
    out = []
    for d in glob.glob(os.path.join(work, "res", kind + "*")):
        for f in os.listdir(d):
            if os.path.splitext(f)[0] == name and not f.endswith(".9.png"):
                out.append(os.path.join(d, f))
    return out


def new_drawable(work, name, kind, size, art_dir):
    d = os.path.join(work, "res", "drawable-nodpi")
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, name + ".png")
    img = art.make(kind, size, art_dir)
    if kind in ("banner", "background", "splash"):
        img = img.convert("RGB")
    img.save(path, format="PNG")
    return "@drawable/" + name


def brand_icon(work, ref, art_dir, done):
    for path in res_files(work, ref):
        if path in done:
            continue
        done.add(path)
        if path.endswith(RASTER):
            art.replace_image(path, art_dir, "icon")
            print("icon: %s" % os.path.relpath(path, work))
        elif path.endswith(".xml") and "adaptive-icon" in read(path):
            fg = new_drawable(work, "andrcooks_icon_fg", "foreground", (432, 432), art_dir)
            bg = new_drawable(work, "andrcooks_icon_bg", "background", (432, 432), art_dir)
            write(path, '<?xml version="1.0" encoding="utf-8"?>\n'
                        '<adaptive-icon xmlns:android="%s">\n'
                        '    <background android:drawable="%s"/>\n'
                        '    <foreground android:drawable="%s"/>\n'
                        '</adaptive-icon>\n' % (ANDROID, bg, fg))
            print("adaptive icon: %s" % os.path.relpath(path, work))
        else:
            print("left as is (not an image): %s" % os.path.relpath(path, work))


# Launcher icon sizes per density, in pixels.
ICON_DENSITIES = {"ldpi": 36, "mdpi": 48, "hdpi": 72, "xhdpi": 96, "xxhdpi": 144, "xxxhdpi": 192}
VERSION_CODE = "2103001"  # above the crash-fix build (2103000)


def add_launcher_icons(work, art_dir):
    """Give the app an adaptive icon (Android 8+: black background layer, mask
    foreground inside the safe zone), legacy and round icons for every density,
    and raise versionCode so it installs over the crash-fix build."""
    res = os.path.join(work, "res")
    for dens, px in ICON_DENSITIES.items():
        for name, kind in (("andrcooks_launcher", "icon"), ("andrcooks_launcher_round", "round")):
            d = os.path.join(res, "mipmap-" + dens)
            os.makedirs(d, exist_ok=True)
            art.make(kind, (px, px), art_dir).save(os.path.join(d, name + ".png"), format="PNG")
    nodpi = os.path.join(res, "drawable-nodpi")
    os.makedirs(nodpi, exist_ok=True)
    art.make("foreground", (432, 432), art_dir).save(os.path.join(nodpi, "andrcooks_icon_fg.png"), format="PNG")
    art.make("background", (432, 432), art_dir).convert("RGB").save(
        os.path.join(nodpi, "andrcooks_icon_bg.png"), format="PNG")
    adaptive = os.path.join(res, "mipmap-anydpi-v26")
    os.makedirs(adaptive, exist_ok=True)
    for name in ("andrcooks_launcher", "andrcooks_launcher_round"):
        write(os.path.join(adaptive, name + ".xml"),
              '<?xml version="1.0" encoding="utf-8"?>\n'
              '<adaptive-icon xmlns:android="%s">\n'
              '    <background android:drawable="@drawable/andrcooks_icon_bg"/>\n'
              '    <foreground android:drawable="@drawable/andrcooks_icon_fg"/>\n'
              '</adaptive-icon>\n' % ANDROID)
    path = os.path.join(work, "AndroidManifest.xml")
    manifest = read(path)
    root = ET.fromstring(manifest)
    old_code = root.get(A + "versionCode")
    yml_path = os.path.join(work, "apktool.yml")
    yml = read(yml_path) if os.path.exists(yml_path) else ""
    yml_match = re.search(r"(?m)^(\s*versionCode:\s*)'?(\d+)'?\s*$", yml)
    if old_code is None and yml_match:
        # apktool 2.x keeps versionCode in apktool.yml, not in the manifest.
        old_code = yml_match.group(2)
    if old_code is None or int(old_code) >= int(VERSION_CODE):
        raise SystemExit("versionCode %s is not below %s" % (old_code, VERSION_CODE))
    if root.get(A + "versionCode") is not None:
        manifest = manifest.replace('android:versionCode="%s"' % old_code,
                                    'android:versionCode="%s"' % VERSION_CODE, 1)
    if yml_match:
        yml = yml[:yml_match.start()] + yml_match.group(1) + VERSION_CODE + yml[yml_match.end():]
        write(yml_path, yml)
    app = root.find("application")
    for attr, value in (("icon", "@mipmap/andrcooks_launcher"),
                        ("roundIcon", "@mipmap/andrcooks_launcher_round")):
        head, sep, tail = manifest.partition("<application")
        tag, end, rest = tail.partition(">")
        old = app.get(A + attr)
        if old:
            if 'android:%s="%s"' % (attr, old) not in tag:
                raise SystemExit("cannot find application android:%s" % attr)
            tag = tag.replace('android:%s="%s"' % (attr, old), 'android:%s="%s"' % (attr, value))
        else:
            tag += ' android:%s="%s"' % (attr, value)
        manifest = head + sep + tag + end + rest
    write(path, manifest)
    print("launcher icons: adaptive, legacy and round for %d densities; versionCode %s -> %s"
          % (len(ICON_DENSITIES), old_code, VERSION_CODE))


def brand_artwork(
work, art_dir):
    path = os.path.join(work, "AndroidManifest.xml")
    manifest = read(path)
    root = ET.fromstring(manifest)
    done = set()
    icons = set()
    banners = set()
    for el in root.iter():
        for attr in ("icon", "roundIcon", "logo"):
            if el.get(A + attr):
                icons.add(el.get(A + attr))
        if el.get(A + "banner"):
            banners.add(el.get(A + "banner"))
    for ref in sorted(icons):
        brand_icon(work, ref, art_dir, done)

    for ref in sorted(banners):
        files = res_files(work, ref)
        if files and all(f.endswith(RASTER) for f in files):
            for f in files:
                art.replace_image(f, art_dir, "banner")
                done.add(f)
                print("banner: %s" % os.path.relpath(f, work))
        else:
            new = new_drawable(work, "andrcooks_banner", "banner", (640, 360), art_dir)
            manifest = manifest.replace('android:banner="%s"' % ref, 'android:banner="%s"' % new)
            print("banner %s -> %s" % (ref, new))
    write(path, manifest)

    # Splash screen and any other Kodi logo pictures in the app's resources.
    launch = 0
    for f in sorted(glob.glob(os.path.join(work, "res", "*", "*"))):
        base = os.path.splitext(os.path.basename(f))[0].lower()
        if f in done or not f.endswith(RASTER) or f.endswith(".9.png"):
            continue
        if "applaunch" in base:
            # The picture behind the start screen and its permission box.
            art.replace_image(f, art_dir, "launch")
            launch += 1
        elif "splash" in base:
            art.replace_image(f, art_dir, "splash")
        elif "kodi" in base or "xbmc" in base or "logo" in base or base.startswith("ic_launcher"):
            art.replace_image(f, art_dir, "icon")
        elif "banner" in base:
            art.replace_image(f, art_dir, "banner")
        else:
            continue
        print("picture: %s" % os.path.relpath(f, work))
    if not launch:
        raise SystemExit("no start screen picture (applaunch_screen) found to replace")
    brand_colors(work)


# Kodi's blue in the start screen's progress bar, and the reds that replace it.
COLOR_SWAPS = {"#0E5A91": "#8B0000", "#E5F7FF": "#FFD6D6"}
PRINCIPAL = "#FF3030"


def brand_colors(work):
    changed = []
    for f in sorted(glob.glob(os.path.join(work, "res", "*", "*.xml"))):
        text = read(f)
        new = text
        for old, rep in COLOR_SWAPS.items():
            # apktool writes colors with an alpha part, like #ff0e5a91.
            new = re.sub(r"#(ff)?%s\b" % old[1:], lambda m: "#" + (m.group(1) or "") + rep[1:],
                         new, flags=re.I)
        new = re.sub(r'(<color name="principal_color">)[^<]*(</color>)', r"\g<1>%s\g<2>" % PRINCIPAL, new)
        if new != text:
            write(f, new)
            changed.append(os.path.relpath(f, work))
    print("colors: %s" % (", ".join(changed) or "none changed"))


# ---------------------------------------------------------------- main

def tool(build_tools, name):
    path = os.path.join(build_tools, name)
    if not os.path.exists(path):
        raise SystemExit("%s not found in %s" % (name, build_tools))
    return path


def verify_alignment(apk, build_tools):
    """Fail unless the APK is zip-aligned for 16 KB pages and every native
    library inside it has 16 KB aligned LOAD segments."""
    import tempfile
    import zipfile
    zipalign = subprocess.run([tool(build_tools, "zipalign"), "-c", "-P", "16", "-v", "4", apk],
                              capture_output=True, text=True)
    tail = [l for l in zipalign.stdout.splitlines()
            if "Verification" in l or "NOT" in l or "BAD" in l or ".so" in l and "uncompressed" in l]
    print("zipalign -c -P 16 -v 4: %s" % ("; ".join(l.strip() for l in tail) or zipalign.stdout.strip()[-200:]))
    if zipalign.returncode != 0:
        raise SystemExit("APK is not zip-aligned for 16 KB pages")
    checked, bad = 0, []
    with zipfile.ZipFile(apk) as z, tempfile.TemporaryDirectory() as tmp:
        for name in z.namelist():
            if name.startswith("lib/") and name.endswith(".so"):
                data = z.read(name)
                checked += 1
                if not align16k.check(data):
                    bad.append(name)
                path = os.path.join(tmp, os.path.basename(name))
                with open(path, "wb") as f:
                    f.write(data)
                out = subprocess.run(["readelf", "-lW", path], capture_output=True, text=True).stdout
                aligns = sorted({l.split()[-1] for l in out.splitlines() if l.strip().startswith("LOAD")})
                print("readelf %s LOAD align %s" % (name, " ".join(aligns)))
    if not checked or bad:
        raise SystemExit("native libraries not aligned for 16 KB pages: %s" % (", ".join(bad) or "none found"))
    with zipfile.ZipFile(apk) as z:
        unsafe = [n for n in z.namelist() if n.startswith("lib/") and n.endswith(".so")
                  and align16k.relro_unsafe_on_16k(z.read(n))]
        kodis = [n for n in z.namelist() if n.startswith("lib/") and n.endswith("/libkodi.so")]
        nofiles = [n for n in kodis if b"getFilesDir\0()Ljava/io/File;" not in z.read(n)]
    if unsafe:
        raise SystemExit("RELRO unsafe on 16 KB pages: %s" % ", ".join(unsafe))
    if not kodis or nofiles:
        raise SystemExit("libkodi.so does not use the files folder: %s" % (", ".join(nofiles) or "no libkodi.so"))
    print("no library has RELRO that is unsafe on 16 KB pages; libkodi.so uses the files folder")
    print("all %d native libraries in the APK are aligned for 16 KB pages" % checked)


def use_files_dir(work, libs):
    """xbmc PR 28129: Splash.SetupEnvironment and the native SetupEnv both use
    the cache folder for the extracted APK assets. Point both at the files
    folder instead."""
    changed = 0
    for path in glob.glob(os.path.join(work, "smali*", "**", "Splash.smali"), recursive=True):
        text = read(path)
        old = ";->getCacheDir()Ljava/io/File;"
        n = text.count(old)
        if n != 1:
            raise SystemExit("%s: expected one getCacheDir call, found %d" % (path, n))
        write(path, text.replace(old, ";->getFilesDir()Ljava/io/File;"))
        changed += 1
    if not changed:
        raise SystemExit("Splash.smali not found")
    kodis = glob.glob(os.path.join(libs, "*", "libkodi.so"))
    if not kodis:
        raise SystemExit("libkodi.so not found")
    for path in kodis:
        align16k.use_files_dir(path)
    print("extracted app files moved from the cache folder to the files folder: "
          "%d Splash, %d libkodi.so" % (changed, len(kodis)))


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--apk", required=True, help="official Kodi APK")
    p.add_argument("--addons", required=True, help="folder from fetch_addons.py")
    p.add_argument("--art", default=os.path.join(HERE, "art"))
    p.add_argument("--apktool", required=True, help="apktool jar")
    p.add_argument("--build-tools", required=True, help="Android SDK build-tools folder")
    p.add_argument("--keystore", required=True)
    p.add_argument("--key-alias", default="andrcooks")
    p.add_argument("--package", default="com.andrcooks",
                   help="app id, the same length as Kodi's (13 characters)")
    p.add_argument("--name", default="ANDRCOOKS")
    p.add_argument("--work", default="build/apk-work")
    p.add_argument("--out", required=True)
    a = p.parse_args()

    if os.path.exists(a.work):
        shutil.rmtree(a.work)
    run("java", "-jar", a.apktool, "d", "-f", "-o", a.work, a.apk)

    manifest = read(os.path.join(a.work, "AndroidManifest.xml"))
    old_pkg = ET.fromstring(manifest).get("package")
    print("Kodi app id: %s -> %s" % (old_pkg, a.package))
    rename_package(a.work, old_pkg, a.package)
    rename_app(a.work, a.name)
    rename_in_code(a.work, a.package, a.name)
    brand_artwork(a.work, a.art)
    add_launcher_icons(a.work, a.art)

    assets = os.path.join(a.work, "assets")
    for needed in ("addons", "system"):
        if not os.path.isdir(os.path.join(assets, needed)):
            raise SystemExit("assets/%s missing; this APK is not laid out as expected" % needed)
    kodi_brand.brand_tree(assets, a.addons, a.art, a.name)

    # Kodi 21.3's native libraries are aligned for 4 KB memory pages. On a
    # device with 16 KB pages they fail to load and the app closes right
    # after the splash screen, so realign every library of every ABI.
    libs = os.path.join(a.work, "lib")
    done = align16k.align_tree(libs) if os.path.isdir(libs) else []
    if not done:
        raise SystemExit("no native libraries found to align for 16 KB pages")
    bad = [p for p in done if not align16k.check(open(p, "rb").read())]
    if bad:
        raise SystemExit("not aligned for 16 KB pages: %s" % ", ".join(bad))
    print("native libraries aligned for 16 KB pages: %d" % len(done))

    # On 16 KB pages the loader rounds RELRO protection to whole 16 KB pages,
    # which can make writable data read-only (the app then crashes with
    # SIGSEGV SEGV_ACCERR, seen in libc++_shared.so) or take execute access
    # from code. Drop RELRO from the libraries where that can happen.
    relro = align16k.fix_relro_tree(libs)
    for path, why in relro:
        print("RELRO dropped for 16 KB pages: %s (%s)" % (os.path.relpath(path, libs), why))
    print("libraries with RELRO dropped for 16 KB pages: %d" % len(relro))
    left = [p for p in done if align16k.relro_unsafe_on_16k(open(p, "rb").read())]
    if left:
        raise SystemExit("RELRO still unsafe on 16 KB pages: %s" % ", ".join(left))

    # Backport of xbmc PR 28129: keep the extracted app files in the files
    # folder instead of the cache folder, which Android may clear.
    use_files_dir(a.work, libs)

    unsigned = a.out + ".unsigned"
    aligned = a.out + ".aligned"
    run("java", "-jar", a.apktool, "b", "-o", unsigned, a.work)
    # -P 16: uncompressed libraries start on a 16 KB boundary (-P cannot be combined with -p)
    run(tool(a.build_tools, "zipalign"), "-P", "16", "-f", "4", unsigned, aligned)
    sign = [tool(a.build_tools, "apksigner"), "sign", "--ks", a.keystore,
            "--ks-key-alias", a.key_alias, "--ks-pass", "env:ANDRCOOKS_KS_PASS"]
    if os.environ.get("ANDRCOOKS_KEY_PASS"):
        sign += ["--key-pass", "env:ANDRCOOKS_KEY_PASS"]
    run(*(sign + ["--out", a.out, aligned]))
    os.remove(unsigned)
    os.remove(aligned)
    run(tool(a.build_tools, "apksigner"), "verify", "--print-certs", a.out)
    verify_alignment(a.out, a.build_tools)
    badging = subprocess.run([tool(a.build_tools, "aapt2"), "dump", "badging", a.out],
                             capture_output=True, text=True).stdout
    for line in badging.splitlines():
        if line.startswith(("package:", "application-label:", "application:", "native-code:",
                            "sdkVersion:", "targetSdkVersion:", "leanback-launchable")):
            print(line)
    if "package: name='%s'" % a.package not in badging:
        raise SystemExit("built APK does not carry the app id %s" % a.package)
    print("built %s (%.1f MB)" % (a.out, os.path.getsize(a.out) / 1e6))


if __name__ == "__main__":
    main()
