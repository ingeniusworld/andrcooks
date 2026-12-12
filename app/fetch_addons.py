"""Gather the add-ons the ANDRCOOKS app ships with, plus everything they need.

Starts from the ANDRCOOKS add-ons in this repository, then fills in their
dependencies from the CocoScrapers repository and Kodi's official add-on
repository, and unpacks them all into one folder.

  python3 app/fetch_addons.py --codename omega --out build/addons \
      --have path/to/kodi/addons
"""
import argparse
import gzip
import io
import os
import shutil
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)

ROOTS = [
    "plugin.video.andrcooks",
    "repository.andrcooks",
    "skin.andrcooks",
    "script.module.cocoscrapers",
]

COCO = "https://raw.githubusercontent.com/not-coco-joe/repository.cocoscrapers/master/zips/"
KODI = "https://mirrors.kodi.tv/addons/%s/"

# Imports provided by Kodi itself rather than by an add-on.
CORE_PREFIXES = ("xbmc.", "kodi.")


def _fetch_once(url):
    req = urllib.request.Request(url, headers={"User-Agent": "andrcooks-app-build"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


def fetch(url, tries=4):
    """Download url, trying again after a dropped or timed-out connection."""
    import time
    for n in range(1, tries + 1):
        try:
            return _fetch_once(url)
        except (OSError, urllib.error.URLError) as e:
            if n == tries:
                raise
            print("download failed (%s), trying again: %s" % (e, url), file=sys.stderr)
            time.sleep(5 * n)


class Source:
    def __init__(self, name, base, local=False, gz=False):
        self.name, self.base, self.local = name, base, local
        if local:
            data = open(os.path.join(base, "addons.xml"), "rb").read()
        else:
            data = fetch(base + ("addons.xml.gz" if gz else "addons.xml"))
            if gz:
                data = gzip.decompress(data)
        self.addons = {}
        for el in ET.fromstring(data).findall("addon"):
            self.addons[el.get("id")] = el

    def zip_bytes(self, addon_id):
        ver = self.addons[addon_id].get("version")
        rel = "%s/%s-%s.zip" % (addon_id, addon_id, ver)
        if self.local:
            return open(os.path.join(self.base, rel), "rb").read()
        return fetch(self.base + rel)


def requires(el):
    out = []
    req = el.find("requires")
    if req is None:
        return out
    for imp in req.findall("import"):
        if imp.get("optional") == "true":
            continue
        out.append(imp.get("addon"))
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--codename", default="omega", help="Kodi version folder: nexus (20) or omega (21)")
    p.add_argument("--out", required=True)
    p.add_argument("--have", action="append", default=[],
                   help="add-ons folder of the Kodi build; add-ons already there are not fetched")
    p.add_argument("--no-official", action="store_true",
                   help="skip Kodi's official repository (for offline checks only)")
    a = p.parse_args()

    sources = [Source("ANDRCOOKS", os.path.join(REPO, a.codename, "zips"), local=True),
               Source("CocoScrapers", COCO)]
    if not a.no_official:
        sources.append(Source("Kodi", KODI % a.codename, gz=True))

    have = set()
    for d in a.have:
        have.update(os.listdir(d))

    if os.path.exists(a.out):
        shutil.rmtree(a.out)
    os.makedirs(a.out)

    todo, done, missing = list(ROOTS), set(), []
    while todo:
        addon_id = todo.pop(0)
        if addon_id in done or addon_id.startswith(CORE_PREFIXES) or addon_id in have:
            continue
        done.add(addon_id)
        src = next((s for s in sources if addon_id in s.addons), None)
        if src is None:
            missing.append(addon_id)
            continue
        with zipfile.ZipFile(io.BytesIO(src.zip_bytes(addon_id))) as z:
            for info in z.infolist():
                name = info.filename.replace("\\", "/")
                if not name.startswith(addon_id + "/") or ".." in name.split("/"):
                    raise SystemExit("unexpected path %r in %s" % (name, addon_id))
            z.extractall(a.out)
        el = src.addons[addon_id]
        print("%-40s %-10s from %s" % (addon_id, el.get("version"), src.name))
        todo.extend(requires(el))

    if missing:
        print("not found in any source: %s" % ", ".join(missing), file=sys.stderr)
        if not a.no_official:
            sys.exit(1)


if __name__ == "__main__":
    main()
