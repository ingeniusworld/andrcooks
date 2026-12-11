"""Make ANDRCOOKS artwork in whatever size and format an existing image has.

The art folder holds:
  icon.png      512x512 app icon (red ANDRCOOKS logo on a dark rounded square)
  fanart.jpg    1920x1080 background with the ANDRCOOKS name
  wordmark.png  the ANDRCOOKS name on a transparent background
"""
import os

from PIL import Image

DARK = (12, 10, 11)


def _load(art_dir, name):
    return Image.open(os.path.join(art_dir, name)).convert("RGBA")


def _cover(img, size):
    """Scale img to fill size, cropping the overflow from the middle."""
    w, h = size
    scale = max(w / img.width, h / img.height)
    big = img.resize((max(1, round(img.width * scale)), max(1, round(img.height * scale))), Image.LANCZOS)
    left = (big.width - w) // 2
    top = (big.height - h) // 2
    return big.crop((left, top, left + w, top + h))


def _contain(img, box):
    w, h = box
    scale = min(w / img.width, h / img.height)
    return img.resize((max(1, round(img.width * scale)), max(1, round(img.height * scale))), Image.LANCZOS)


def _centered(canvas, img):
    canvas.alpha_composite(img, ((canvas.width - img.width) // 2, (canvas.height - img.height) // 2))
    return canvas


def make(kind, size, art_dir):
    w, h = size
    if kind == "icon":
        return _contain(_load(art_dir, "icon.png"), size) if w == h else make("banner", size, art_dir)
    if kind == "foreground":
        # Adaptive icon foreground: the launcher masks the outer third, so the
        # logo sits inside the middle 60 percent on a transparent layer.
        logo = _contain(_load(art_dir, "icon.png"), (int(w * 0.62), int(h * 0.62)))
        return _centered(Image.new("RGBA", size, (0, 0, 0, 0)), logo)
    if kind == "glyph":
        # White see-through mark, for places where the skin tints the picture
        # with its own color (Kodi's vendor_icon.png).
        src = _load(art_dir, "icon.png")
        r, g, b, a = src.split()
        bright = Image.merge("RGB", (r, g, b)).convert("L").point(lambda v: 0 if v < 40 else min(255, v * 2))
        alpha = Image.composite(bright, Image.new("L", src.size, 0), a)
        mark = Image.merge("RGBA", (Image.new("L", src.size, 255),) * 3 + (alpha,))
        return _contain(mark, size)
    if kind == "wordmark":
        logo = _contain(_load(art_dir, "wordmark.png"), (int(w * 0.9), int(h * 0.9)))
        return _centered(Image.new("RGBA", size, (0, 0, 0, 0)), logo)
    if kind == "background":
        return Image.new("RGBA", size, DARK + (255,))
    if kind == "banner":
        canvas = _cover(_load(art_dir, "fanart.jpg"), size)
        return canvas
    if kind == "splash":
        return _cover(_load(art_dir, "fanart.jpg"), size)
    if kind == "launch":
        # Android start screen. Android crops it to fill the screen from the
        # middle, so on a phone held upright only a narrow middle strip shows:
        # the logo stays small and centred on a plain dark background.
        side = int(min(w, h) * 0.42)
        logo = _contain(_load(art_dir, "icon.png"), (side, side))
        return _centered(Image.new("RGBA", size, DARK + (255,)), logo)
    raise ValueError(kind)


def replace_image(path, art_dir, kind):
    """Overwrite the image at path with ANDRCOOKS art of the same size and format."""
    with Image.open(path) as old:
        size, fmt, mode = old.size, old.format, old.mode
    new = make(kind, size, art_dir)
    if fmt == "JPEG" or mode in ("RGB", "L", "P") and kind in ("splash", "launch", "banner", "background"):
        new = new.convert("RGB")
    save = {"format": fmt}
    if fmt == "JPEG":
        save["quality"] = 92
    if fmt == "WEBP":
        save["lossless"] = True
    new.save(path, **save)
