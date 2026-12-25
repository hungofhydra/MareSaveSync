"""The scenes of the Visual novel look: what fills its window behind the text box. Only Pillow, no Tk."""
from __future__ import annotations

from functools import lru_cache

from PIL import Image, ImageDraw, ImageFilter, ImageOps

from ..paths import ASSETS
from . import sakura_art

NIGHT, HEROINE = ASSETS / "novel" / "scene.webp", ASSETS / "novel" / "heroine.webp"
BLUSH, PLUM = (255, 238, 245), (92, 24, 63)


@lru_cache(maxsize=4)
def _picture(path, mode):
    with Image.open(path) as im:
        return im.convert(mode)


def _figure(im: Image.Image, w: int, h: int) -> Image.Image:
    im = im.crop(im.getbbox() or (0, 0, *im.size))
    k = min(w / im.width, h / im.height)
    return im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)


def scene(w: int, h: int, floor: int, hero=None, heroine=None, logo=None) -> Image.Image:
    """The whole window's picture. floor: where the text box starts; what stands there is cut off by it.
    hero: the game's banner (its file); without one it's a moonlit academy and the heroine. heroine: a picture of
    your own to stand there, over a banner too. logo: the game's, in the corner."""
    img = None
    if hero:
        try:
            img = _banner(_picture(hero, "RGB"), w, h, min(h, floor + max(70, h // 9)))
        except Exception:                           # a damaged file
            img = None
    person = None
    if heroine:
        try:
            person = _figure(_picture(heroine, "RGBA"), int(w * 0.36), int(floor * 0.92))
        except Exception:
            person = None
    if img is None:
        img = ImageOps.fit(_picture(NIGHT, "RGB"), (w, h), Image.LANCZOS, centering=(0.5, 0.0))
        person = person or _figure(_picture(HEROINE, "RGBA"), int(w * 0.40), int(floor * 1.10))
        logo = None
    if person:
        img.paste(person, (w - person.width - int(w * 0.005), min(floor + 30, h) + int(floor * 0.13) * (not heroine)
                           - person.height), person)
    if logo:
        try:
            m = _figure(_picture(logo, "RGBA"), int(w * 0.27), int(floor * 0.28))
            dark = Image.new("RGBA", (m.width + 40, m.height + 40), (0, 0, 0, 0))
            dark.paste((40, 8, 28, 190), (20, 20), m.getchannel("A"))
            dark = dark.filter(ImageFilter.GaussianBlur(9))
            x, y = w - m.width - 40, 64
            img.paste(dark, (x - 20, y - 16), dark)
            img.paste(m, (x, y), m)
        except Exception:
            pass
    return img


def _banner(hero, w, h, high):
    """The banner from the top down to a bit under the text box's edge, and the dark it fades into."""
    top = ImageOps.fit(hero, (w, high), Image.LANCZOS)
    img = Image.new("RGB", (w, h), PLUM)
    low = top.resize((32, 8), Image.BILINEAR).resize((w, h), Image.BILINEAR)
    img.paste(Image.blend(low, img, 0.55))
    fade = Image.new("L", (1, high), 255)
    n = max(1, high // 7)
    for i in range(n):
        fade.putpixel((0, high - 1 - i), 255 * i // n)
    img.paste(top, (0, 0), fade.resize((w, high)))
    return sakura_art.scatter(img, max(8, w * h // 40000), max(8, h // 70), max(12, h // 34), 11, 225)


def pale(img: Image.Image) -> Image.Image:
    """A scene as the background of a page."""
    return Image.blend(img, Image.new("RGB", img.size, BLUSH), 0.72)


def side(img: Image.Image, w: int, h: int) -> None:
    """The pale panel with the menu, on the left of the title screen (drawn on img)."""
    img.paste(Image.blend(img.crop((0, 0, w, h)), Image.new("RGB", (w, h), (255, 246, 250)), 0.94))
    ImageDraw.Draw(img).line([(w, 0), (w, h), (0, h)], fill=(255, 179, 208), width=2)


def rounded(im: Image.Image, r: int, ring: tuple | None, white: int = 3) -> Image.Image:
    """A cover with round corners in a white frame, and in a coloured one around that if it's the chosen one."""
    from .novel_kit import _mask
    edge = white + (2 if ring else 0)
    w, h = im.width + 2 * edge, im.height + 2 * edge
    out = Image.new("RGBA", (w, h), (ring or (255, 255, 255)) + (0,))
    out.putalpha(_mask(w, h, r + edge))
    if ring:
        out.paste((255, 255, 255, 255), (2, 2), _mask(w - 4, h - 4, r + white))
    out.paste(im.convert("RGBA"), (edge, edge), _mask(im.width, im.height, r))
    return out


def menu_bar(w: int, h: int) -> Image.Image:
    """Behind the chosen line of the menu: pink, fading out to the right."""
    im = Image.new("RGBA", (w, h), (206, 54, 121, 255))
    solid = int(w * 0.6)
    ramp = Image.new("L", (w, 1), 255)
    for x in range(solid, w):
        ramp.putpixel((x, 0), 255 * (w - x) // (w - solid))
    im.putalpha(ramp.resize((w, h)))
    return im
