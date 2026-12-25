"""Pictures for fullscreen mode's themes (fs_themes.py): backdrops, cards, moons, boxes, … Only Pillow, no Tk, so
they can be made in a background thread.

Sizes are in pixels. Games' art varies: a wide banner ("hero"), a portrait cover ("grid"), a logo and a wide cover
with the game's name ("tile"); any of them can be missing, and everything here has something to show then.
"""
from __future__ import annotations

import colorsys
import math
import os
import random
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from . import sakura_art, theme_art
from .theme import T

DEFAULT_TINT = (127, 178, 255)
TILT = 8                                    # degrees the Slash theme's bars lean
LATIN = ("seguisb.ttf", "segoeuib.ttf", "DejaVuSans-Bold.ttf")
CJK = ("YuGothB.ttc", "meiryob.ttc", "msgothic.ttc", "malgunbd.ttf", "msyhbd.ttc", "msjhbd.ttc")


def _ink() -> tuple:
    """What art is darkened with, so text can sit on it."""
    return theme_art._hex(T["shade"])


# ------------------------------------------------------------------- reading art
def _open(path, mode="RGB") -> Image.Image | None:
    try:
        with Image.open(path) as im:
            im.seek(0)
            return im.convert(mode)
    except Exception:
        return None


@lru_cache(maxsize=14)
def _scaled(path: str, h: int) -> Image.Image | None:
    """A banner at height h, uncropped (kept: every theme crops the same few)."""
    im = _open(path)
    return im and im.resize((max(1, round(im.width * h / im.height)), h), Image.BICUBIC)


def preload(paths, h: int) -> None:
    for p in paths:
        if p:
            _scaled(str(p), h)
            _detail(str(p))


@lru_cache(maxsize=512)
def _detail(path: str) -> tuple | None:
    """How much there is to see in each of 96 columns across a picture."""
    im = _open(path)
    if im is None:
        return None
    w, h = 96, 32
    edges = im.resize((w, h), Image.BOX).convert("L").filter(ImageFilter.FIND_EDGES)
    edges.paste(0, (0, 0, w, 1))                    # the filter's border isn't part of the picture
    edges.paste(0, (0, h - 1, w, h))
    cols = list(edges.resize((w, 1), Image.BOX).tobytes())
    cols[0] = cols[-1] = 0
    return tuple(cols)


def focal_x(path: str, span: float = 1 / 3) -> float:
    """Where to centre a crop of a wide picture, 0 (left) – 1 (right), when `span` (0–1) of its width will show: the
    part that wide with the most detail around its middle. Judging a narrower part than what's shown would centre on
    one busy spot and cut off the rest of the subject."""
    cols = _detail(path)
    if cols is None or span >= 1:
        return 0.5
    w = len(cols)
    n = max(w // 3, round(span * w))
    half = n / 2

    def score(x):                                   # of the part starting at column x; near ties go to the middle
        seen = sum(cols[k] * (1 - (abs(k + 0.5 - x - half) / half) ** 1.25) for k in range(x, x + n))
        return seen * (1 - 0.2 * abs(x + half - w / 2) / (w / 2))
    middle = (w - n) / 2
    return (max(range(w - n + 1), key=lambda x: (score(x), -abs(x - middle))) + half) / w


@lru_cache(maxsize=512)
def tint(path: str | None) -> tuple:
    """The colour that stands out in a game's art, bright enough to show on dark."""
    im = _open(path) if path else None
    if im is None:
        return DEFAULT_TINT
    q = im.resize((48, 48), Image.BILINEAR).quantize(12)
    pal = q.getpalette()
    best, top = DEFAULT_TINT, 0.0
    for n, i in q.getcolors():
        rgb = pal[i * 3:i * 3 + 3]
        h, s, v = colorsys.rgb_to_hsv(*(x / 255 for x in rgb))
        score = s * s * v * math.sqrt(n)
        if score > top:
            top, best = score, (h, s, v)
    if top < 0.6:                                   # grey art
        return (190, 205, 220)
    h, s, v = best
    return tuple(int(x * 255) for x in colorsys.hsv_to_rgb(h, min(s, 0.85), max(v, 0.85)))


def hex_color(rgb) -> str:
    return "#%02x%02x%02x" % tuple(rgb[:3])


def mix(a, b, t):
    return tuple(int(x + (y - x) * t) for x, y in zip(a, b))


@lru_cache(maxsize=64)
def _font(name_hint: str, size: int):
    names = (CJK + LATIN) if name_hint == "cjk" else (LATIN + CJK)
    folder = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    for n in names:
        for f in (folder / n, n):
            try:
                return ImageFont.truetype(str(f), size)
            except OSError:
                continue
    return theme_art._font(size)


def title_image(text: str, w: int, h: int) -> Image.Image:
    """The game's name fitted in w × h, for games without a logo."""
    hint = "cjk" if any(ord(ch) > 0x2E7F for ch in text) else "latin"
    d = ImageDraw.Draw(Image.new("L", (1, 1)))
    size = max(10, h)
    while True:
        f = _font(hint, size)
        lines = theme_art._wrap(d, text, f, w)
        lh = int(size * 1.2)
        if size <= 10 or (lh * len(lines) <= h and max(d.textlength(ln, font=f) for ln in lines) <= w):
            break
        size = max(10, int(size * 0.88))
    lines = lines[:max(1, h // lh)]
    out = Image.new("RGBA", (w, max(lh, lh * len(lines))), (0, 0, 0, 0))
    d = ImageDraw.Draw(out)
    o = max(1, size // 24)
    for i, ln in enumerate(lines):
        d.text((o, i * lh + o), ln, font=f, fill=(0, 0, 0, 170))
        d.text((0, i * lh), ln, font=f, fill=(255, 255, 255, 255))
    box = out.getbbox()
    return out.crop(box) if box else out


def logo_image(path, text: str, w: int, h: int) -> Image.Image:
    """The game's logo (or its name) within w × h. A logo drawn in near-black is turned white: it sits on dark."""
    w, h = max(8, int(w)), max(8, int(h))
    im = _open(path, "RGBA") if path else None
    box = im.getchannel("A").getbbox() if im else None
    if not box:
        return title_image(text, w, h)
    im = im.crop(box)
    s = min(w / im.width, h / im.height)
    im = im.resize((max(1, round(im.width * s)), max(1, round(im.height * s))), Image.LANCZOS)
    a = im.getchannel("A")
    hist = im.convert("L").histogram(a.point(lambda v: 255 if v > 128 else 0))
    n = sum(hist)
    if n and sum(i * v for i, v in enumerate(hist)) / n < 45:
        white = Image.new("RGBA", im.size, (240, 242, 255, 0))
        white.putalpha(a)
        return white
    return im


# ------------------------------------------------------------------- building blocks
def shade(img: Image.Image, side: str, size: int, alpha: float, color=None) -> Image.Image:
    """Darken one side ("bottom", "left", "top"), fading out over `size` pixels."""
    w, h = img.size
    color = color or _ink()
    grad = Image.linear_gradient("L").point(lambda v: int(v * alpha))       # 0 at the top → strong at the bottom
    mask = Image.new("L", (w, h), 0)
    if side == "left":
        size = min(size, w)
        mask.paste(grad.rotate(-90).resize((size, h)), (0, 0))
    elif side == "top":
        size = min(size, h)
        mask.paste(grad.rotate(180).resize((w, size)), (0, 0))
    else:
        size = min(size, h)
        mask.paste(grad.resize((w, size)), (0, h - size))
    return Image.composite(Image.new("RGB", (w, h), color), img.convert("RGB"), mask)


def _crop(hero, w: int, h: int, target: float = 0.5) -> Image.Image | None:
    """The banner filling w × h with its subject at `target` (0–1 across), as far as the picture reaches."""
    if not hero:
        return None
    im = _scaled(str(hero), h)
    if im is None:
        return None
    if im.width < w:
        return ImageOps.fit(im, (w, h), Image.BICUBIC, centering=(0.5, 0.35))
    x = round(focal_x(str(hero), w / im.width) * im.width - target * w)
    x = max(0, min(im.width - w, x))
    return im.crop((x, 0, x + w, h))


def blurred(path, w: int, h: int, light: float = 0.6) -> Image.Image | None:
    im = _open(path) if path else None
    if im is None:
        return None
    small = ImageOps.fit(im, (64, max(8, round(64 * h / w))), Image.BILINEAR).filter(ImageFilter.GaussianBlur(5))
    return ImageEnhance.Brightness(ImageEnhance.Color(small.resize((w, h), Image.BICUBIC)).enhance(1.25)).enhance(light)


def banner(hero, w: int, h: int, fit: str = "whole", target: float = 0.5) -> Image.Image | None:
    """The banner as a w × h backdrop, shown the way chosen in Settings (fs_themes.ART_FITS): "fill" crops it with its
    subject at `target`, "stretch" stretches it, "balanced" does half of each, "whole" puts all of it at the top and
    fades its colours down, "center" puts it in the middle."""
    if fit == "fill":
        return _crop(hero, w, h, target)
    im = _open(hero) if hero else None
    if im is None:
        return None
    if fit == "balanced":
        part = math.sqrt(w / h / (im.width / im.height))            # of its width to keep; stretching does the rest
        if part < 1:
            n = max(1, round(im.width * part))
            x = round(focal_x(str(hero), part) * im.width - target * n)
            x = max(0, min(im.width - n, x))
            im = im.crop((x, 0, x + n, im.height))
        return theme_art.fill_stretched(im, w, h)
    if fit == "stretch":
        return theme_art.fill_stretched(im, w, h)
    return theme_art.fill_centered(im, w, h, y_align=0.5 if fit == "center" else 0)


def full_art(hero, cover, w: int, h: int, target: float = 0.5) -> Image.Image:
    """The banner filling w × h, cropped; without one, the cover's colours; without that, the night sky."""
    return _crop(hero, w, h, target) or blurred(cover, w, h) or theme_art.night_sky(w, h)


def _mask(w: int, h: int, draw) -> Image.Image:
    """A smooth-edged mask: draw(ImageDraw, scale) fills it at twice the size."""
    m = Image.new("L", (w * 2, h * 2), 0)
    draw(ImageDraw.Draw(m), 2)
    return m.resize((w, h), Image.BILINEAR)


def _round_mask(w, h, r):
    return _mask(w, h, lambda d, k: d.rounded_rectangle((0, 0, w * k - 1, h * k - 1), r * k, fill=255))


def _glow(size, mask, color, blur, strength=0.8) -> Image.Image:
    """A transparent picture with a soft glow in the shape of the mask."""
    small = mask.resize((max(1, size[0] // 4), max(1, size[1] // 4)), Image.BILINEAR)
    a = small.filter(ImageFilter.GaussianBlur(max(1, blur / 4))).resize(size, Image.BILINEAR)
    out = Image.new("RGBA", size, tuple(color[:3]) + (0,))
    out.putalpha(a.point(lambda v: int(v * strength)))
    return out


def pill(w: int, h: int, r: int, color=None, alpha: int = 200) -> Image.Image:
    out = Image.new("RGBA", (w, h), tuple(color or _ink()) + (0,))
    out.putalpha(_round_mask(w, h, r).point(lambda v: v * alpha // 255))
    return out


def _cover(path, w, h, title) -> Image.Image:
    if path or all(ord(ch) < 0x2E80 for ch in title):
        return theme_art.cover_tile(path, w, h, title)
    name = title_image(title, round(w * 0.84), round(h * 0.4))     # the placeholder's pixel font has no such letters
    im = theme_art.placeholder_cover(w, h, "").convert("RGB")
    im.paste(name, ((w - name.width) // 2, round(h * 0.62) - name.height // 2), name)
    return im


def _framed(im: Image.Image, r: int, ring: int, glow, pad: int, light: float = 1.0) -> Image.Image:
    """A picture with round corners, a white ring (selected) and a glow or shadow, with `pad` around it."""
    w, h = im.size
    if light != 1.0:
        im = ImageEnhance.Brightness(im).enhance(light)
    size = (w + 2 * pad, h + 2 * pad)
    shape = Image.new("L", size, 0)
    outer = _round_mask(w + 2 * ring, h + 2 * ring, r + ring)
    shape.paste(outer, (pad - ring, pad - ring))
    out = _glow(size, shape, glow or (0, 0, 0), pad * 0.42, 0.85 if glow else 0.6)
    if ring:
        out.paste((255, 255, 255, 255), (pad - ring, pad - ring), outer)
    out.paste(im.convert("RGBA"), (pad, pad), _round_mask(w, h, r))
    return out


# ------------------------------------------------------------------- the themes' pieces
def card(cover, title, w, h, s, selected=False, glow=None, light=1.0, angle=0.0, foil=False) -> Image.Image:
    """A portrait cover as a card."""
    im = _cover(cover, w, h, title)
    if foil:
        band = Image.new("L", (w, h), 0)
        d = ImageDraw.Draw(band)
        for i in range(h // 2):
            a = int(105 * math.sin(math.pi * i / (h / 2)))
            y = h * 0.62 - i
            d.line((0, y + w * 0.45, w, y - w * 0.45), fill=a, width=2)
        shine = Image.new("RGB", (w, h))
        sd = ImageDraw.Draw(shine)
        for x in range(w):
            sd.line((x, 0, x, h), fill=mix((150, 225, 255), (255, 185, 240), x / w))
        im = Image.composite(ImageChops.screen(im, shine), im, band)
    out = _framed(im, max(3, round(10 * s)), max(2, round(4 * s)) if selected else 0, glow,
                  max(6, round((34 if selected else 16) * s)), light)
    return out.rotate(angle, Image.BICUBIC, expand=True) if angle else out


def wide_tile(tile, hero, logo, title, w, h, s, selected=False, light=1.0) -> Image.Image:
    """A wide cover with the game's name; made from the banner (or cover) and logo if the game has none."""
    im = _open(tile) if tile else None
    if im is not None:
        im = ImageOps.fit(im, (w, h), Image.LANCZOS)
    else:
        im = shade(_crop(hero, w, h, 0.68) or theme_art.night_sky(w, h), "left", round(w * 0.85), 0.75)
        lg = logo_image(logo, title, w * 0.5, h * 0.62)
        im.paste(lg, (round(w * 0.06), (h - lg.height) // 2), lg)
    return _framed(im, max(3, round(9 * s)), max(2, round(4 * s)) if selected else 0, None,
                   max(6, round(22 * s)), light)


def moon(hero, cover, size, s, tint_rgb, W=0, H=0, cy=0, ring=None) -> Image.Image:
    """A round world filled with the game's art. The big one (W, H given) shows exactly the part of the full-screen
    art that's behind it, so opening it can spread the art from there."""
    if W:
        box = (W // 2 - size // 2, cy - size // 2)
        im = full_art(hero, cover, W, H).crop((*box, box[0] + size, box[1] + size))
        im = shade(im, "bottom", size // 2, 0.8)
    else:
        im = _crop(hero, size, size) or _cover(cover, size, size, "")
    limb = _mask(size, size, lambda d, k: d.ellipse((-size * k * .06, -size * k * .05, size * k * .93, size * k * .95),
                                                    fill=255)).filter(ImageFilter.GaussianBlur(size * 0.045))
    im = Image.composite(im, Image.blend(im, Image.new("RGB", im.size, _ink()), 0.8), limb)
    pad = max(6, round((90 if W else 26) * s))
    shape = Image.new("L", (size + 2 * pad,) * 2, 0)
    disc = _mask(size, size, lambda d, k: d.ellipse((0, 0, size * k - 1, size * k - 1), fill=255))
    shape.paste(disc, (pad, pad))
    out = _glow(shape.size, shape, ring or tint_rgb, pad * 0.42, 0.85)
    if ring:
        b = max(2, round(4 * s))
        ImageDraw.Draw(out).ellipse((pad - b, pad - b, pad + size + b, pad + size + b), fill=tuple(ring) + (255,))
    out.paste(im.convert("RGBA"), (pad, pad), disc)
    return out


def panel(hero, cover, w, h, slant, selected=False, target=0.5) -> Image.Image:
    """A full-height slice of the art with leaning sides."""
    im = full_art(hero, cover, w, h, target)
    im = shade(im, "bottom", h // 2, 0.88) if selected else ImageEnhance.Brightness(im).enhance(0.5)
    out = im.convert("RGBA")
    out.putalpha(_mask(w, h, lambda d, k: d.polygon(
        [(slant * k, 0), (w * k, 0), ((w - slant) * k, h * k), (0, h * k)], fill=255)))
    return out


def bar(hero, cover, logo, title, w, h, s, selected, tint_rgb, lead) -> Image.Image:
    """A slashed bar of the art with the logo on it, leaning. `lead`: how much of its left end is off the screen."""
    off = round(20 * s) if selected else 0
    cut, edge = round(50 * s), max(2, round((5 if selected else 2) * s))
    k = lambda x, y, ww, hh: [(x, y), (x + ww, y), (x + ww - cut, y + hh), (x, y + hh)]  # noqa: E731
    out = Image.new("RGBA", (w + off + 4, h + off + 4), tuple(tint_rgb) + (0,))     # 2 clear pixels around it

    def fill(points, what):
        m = _mask(*out.size, lambda d, q: d.polygon([((a + 2) * q, (b + 2) * q) for a, b in points], fill=255))
        out.paste(what, (0, 0), m)
    if selected:
        fill(k(off, off, w, h), Image.new("RGBA", out.size, tuple(tint_rgb) + (255,)))
    fill(k(0, 0, w, h), Image.new("RGBA", out.size, (255, 255, 255, 255) if selected else (120, 126, 160, 255)))
    art = ImageEnhance.Brightness(_crop(hero, w, h * 2, 0.6) or blurred(cover, w, h * 2) or
                                  theme_art.night_sky(w, h * 2)).enhance(0.62 if selected else 0.4)
    sheet = Image.new("RGBA", out.size)
    sheet.paste(art.crop((0, h // 3, w, h // 3 + h)), (2, 2))
    fill(k(0, edge, w - edge * 2, h - 2 * edge), sheet)
    lg = logo_image(logo, title, w - lead - cut * 1.5 - round(40 * s), h * 0.7)
    out.alpha_composite(lg, (lead + round(40 * s), max(0, (h - lg.height) // 2)))
    return out.rotate(TILT, Image.BICUBIC, expand=True)


def bar_center(x0, y0, w, h, offset, off=0):
    """Where the centre of such a bar goes: they all turn around (x0, y0), `offset` down from it."""
    a = math.radians(TILT)
    u, v = (w + off) / 2, offset + off / 2
    return x0 + u * math.cos(a) + v * math.sin(a), y0 - u * math.sin(a) + v * math.cos(a)


def _quad(im: Image.Image, size, quad) -> Image.Image:
    """Draw im into the four corners `quad` (top left, top right, bottom right, bottom left) of a clear picture."""
    w, h = im.size
    src = [(0, 0), (w, 0), (w, h), (0, h)]
    rows, rhs = [], []
    for (x, y), (u, v) in zip(quad, src):                  # output point → input point
        rows += [[x, y, 1, 0, 0, 0, -u * x, -u * y], [0, 0, 0, x, y, 1, -v * x, -v * y]]
        rhs += [u, v]
    n = 8
    for i in range(n):                                      # solve the 8 equations
        p = max(range(i, n), key=lambda r: abs(rows[r][i]))
        rows[i], rows[p], rhs[i], rhs[p] = rows[p], rows[i], rhs[p], rhs[i]
        for r in range(n):
            if r != i:
                f = rows[r][i] / rows[i][i]
                rows[r] = [a - f * b for a, b in zip(rows[r], rows[i])]
                rhs[r] -= f * rhs[i]
    coef = [rhs[i] / rows[i][i] for i in range(n)]
    out = im.convert("RGBA").transform(size, Image.PERSPECTIVE, coef, Image.BICUBIC)
    m = Image.new("L", (size[0] * 2, size[1] * 2), 0)
    ImageDraw.Draw(m).polygon([(x * 2, y * 2) for x, y in quad], fill=255)
    out.putalpha(ImageChops.multiply(out.getchannel("A"), m.resize(size, Image.BILINEAR)))
    return out


def spine(logo, title, w, h, tint_rgb) -> Image.Image:
    """The side of a game's box, with its logo running up it."""
    im = Image.new("RGB", (w, h), mix(_ink(), tint_rgb, 0.42))
    d = ImageDraw.Draw(im)
    for i in range(max(1, w // 7)):
        t = 1 - i / max(1, w // 7)
        d.line((i, 0, i, h), fill=mix(im.getpixel((w // 2, 2)), (255, 255, 255), 0.35 * t))
        d.line((w - 1 - i, 0, w - 1 - i, h), fill=mix(im.getpixel((w // 2, 2)), (0, 0, 0), 0.5 * t))
    lg = logo_image(logo, title, h * 0.82, w * 0.72).rotate(90, expand=True)
    im.paste(lg, ((w - lg.width) // 2, (h - lg.height) // 2), lg)
    return im


def box(cover, logo, title, w, h, s, tint_rgb, turn: float = 1.0) -> Image.Image:
    """A game's box standing with its cover to the front; turn 0 = only the spine shows, 1 = fully turned.
    The picture is box_size(w, h, s) big, the box's foot at box_foot() from its bottom."""
    sw = round(64 * s)
    W, H = box_size(w, h, s)
    foot = H - box_foot(s)
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    a_front, a_side = math.radians(90 - 74 * turn), math.radians(62 * turn)
    far = 1200 * s
    edge = round(20 * s) + max(2, round(sw * math.cos(a_side)))        # the corner nearest to you

    def face(im, width, angle, direction):
        z = width * math.sin(angle)
        k = far / (far + z)
        x = edge + direction * width * math.cos(angle) * k
        mid = foot - h / 2
        near = [(edge, foot - h), (edge, foot)]
        back = [(x, mid - h / 2 * k), (x, mid + h / 2 * k)]
        quad = [near[0], back[0], back[1], near[1]] if direction > 0 else [back[0], near[0], near[1], back[1]]
        return _quad(im, (W, H), quad) if abs(x - edge) >= 2 else None
    front = face(_cover(cover, w, h, title), w, a_front, 1)
    side = face(ImageEnhance.Brightness(spine(logo, title, sw, h, tint_rgb)).enhance(1 - 0.25 * turn), sw, a_side, -1)
    for part in (front, side):
        if part is not None:
            out.alpha_composite(part)
    halo = _glow((W, H), out.getchannel("A"), tint_rgb, 18 * s, 0.75 * turn)
    halo.alpha_composite(out)
    return halo


def box_size(w, h, s):
    return w + round(110 * s), h + round(50 * s)


def box_foot(s):
    return round(8 * s)


# ------------------------------------------------------------------- backdrops
def backdrop(theme: str, view: str, hero, cover, W: int, H: int, fit: str = "whole") -> Image.Image:
    """What's behind everything on a theme's home screen (view "home") or a game's page ("game"); fit: see banner()."""
    s = min(W / 1600, H / 900)
    p = lambda v: round(v * s)  # noqa: E731
    game = view == "game"
    color = tint(str(cover or hero) if cover or hero else None)
    if theme == "panels":
        return Image.new("RGB", (W, H), _ink())
    if theme == "moonrise" and not game:
        im = blurred(hero or cover, W, H, 0.4) or Image.new("RGB", (W, H), _ink())
        d = ImageDraw.Draw(im)
        rnd = random.Random(7)
        for _ in range(140):
            x, y, r, v = rnd.random() * W, rnd.random() * H, rnd.choice((1, 1, 2)) * s, rnd.choice((.35, .6, .9))
            base = im.getpixel((min(W - 1, int(x)), min(H - 1, int(y))))
            d.ellipse((x - r, y - r, x + r, y + r), fill=mix(base, (255, 255, 255), v))
        orbit = Image.new("L", (W, H), 0)
        ImageDraw.Draw(orbit).ellipse((W // 2 - p(640), p(140), W // 2 + p(640), p(800)), outline=80,
                                      width=max(1, p(2)))
        return Image.composite(Image.new("RGB", (W, H), (255, 255, 255)), im, orbit)
    target = {"reel": 0.62, "shelf": 0.72, "slash": 0.66, "hand": 0.69 if game else 0.5}.get(theme, 0.5)
    if theme == "moonrise":                     # an opened moon spreads from the moon (see moon()): the same crop
        fit = "fill"
    im = banner(hero, W, H, fit, target) or full_art(None, cover, W, H)
    if theme == "novel":
        im = shade(im, "bottom", p(620), 0.9, sakura_art.PLUM)
        return sakura_art.scatter(im, 34, p(12), p(30))
    if theme == "marquee":
        return shade(im, "bottom", p(460 if game else 340), 0.85 if game else 0.75)
    if theme == "reel":
        return shade(im, "left", p(860 if game else 560), 0.85 if game else 0.7)
    if theme == "hand":
        im = shade(im, "bottom", p(300), 0.8)
        return shade(im, "left", p(1400), 0.9) if game else im
    if theme == "shelf":
        im = shade(im, "bottom", p(520), 0.9)
        d = ImageDraw.Draw(im)
        y = H - p(100)
        d.rectangle((0, y, W, y + p(12)), fill=(52, 60, 110))
        d.rectangle((0, y, W, y + max(1, p(3))), fill=color)
        return im
    if theme == "slash":
        def wedge(points, what, alpha=255):
            nonlocal im
            m = _mask(W, H, lambda d, k: d.polygon([(x * k, y * k) for x, y in points], fill=alpha))
            im = Image.composite(Image.new("RGB", (W, H), what), im, m)
        wedge([(0, 0), (p(285), 0), (p(87), H), (0, H)], color)
        wedge([(0, 0), (p(260), 0), (p(62), H), (0, H)], _ink())
        if game:
            wedge([(0, H - p(350)), (p(900), H - p(400)), (p(790), H), (0, H)], _ink(), 228)
        return im
    return shade(im, "bottom", p(760 if game else 520), 0.92 if game else 0.86)       # gallery, an opened moon


def iris(inside: Image.Image, outside: Image.Image, cx: int, cy: int, r: float) -> Image.Image:
    """`inside` in a circle on `outside`."""
    m = Image.new("L", (inside.width // 2, inside.height // 2), 0)
    ImageDraw.Draw(m).ellipse(((cx - r) / 2, (cy - r) / 2, (cx + r) / 2, (cy + r) / 2), fill=255)
    return Image.composite(inside, outside, m.resize(inside.size, Image.BILINEAR))
