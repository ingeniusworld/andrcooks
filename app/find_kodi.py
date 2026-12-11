"""Print the download address of the newest official Kodi Android release
for one CPU type, within one Kodi major version.

  python3 app/find_kodi.py --arch arm64-v8a --major 21
"""
import argparse
import re
import urllib.request

MIRROR = "https://mirrors.kodi.tv/releases/android/%s/"
FOLDERS = {"arm64-v8a": "arm64-v8a", "armeabi-v7a": "arm"}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--arch", required=True, choices=sorted(FOLDERS))
    p.add_argument("--major", default="21")
    p.add_argument("--version", default="", help="exact version such as 21.2 (default: newest)")
    a = p.parse_args()
    base = MIRROR % FOLDERS[a.arch]
    req = urllib.request.Request(base, headers={"User-Agent": "andrcooks-app-build"})
    page = urllib.request.urlopen(req, timeout=60).read().decode("utf-8", "replace")
    pat = re.compile(r'kodi-(%s\.[0-9.]+)-[A-Za-z]+-%s\.apk' % (re.escape(a.major), re.escape(a.arch)))
    found = {}
    for m in pat.finditer(page):
        found[m.group(1)] = m.group(0)
    if a.version:
        found = {k: v for k, v in found.items() if k == a.version}
    if not found:
        raise SystemExit("no Kodi %s release found for %s at %s" % (a.version or a.major, a.arch, base))
    newest = max(found, key=lambda v: [int(x) for x in v.split(".") if x.isdigit()])
    print(base + found[newest])


if __name__ == "__main__":
    main()
