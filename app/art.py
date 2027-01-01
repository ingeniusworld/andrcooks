"""Make ANDRCOOKS artwork in whatever size and format an existing image has.

The art folder holds:
  icon.png      512x512 app icon (red ski mask on black)
  mask-hires.png  the red ski mask (#E10600) on a transparent background,
                traced to vector from the 215x302 source (mask-hires.svg)
  logo-hires.png  the full logo (red ski mask over the white "Andrcooks" script)
                on a transparent background
  fanart.jpg    1920x1080 black background with the full logo
  wordmark.png  the full logo on a transparent background, for wide headers
"""
import math
import os

from PIL import Image

DARK = (0, 0, 0)  # brand background: black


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
        if w != h:
            return make("banner", size, art_dir)
        # Legacy launcher icon: the mask on black, about 82 percent of the height.
        canvas = Image.new("RGBA", size, DARK + (255,))
        return _centered(canvas, _contain(_load(art_dir, "mask-hires.png"), (w, int(round(h * 0.82)))))
    if kind == "foreground":
        # Adaptive icon foreground: launchers show the middle 72 of the 108 dp
        # layer. The mask is drawn about 66 dp tall (66 percent of the canvas),
        # which fills the safe zone; its farthest pixels stay inside the 72 dp
        # visible circle, so circle and squircle masks do not crop it.
        src = _load(art_dir, "mask-hires.png")
        logo = _contain(src, (w, int(round(min(w, h) * 0.66))))
        return _centered(Image.new("RGBA", size, (0, 0, 0, 0)), logo)
    if kind == "round":
        # Round launcher icon: the mask on a black circle.
        from PIL import ImageDraw
        big = Image.new("L", (w * 4, h * 4), 0)
        ImageDraw.Draw(big).ellipse((0, 0, w * 4 - 1, h * 4 - 1), fill=255)
        canvas = Image.new("RGBA", size, (0, 0, 0, 0))
        canvas.paste(DARK + (255,), (0, 0, w, h), big.resize(size, Image.LANCZOS))
        logo = _contain(_load(art_dir, "mask-hires.png"), (w, int(round(h * 0.74))))
        return _centered(canvas, logo)
    if kind == "glyph":
        # White see-through mark, for places where the skin tints the picture
        # with its own color (Kodi's vendor_icon.png).
        src = _load(art_dir, "mask-hires.png")
        r, g, b, a = src.split()
        bright = Image.merge("RGB", (r, g, b)).convert("L").point(lambda v: 0 if v < 40 else min(255, v * 2))
        alpha = Image.composite(bright, Image.new("L", src.size, 0), a)
        mark = Image.merge("RGBA", (Image.new("L", src.size, 255),) * 3 + (alpha,))
        return _contain(mark, size)
    if kind == "wordmark":
        logo = _contain(_load(art_dir, "logo-hires.png"), (int(w * 0.9), int(h * 0.9)))
        return _centered(Image.new("RGBA", size, (0, 0, 0, 0)), logo)
    if kind == "background":
        return Image.new("RGBA", size, DARK + (255,))
    if kind == "banner":
        # TV banner: the full logo on black.
        canvas = Image.new("RGBA", size, DARK + (255,))
        return _centered(canvas, _contain(_load(art_dir, "logo-hires.png"), (int(w * 0.9), int(h * 0.86))))
    if kind == "splash":
        # Splash: the full logo centred on black.
        canvas = Image.new("RGBA", size, DARK + (255,))
        return _centered(canvas, _contain(_load(art_dir, "logo-hires.png"), (int(w * 0.6), int(h * 0.62))))
    if kind == "launch":
        # Android start screen. Android crops it to fill the screen from the
        # middle, so on a phone held upright only a narrow middle strip shows:
        # the full logo stays inside that strip, centred on black.
        strip = min(w, h) * 9 / 16
        logo = _contain(_load(art_dir, "logo-hires.png"), (int(strip * 0.8), int(min(w, h) * 0.6)))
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
