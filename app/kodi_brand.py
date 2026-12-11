"""Turn an unpacked Kodi install tree into the ANDRCOOKS app.

The tree is what Kodi calls special://xbmc: the folder that holds addons/,
system/, media/ and so on. On Android that is the APK's assets/ folder.

What this does:
  * copies the preloaded add-ons into addons/
  * lists them in system/addon-manifest.xml as optional system add-ons, so
    Kodi enables them on first launch (they can still be updated and disabled)
  * makes skin.andrcooks the default skin
  * lets add-on updates come from any repository, so ANDRCOOKS keeps updating
    from its own repository
  * replaces the Kodi name in the interface text with the app name
  * swaps the splash screen and icons in media/ for ANDRCOOKS artwork

Used by repack_apk.py (Android) and by the desktop check in the README.
"""
import argparse
import os
import re
import shutil

import art

DEFAULT_SKIN = "skin.andrcooks"
APP_ADDONS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "addons")


def copy_addons(tree, addons_src):
    """Copy every add-on folder from addons_src into tree/addons.
    An add-on that Kodi already ships keeps Kodi's own copy.
    Returns the list of add-on ids copied."""
    dest_root = os.path.join(tree, "addons")
    ids = []
    for name in sorted(os.listdir(addons_src)):
        src = os.path.join(addons_src, name)
        if not os.path.isfile(os.path.join(src, "addon.xml")):
            continue
        dest = os.path.join(dest_root, name)
        if os.path.exists(dest):
            print("kept Kodi's own %s" % name)
            continue
        shutil.copytree(src, dest)
        ids.append(name)
    return ids


def add_to_manifest(tree, ids):
    path = os.path.join(tree, "system", "addon-manifest.xml")
    with open(path, encoding="utf-8") as f:
        text = f.read()
    added = []
    for addon_id in ids:
        if re.search(r">\s*%s\s*<" % re.escape(addon_id), text):
            continue
        text = text.replace("</addons>", '  <addon optional="true">%s</addon>\n</addons>' % addon_id, 1)
        added.append(addon_id)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return added


def set_setting_default(text, setting_id, value):
    """Change <default> of one setting in a Kodi settings.xml text."""
    pattern = re.compile(
        r'(<setting id="%s"[^>]*>.*?<default>)(.*?)(</default>)' % re.escape(setting_id), re.S)
    new, n = pattern.subn(lambda m: m.group(1) + value + m.group(3), text, count=1)
    if n != 1:
        raise SystemExit("setting %s not found in settings.xml" % setting_id)
    return new


def change_settings(tree, skin=DEFAULT_SKIN):
    path = os.path.join(tree, "system", "settings", "settings.xml")
    with open(path, encoding="utf-8") as f:
        text = f.read()
    text = set_setting_default(text, "lookandfeel.skin", skin)
    text = set_setting_default(text, "addons.updatemode", "1")
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


KODI_WORD = re.compile(r"\bKodi\b")


def rename_in_strings(tree, app_name):
    """Replace the word Kodi in every language's interface text.
    Only the quoted text of msgid/msgstr lines is touched; ids, links and
    lowercase kodi (as in kodi.tv) stay as they are."""
    changed_files = 0
    addons = os.path.join(tree, "addons")
    for name in os.listdir(addons):
        if not name.startswith("resource.language."):
            continue
        po = os.path.join(addons, name, "resources", "strings.po")
        if not os.path.isfile(po):
            continue
        with open(po, encoding="utf-8") as f:
            lines = f.readlines()
        out, changed, in_body = [], False, False
        for line in lines:
            in_body = in_body or line.startswith("msgctxt ")  # skip the file header
            if in_body and line.startswith(("msgid ", "msgstr ", '"')) and "Kodi" in line:
                new = KODI_WORD.sub(app_name, line)
                changed = changed or new != line
                line = new
            out.append(line)
        if changed:
            with open(po, "w", encoding="utf-8") as f:
                f.writelines(out)
            changed_files += 1
    return changed_files


def replace_media(tree, art_dir):
    """Swap Kodi's splash and icons in media/ for ANDRCOOKS artwork,
    keeping each file's size and format."""
    media = os.path.join(tree, "media")
    done = []
    if not os.path.isdir(media):
        return done
    for name in os.listdir(media):
        low = name.lower()
        path = os.path.join(media, name)
        if not low.endswith((".png", ".jpg", ".jpeg", ".webp")):
            continue
        if low.startswith("vendor_icon"):
            art.replace_image(path, art_dir, kind="glyph")
        elif low.startswith("vendor_logo"):
            art.replace_image(path, art_dir, kind="wordmark")
        elif low.startswith("splash"):
            art.replace_image(path, art_dir, kind="splash")
        elif low.startswith("icon") or low.startswith("logo"):
            art.replace_image(path, art_dir, kind="icon")
        elif low.startswith("banner"):
            art.replace_image(path, art_dir, kind="banner")
        else:
            continue
        done.append(name)
    return done


def brand_tree(tree, addons_src, art_dir, app_name="ANDRCOOKS", skin=DEFAULT_SKIN):
    ids = copy_addons(tree, addons_src)
    # Add-ons made only for the app, like the one that opens ANDRCOOKS at start.
    if os.path.isdir(APP_ADDONS):
        ids += copy_addons(tree, APP_ADDONS)
    if skin not in ids and not os.path.isdir(os.path.join(tree, "addons", skin)):
        raise SystemExit("default skin %s is missing from the add-ons" % skin)
    added = add_to_manifest(tree, ids)
    change_settings(tree, skin)
    n_po = rename_in_strings(tree, app_name)
    media = replace_media(tree, art_dir)
    print("add-ons preloaded: %s" % ", ".join(ids))
    print("added to addon-manifest.xml: %s" % ", ".join(added))
    print("default skin: %s; add-on updates from any repository" % skin)
    print("language files renamed: %d" % n_po)
    print("media replaced: %s" % ", ".join(media))
    return ids


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("tree", help="Kodi install tree (special://xbmc)")
    p.add_argument("addons", help="folder of unpacked add-ons to preload")
    p.add_argument("--art", required=True, help="folder with icon.png, fanart.jpg, wordmark.png")
    p.add_argument("--name", default="ANDRCOOKS")
    p.add_argument("--skin", default=DEFAULT_SKIN)
    a = p.parse_args()
    brand_tree(a.tree, a.addons, a.art, a.name, a.skin)


if __name__ == "__main__":
    main()
