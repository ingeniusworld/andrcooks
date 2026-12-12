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
import glob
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
    # The name the device shows in system info and on the network (Kodi by default).
    text = set_setting_default(text, "services.devicename", "ANDRCOOKS")
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


KODI_WORD = re.compile(r"\b(Kodi|KODI)\b(?!\.[a-z])")  # not web addresses like Kodi.tv

# Add-ons left out of the app: the version check only tells people to update
# Kodi, which does not apply to the ANDRCOOKS app.
DROPPED_ADDONS = ["service.xbmc.versioncheck"]


# The ANDRCOOKS add-on, skin and skin helper came from Umbrella and
# Umbrestuary, and some of their screens still use those names or a lowercase
# kodi. In these add-ons those words become the app's name too.
OWN_ADDONS = ["plugin.video.andrcooks", "skin.andrcooks", "script.umbrestuary.helper"]
OWN_WORD = re.compile(r"\b(Kodi|KODI|kodi|Umbrella|UMBRELLA|umbrella)\b(?!\.[a-zA-Z])")
# The add-on's choice of log file is labelled with the file names.
LOG_LABELS = {'"kodi.log"': '"%s log"', '"kodi.Log"': '"%s log"', '"umbrella.log"': '"%s add-on log"'}


def _rename_po(po, app_name, word=KODI_WORD, labels=None):
    """Replace Kodi in the quoted text of msgid/msgstr lines. Ids, links and
    lowercase kodi (as in kodi.tv) stay as they are."""
    with open(po, encoding="utf-8") as f:
        lines = f.readlines()
    out, changed, in_body = [], False, False
    for line in lines:
        in_body = in_body or line.startswith("msgctxt ")  # skip the file header
        if in_body and line.startswith(("msgid ", "msgstr ", '"')):
            new = line
            for old, label in (labels or {}).items():
                new = new.replace(" " + old, " " + label % app_name)
            new = word.sub(app_name, new)
            changed = changed or new != line
            line = new
        out.append(line)
    if changed:
        with open(po, "w", encoding="utf-8") as f:
            f.writelines(out)
    return changed


def rename_in_strings(tree, app_name):
    """Replace the word Kodi in the interface text of Kodi and of every
    add-on in the app, in every language; in the ANDRCOOKS add-ons also
    Umbrella."""
    changed_files = 0
    addons = os.path.join(tree, "addons")
    for po in glob.glob(os.path.join(addons, "*", "**", "strings.po"), recursive=True):
        own = os.path.relpath(po, addons).split(os.sep)[0] in OWN_ADDONS
        if own:
            changed_files += _rename_po(po, app_name, OWN_WORD, LOG_LABELS)
        else:
            changed_files += _rename_po(po, app_name)
    return changed_files


# Other words a viewer can read in the ANDRCOOKS add-on, skin and skin
# helper: dialog titles, messages, menus and the log and changelog viewers.
# Names the add-on sends to outside services (user agents, sign-in app
# names) and the credits stay. Each line is: add-on, files, old text, new
# text, how many times it appears; the build stops if a count changes, so an
# add-on update can't slip one past.
APP_TEXT = [
    ("plugin.video.andrcooks", "**/*.py", "[COLOR %s]Umbrella[/COLOR]", "[COLOR %s]{app}[/COLOR]", 1),
    ("plugin.video.andrcooks", "**/*.py", "[COLOR %s]Umbrella Settings[/COLOR]", "[COLOR %s]{app} Settings[/COLOR]", 10),
    ("plugin.video.andrcooks", "**/*.py", "heading='Umbrella'", "heading='{app}'", 3),
    ("plugin.video.andrcooks", "**/*.py", "kwargs.get('heading','Umbrella')", "kwargs.get('heading','{app}')", 1),
    ("plugin.video.andrcooks", "**/*.py", "'Umbrella Art'", "'{app} Art'", 1),
    ("plugin.video.andrcooks", "**/*.py", "'Umbrella Icons'", "'{app} Icons'", 1),
    ("plugin.video.andrcooks", "**/*.py", "'Umbrella - PunchPlay'", "'{app} - PunchPlay'", 5),
    ("plugin.video.andrcooks", "**/*.py", "'Umbrella - Floppy'", "'{app} - Floppy'", 2),
    ("plugin.video.andrcooks", "**/*.py", "heading='Kodi Commands'", "heading='{app} Commands'", 1),
    ("plugin.video.andrcooks", "**/*.py", "'Quit Kodi'", "'Quit {app}'", 1),
    ("plugin.video.andrcooks", "**/*.py", "folderName='Umbrella'", "folderName='{app}'", 2),
    ("plugin.video.andrcooks", "**/*.py", "'[B]%s -  v%s - ChangeLog[/B]' % (name, addon_version)",
     "'[B]%s -  v%s - ChangeLog[/B]' % ('{app}', addon_version)", 1),
    ("plugin.video.andrcooks", "**/*.py", "heading = '[B]%s -  LogFile[/B]' % name",
     "heading = '[B]%s -  LogFile[/B]' % ('{app}' if name.lower() == 'kodi' else '{app} Add-on')", 1),
    ("plugin.video.andrcooks", "**/*.py", "re-authorize in Umbrella settings", "re-authorize in {app} settings", 1),
    ("plugin.video.andrcooks", "**/*.py", "Umbrella cannot complete a 2FA login", "{app} cannot complete a 2FA login", 1),
    ("plugin.video.andrcooks", "**/*.py", "The Umbrella PunchPlay client ID", "The {app} PunchPlay client ID", 1),
    ("plugin.video.andrcooks", "**/*.py", "Unable to register Umbrella with Floppy", "Unable to register {app} with Floppy", 1),
    ("plugin.video.andrcooks", "**/*.py", "permissions required by Umbrella.", "permissions required by {app}.", 2),
    ("plugin.video.andrcooks", "**/*.py", "do not exist in Kodi Sources.  Would you like to run full setup of Library Folders to Kodi Sources now?",
     "do not exist in your video sources.  Would you like to run full setup of Library Folders to your video sources now?", 1),
    ("plugin.video.andrcooks", "**/*.py", "'Kodi or the download worker stopped", "'{app} or the download worker stopped", 1),
    ("skin.andrcooks", "xml/Custom_1117_ExtraInfoContent.xml", "to work for Umbrella.", "to work for {app}.", 1),
    ("skin.andrcooks", "xml/Custom_1117_ExtraInfoContent.xml", "path you like within Umbrella.", "path you like within {app}.", 1),
    ("skin.andrcooks", "xml/Custom_1117_ExtraInfoContent.xml", "How to fix Kodi crashes", "How to fix {app} crashes", 1),
    ("skin.andrcooks", "xml/Custom_1117_ExtraInfoContent.xml", "go into the Umbrella addon", "go into the {app} addon", 1),
    # System info > Privacy policy shows Kodi's own policy, which is not the
    # app's to rebrand, so the app leaves that page out.
    ("skin.andrcooks", "xml/SettingsSystemInfo.xml", "<description>Button Privacy policy</description>",
     "<description>Button Privacy policy</description>\n\t\t\t\t\t<visible>false</visible>", 1),
    ("script.umbrestuary.helper", "addon.xml", 'name="Umbrestuary Helper"', 'name="{app} Skin Helper"', 1),
    ("script.umbrestuary.helper", "addon.xml", "Umbrestuary Helper for the Umbrestuary Skin.", "Helper for the {app} skin.", 3),
    ("script.umbrestuary.helper", "**/*.py", 'dialog.ok("Umbrestuary",', 'dialog.ok("{app}",', 4),
    ("script.umbrestuary.helper", "**/*.py", 'title = "Umbrestuary"', 'title = "{app}"', 1),
]


def rename_app_text(tree, app_name):
    """Make the APP_TEXT changes; stop the build if any text has moved."""
    addons = os.path.join(tree, "addons")
    done = 0
    for addon_id, pattern, old, new, count in APP_TEXT:
        new = new.replace("{app}", app_name)
        files = sorted(glob.glob(os.path.join(addons, addon_id, pattern), recursive=True))
        found = 0
        for path in files:
            with open(path, encoding="utf-8") as f:
                text = f.read()
            n = text.count(old)
            if n:
                found += n
                with open(path, "w", encoding="utf-8") as f:
                    f.write(text.replace(old, new))
        if found != count:
            raise SystemExit("%s: expected %r %d times in %s, found %d"
                             % (addon_id, old, count, pattern, found))
        done += found
    return done


ADDON_TEXT = re.compile(r'(<(summary|description|disclaimer)\b[^>]*>)(.*?)(</\2>)', re.S)
ADDON_NAME = re.compile(r'(<addon\b[^>]*?\bname=")([^"]*)(")')


def rename_addon_text(tree, app_name):
    """Replace Kodi in add-on names, summaries and descriptions that show in
    the add-on browser. Ids, versions and links are left alone."""
    changed = 0
    for path in glob.glob(os.path.join(tree, "addons", "*", "addon.xml")):
        with open(path, encoding="utf-8") as f:
            text = f.read()
        new = ADDON_TEXT.sub(lambda m: m.group(1) + KODI_WORD.sub(app_name, m.group(3)) + m.group(4), text)
        new = ADDON_NAME.sub(lambda m: m.group(1) + KODI_WORD.sub(app_name, m.group(2)) + m.group(3), new, count=1)
        if new != text:
            with open(path, "w", encoding="utf-8") as f:
                f.write(new)
            changed += 1
    return changed


# Kodi's own add-on repository, described without the Kodi name.
OFFICIAL_REPO = "repository.xbmc.org"
OFFICIAL_REPO_TEXT = {
    "name": "Official add-on repository",
    "summary": "Install add-ons from the official add-on repository",
    "description": "Download and install add-ons from the official add-on repository.",
}


def rename_official_repo(tree):
    path = os.path.join(tree, "addons", OFFICIAL_REPO, "addon.xml")
    if not os.path.isfile(path):
        return False
    with open(path, encoding="utf-8") as f:
        text = f.read()
    text = ADDON_NAME.sub(lambda m: m.group(1) + OFFICIAL_REPO_TEXT["name"] + m.group(3), text, count=1)
    for tag in ("summary", "description"):
        text = re.sub(r'(<%s\b[^>]*lang="en(_GB)?"[^>]*>)(.*?)(</%s>)' % (tag, tag),
                      lambda m: m.group(1) + OFFICIAL_REPO_TEXT[tag] + m.group(4), text, flags=re.S)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return True


def rename_skin_setup(tree, app_name, skin=DEFAULT_SKIN):
    """The skin's first-start note is titled with the name of the skin it was
    based on; title it with the app's name (credits elsewhere stay)."""
    path = os.path.join(tree, "addons", skin, "xml", "Custom_1116_StartHelp.xml")
    if not os.path.isfile(path):
        return False
    with open(path, encoding="utf-8") as f:
        text = f.read()
    new = text.replace('value="Umbrestuary Setup"', 'value="%s Setup"' % app_name)
    if new != text:
        with open(path, "w", encoding="utf-8") as f:
            f.write(new)
    return new != text


def drop_addons(tree):
    dropped = []
    manifest = os.path.join(tree, "system", "addon-manifest.xml")
    with open(manifest, encoding="utf-8") as f:
        text = f.read()
    for addon_id in DROPPED_ADDONS:
        folder = os.path.join(tree, "addons", addon_id)
        if os.path.isdir(folder):
            shutil.rmtree(folder)
            dropped.append(addon_id)
        text = re.sub(r"\s*<addon\b[^>]*>\s*%s\s*</addon>" % re.escape(addon_id), "", text)
    with open(manifest, "w", encoding="utf-8") as f:
        f.write(text)
    return dropped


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
    rename_official_repo(tree)
    print("skin first-start note retitled: %s" % rename_skin_setup(tree, app_name, skin))
    n_xml = rename_addon_text(tree, app_name)
    n_text = rename_app_text(tree, app_name)
    dropped = drop_addons(tree)
    media = replace_media(tree, art_dir)
    print("add-ons preloaded: %s" % ", ".join(ids))
    print("added to addon-manifest.xml: %s" % ", ".join(added))
    print("default skin: %s; add-on updates from any repository" % skin)
    print("language files renamed: %d" % n_po)
    print("add-on descriptions renamed: %d" % n_xml)
    print("add-on and skin screen text renamed: %d" % n_text)
    print("left out of the app: %s" % (", ".join(dropped) or "none"))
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
