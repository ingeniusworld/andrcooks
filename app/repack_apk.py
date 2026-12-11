"""Build the ANDRCOOKS Android app from Kodi's official Android app.

Kodi is open source (GPL-2.0-or-later). This unpacks the official APK with
apktool, gives it its own app id, name and artwork so it installs beside a
normal Kodi without clashing, preloads the ANDRCOOKS add-ons and skin into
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

def rename_ids(work, manifest, old_pkg, new_pkg):
    """Give Kodi's content providers and permissions their own names, so the
    app installs beside a normal Kodi. Class names stay as they are."""
    root = ET.fromstring(manifest)
    names = set()
    for el in root.iter():
        auth = el.get(A + "authorities")
        if auth:
            names.update(x for x in auth.split(";") if x.startswith(old_pkg))
        if el.tag == "permission" and (el.get(A + "name") or "").startswith(old_pkg):
            names.add(el.get(A + "name"))
    mapping = {n: new_pkg + n[len(old_pkg):] for n in sorted(names)}
    for old, new in mapping.items():
        print("rename %s -> %s" % (old, new))

    def swap_quoted(text):
        for old, new in mapping.items():
            text = text.replace('"%s"' % old, '"%s"' % new)
            text = text.replace(";%s\"" % old, ";%s\"" % new).replace('"%s;' % old, '"%s;' % new)
        return text

    write(os.path.join(work, "AndroidManifest.xml"), swap_quoted(manifest))
    files = glob.glob(os.path.join(work, "res", "xml*", "*.xml"))
    files += glob.glob(os.path.join(work, "smali*", "**", "*.smali"), recursive=True)
    touched = 0
    for path in files:
        text = read(path)
        new = swap_quoted(text)
        # content://org.xbmc.kodi.media/... style strings inside code
        for old, newname in mapping.items():
            new = new.replace('"content://%s' % old, '"content://%s' % newname)
        if new != text:
            write(path, new)
            touched += 1
    print("files with renamed ids: %d" % touched)

    yml = os.path.join(work, "apktool.yml")
    text = read(yml)
    text, n = re.subn(r"renameManifestPackage:.*", "renameManifestPackage: %s" % new_pkg, text)
    if not n:
        # Newer apktool 2.x leaves empty settings out of apktool.yml.
        text, n = re.subn(r"^packageInfo:\n", "packageInfo:\n  renameManifestPackage: %s\n" % new_pkg,
                          text, count=1, flags=re.M)
    if not n:
        print(text)
        raise SystemExit("apktool.yml has no packageInfo section (apktool 2.x is needed)")
    write(yml, text)


# ------------------------------------------------- classes named by app id

# Kodi's own code finds a few of its Java classes by adding a class name to
# the app id (for example "<app id>.XBMCBroadcastReceiver"). The classes keep
# their org.xbmc.kodi names, so each one gets a small class under the new app
# id that simply extends Kodi's; without it the app closes on start.
CLASSES_BY_APP_ID = ["XBMCBroadcastReceiver"]


def add_app_id_classes(work, old_pkg, new_pkg):
    old_dir = old_pkg.replace(".", "/")
    new_dir = new_pkg.replace(".", "/")
    for name in CLASSES_BY_APP_ID:
        found = glob.glob(os.path.join(work, "smali*", old_dir, name + ".smali"))
        if not found:
            raise SystemExit("Kodi class %s.%s not found" % (old_pkg, name))
        parent_path = found[0]
        parent = read(parent_path)
        head = parent.splitlines()[0]
        if " final " in head:
            write(parent_path, parent.replace(head, head.replace(" final ", " "), 1))
        if "constructor <init>()V" not in parent:
            raise SystemExit("Kodi class %s.%s has no plain constructor" % (old_pkg, name))
        smali_root = parent_path[: parent_path.index(old_dir)]
        out = os.path.join(smali_root, new_dir, name + ".smali")
        os.makedirs(os.path.dirname(out), exist_ok=True)
        write(out, "\n".join([
            ".class public L%s/%s;" % (new_dir, name),
            ".super L%s/%s;" % (old_dir, name),
            "",
            "",
            ".method public constructor <init>()V",
            "    .registers 1",
            "",
            "    invoke-direct {p0}, L%s/%s;-><init>()V" % (old_dir, name),
            "",
            "    return-void",
            ".end method",
            ""]))
        print("added %s.%s (extends %s.%s)" % (new_pkg, name, old_pkg, name))


# ---------------------------------------------------------------- name in code

CONST_STRING = re.compile(r'^(\s*const-string(?:/jumbo)? [vp]\d+, )"(.*)"$')


def rename_in_code(work, old_pkg, new_pkg, name):
    """Messages Kodi's Android screens show, such as "Starting Kodi...",
    are written into its code. Swap the name in those text strings only."""
    changed = set()
    for path in glob.glob(os.path.join(work, "smali*", old_pkg.replace(".", "/"), "**", "*.smali"),
                          recursive=True):
        lines = read(path).split("\n")
        hit = False
        for i, line in enumerate(lines):
            m = CONST_STRING.match(line)
            if m and "ComponentInfo{%s/" % old_pkg in m.group(2):
                # Kodi's "already running?" check names the app id
                lines[i] = line.replace("{%s/" % old_pkg, "{%s/" % new_pkg)
                hit = True
            elif m and kodi_brand.KODI_WORD.search(m.group(2)):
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


def brand_artwork(work, art_dir):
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
    for f in sorted(glob.glob(os.path.join(work, "res", "*", "*"))):
        base = os.path.splitext(os.path.basename(f))[0].lower()
        if f in done or not f.endswith(RASTER) or f.endswith(".9.png"):
            continue
        if "splash" in base:
            art.replace_image(f, art_dir, "splash")
        elif "kodi" in base or "xbmc" in base or "logo" in base or base.startswith("ic_launcher"):
            art.replace_image(f, art_dir, "icon")
        elif "banner" in base:
            art.replace_image(f, art_dir, "banner")
        else:
            continue
        print("picture: %s" % os.path.relpath(f, work))


# ---------------------------------------------------------------- main

def tool(build_tools, name):
    path = os.path.join(build_tools, name)
    if not os.path.exists(path):
        raise SystemExit("%s not found in %s" % (name, build_tools))
    return path


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--apk", required=True, help="official Kodi APK")
    p.add_argument("--addons", required=True, help="folder from fetch_addons.py")
    p.add_argument("--art", default=os.path.join(HERE, "art"))
    p.add_argument("--apktool", required=True, help="apktool jar")
    p.add_argument("--build-tools", required=True, help="Android SDK build-tools folder")
    p.add_argument("--keystore", required=True)
    p.add_argument("--key-alias", default="andrcooks")
    p.add_argument("--package", default="com.andrcooks.tv")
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
    rename_ids(a.work, manifest, old_pkg, a.package)
    add_app_id_classes(a.work, old_pkg, a.package)
    rename_app(a.work, a.name)
    rename_in_code(a.work, old_pkg, a.package, a.name)
    brand_artwork(a.work, a.art)

    assets = os.path.join(a.work, "assets")
    for needed in ("addons", "system"):
        if not os.path.isdir(os.path.join(assets, needed)):
            raise SystemExit("assets/%s missing; this APK is not laid out as expected" % needed)
    kodi_brand.brand_tree(assets, a.addons, a.art, a.name)

    unsigned = a.out + ".unsigned"
    aligned = a.out + ".aligned"
    run("java", "-jar", a.apktool, "b", "-o", unsigned, a.work)
    run(tool(a.build_tools, "zipalign"), "-p", "-f", "4", unsigned, aligned)
    sign = [tool(a.build_tools, "apksigner"), "sign", "--ks", a.keystore,
            "--ks-key-alias", a.key_alias, "--ks-pass", "env:ANDRCOOKS_KS_PASS"]
    if os.environ.get("ANDRCOOKS_KEY_PASS"):
        sign += ["--key-pass", "env:ANDRCOOKS_KEY_PASS"]
    run(*(sign + ["--out", a.out, aligned]))
    os.remove(unsigned)
    os.remove(aligned)
    run(tool(a.build_tools, "apksigner"), "verify", "--print-certs", a.out)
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
