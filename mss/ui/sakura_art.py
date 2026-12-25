"""Pictures for the pink "Sakura" look and fullscreen mode's Novel theme: blossom skies, petals, the banner, the
heart icon, and a visual novel's text box. Only Pillow, no Tk, so they can be made in a background thread.
"""
from __future__ import annotations

import math
import random
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFilter

PLUM, ROSE, PINK, BLUSH = (74, 16, 52), (184, 39, 108), (255, 143, 190), (255, 226, 238)
PETALS = ((255, 214, 230), (255, 190, 215), (255, 235, 243), (255, 170, 204))


def _mix(a, b, t):
    return tuple(int(x + (y - x) * t) for x, y in zip(a, b))


def _petal_points(cx, cy, size, angle):
    """The outline of a petal: round, pointed at its foot (cx, cy), with a notch at its tip."""
    out = []
    for i in range(33):
        t = i / 32
        a = (t - 0.5) * 2                                   # -1 … 1, from foot to foot around the tip
        r = size * (1 - abs(a) ** 3) * (1 - 0.20 * math.exp(-(a / 0.10) ** 2))
        b = angle + a * 0.62
        out.append((cx + r * math.sin(b), cy - r * math.cos(b)))
    return [(cx, cy)] + out


@lru_cache(maxsize=256)
def petal(size: int, turn: int, color: tuple, alpha: int = 255) -> Image.Image:
    """One loose petal, turned by `turn` degrees."""
    k, n = 4, max(4, size)
    box = int(n * 1.3) * k
    m = Image.new("L", (box, box), 0)
    a = math.radians(turn)
    foot = (box / 2 - n * k / 2 * math.sin(a), box / 2 + n * k / 2 * math.cos(a))
    ImageDraw.Draw(m).polygon(_petal_points(*foot, n * k, a), fill=alpha)
    im = Image.new("RGBA", (box // k, box // k), color + (0,))
    im.putalpha(m.resize(im.size, Image.LANCZOS))
    return im


@lru_cache(maxsize=64)
def blossom(size: int, turn: int = 0, alpha: int = 255) -> Image.Image:
    """A whole cherry blossom, `size` wide."""
    k, n = 4, max(8, size)
    box, r = n * k, n * k / 2
    im = Image.new("RGBA", (box, box), (255, 200, 222, 0))
    d = ImageDraw.Draw(im)
    for i in range(5):
        a = math.radians(turn + i * 72)
        d.polygon(_petal_points(r, r, r * 0.97, a), fill=(255, 224, 236, alpha), outline=(240, 130, 176, alpha))
    for i in range(5):
        a = math.radians(turn + i * 72 + 36)
        x, y = r + r * 0.30 * math.sin(a), r - r * 0.30 * math.cos(a)
        d.line((r, r, x, y), fill=(224, 80, 140, alpha), width=max(1, k // 2))
        d.ellipse((x - k / 1.4, y - k / 1.4, x + k / 1.4, y + k / 1.4), fill=(255, 206, 92, alpha))
    d.ellipse((r - r * .10, r - r * .10, r + r * .10, r + r * .10), fill=(232, 84, 146, alpha))
    return im.resize((n, n), Image.LANCZOS)


def _heart_mask(size: int) -> Image.Image:
    k, n = 4, max(6, size)
    b = n * k
    pts = []
    for i in range(80):
        t = i / 80 * 2 * math.pi
        x = 16 * math.sin(t) ** 3
        y = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
        pts.append((b / 2 + x * b / 34, b * 0.46 - y * b / 34))
    m = Image.new("L", (b, b), 0)
    ImageDraw.Draw(m).polygon(pts, fill=255)
    return m.resize((n, n), Image.LANCZOS)


@lru_cache(maxsize=64)
def heart(size: int, color: tuple) -> Image.Image:
    m = _heart_mask(size)
    im = Image.new("RGBA", m.size, color + (0,))
    im.putalpha(m)
    return im


def scatter(img: Image.Image, n: int, small: int, big: int, seed: int = 7, alpha: int = 235) -> Image.Image:
    """Let n petals drift over a picture (changed in place). The same seed always gives the same ones."""
    rnd = random.Random(seed)
    for _ in range(n):
        p = petal(rnd.randint(small, max(small, big)), rnd.randrange(0, 360, 15), rnd.choice(PETALS),
                  rnd.randrange(alpha * 2 // 3, alpha + 1, 5))
        img.paste(p, (rnd.randrange(-p.width // 2, img.width), rnd.randrange(-p.height // 2, img.height)), p)
    return img


def _gradient(w, h, a, b, across=True):
    g = Image.linear_gradient("L")
    return Image.composite(Image.new("RGB", (w, h), b), Image.new("RGB", (w, h), a),
                           (g.rotate(90) if across else g).resize((w, h), Image.BILINEAR))


def sky(w: int, h: int, left=(163, 36, 106), right=(246, 150, 190)) -> Image.Image:
    """A pink evening with a pale moon, blossoms in the corner and petals in the wind. The left is darker: a
    game's name is written there."""
    img = _gradient(w, h, left, right)
    light = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(light)
    r, mx, my = h * 0.26, w * 0.80, h * 0.36
    for k, a in ((1.9, 30), (1.4, 60)):
        d.ellipse((mx - r * k, my - r * k, mx + r * k, my + r * k), fill=a)
    light = light.filter(ImageFilter.GaussianBlur(max(1, h * 0.05)))
    ImageDraw.Draw(light).ellipse((mx - r, my - r, mx + r, my + r), fill=225)
    img.paste((255, 240, 246), (0, 0), light)
    size = max(10, h // 5)
    for x, y, k, turn in ((0.985, 0.04, 1.3, 10), (0.90, 0.02, 0.8, 40), (0.99, 0.30, 0.8, 25), (0.94, 0.17, 1.0, 55)):
        b = blossom(int(size * k), turn)
        img.paste(b, (int(w * x) - b.width // 2, int(h * y) - b.height // 2), b)
    return scatter(img, max(8, w * h // 14000), max(5, h // 34), max(7, h // 16))


def cover(w: int, h: int, seed: int) -> Image.Image:
    """The background of a cover for a game without art."""
    rnd = random.Random(seed)
    img = _gradient(w, h, rnd.choice(((255, 176, 208), (247, 160, 204), (232, 168, 226))),
                    rnd.choice(((160, 36, 104), (138, 40, 120), (176, 40, 92))), across=False)
    b = blossom(int(w * 0.52), rnd.randrange(72))
    img.paste(b, (int(w * 0.24), int(h * 0.12)), b)
    return scatter(img, max(6, w * h // 3200), max(5, w // 18), max(7, w // 9), seed)


def banner(w: int, h: int, title: str, font, left, right) -> Image.Image:
    """The banner on top of the window: the title in white with a pink edge, between two hearts."""
    img = scatter(_gradient(w, h, left, right), max(10, w // 26), max(5, h // 9), max(7, h // 5), 20131011, 190)
    for x, k, turn in ((0.012, 1.15, 0), (0.052, 0.7, 30), (0.988, 1.15, 20), (0.948, 0.7, 50)):
        b = blossom(int(h * 0.75 * k), turn)
        img.paste(b, (int(w * x) - b.width // 2, int(h * (0.62 if k < 1 else 0.36)) - b.height // 2), b)
    d = ImageDraw.Draw(img)
    x1, y1, x2, y2 = d.textbbox((0, 0), title, font=font)
    x, y = (w - (x2 - x1)) // 2 - x1, int(h * 0.36) - (y2 - y1) // 2 - y1
    edge = max(1, h // 26)
    d.text((x + 1, y + edge), title, font=font, fill=PLUM, stroke_width=edge, stroke_fill=PLUM)
    d.text((x, y), title, font=font, fill=(255, 255, 255), stroke_width=edge, stroke_fill=(214, 58, 132))
    for side in (-1, 1):
        for size, gap, dy in ((0.36, 0.42, 0), (0.20, 0.80, -0.14)):
            m = heart(int(h * size), (255, 236, 244))
            img.paste(m, (int(w / 2 + side * ((x2 - x1) / 2 + h * gap)) - m.width // 2,
                          int(h * (0.36 + dy)) - m.height // 2), m)
    return img


def wallpaper(size: int, back) -> Image.Image:
    """A tile that repeats behind the covers: small dots, and a blossom here and there."""
    img = Image.new("RGB", (size, size), back)
    d = ImageDraw.Draw(img)
    step = size // 6
    for i in range(6):
        for j in range(6):
            if (i + j) % 2 == 0:
                x, y = i * step + step // 2, j * step + step // 2
                d.ellipse((x - 2, y - 2, x + 2, y + 2), fill=(255, 214, 230))
    b = blossom(size // 6, 12, 170)
    for x, y in ((0.25, 0.25), (0.75, 0.75)):
        img.paste(b, (int(size * x) - b.width // 2 + step // 2, int(size * y) - b.height // 2), b)
    return img


# ------------------------------------------------------------------- the Novel theme
def _round(w, h, r):
    m = Image.new("L", (w * 2, h * 2), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w * 2 - 1, h * 2 - 1), r * 2, fill=255)
    return m.resize((w, h), Image.BILINEAR)


def _framed(fill: Image.Image, r: int, edge: int, color, alpha: int) -> Image.Image:
    """fill in a rounded frame; the inside is see-through by `alpha`."""
    w, h = fill.size
    out = Image.new("RGBA", (w, h), color + (0,))
    out.putalpha(_round(w, h, r))
    inner = fill.crop((edge, edge, w - edge, h - edge)).convert("RGBA")
    inner.putalpha(alpha)
    out.paste(inner, (edge, edge), _round(w - 2 * edge, h - 2 * edge, max(1, r - edge)))
    return out


def text_box(w: int, h: int, s: float) -> Image.Image:
    """A visual novel's text box: see-through plum in a pink frame, blossoms on its corner."""
    r = round(26 * s)
    out = _framed(_gradient(w, h, (92, 22, 64), (52, 12, 40), across=False), r, max(2, round(4 * s)),
                  (255, 160, 200), 226)
    line = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    m = round(12 * s)
    ImageDraw.Draw(line).rounded_rectangle((m, m, w - m - 1, h - m - 1), max(1, r - m // 2),
                                           outline=(255, 190, 216, 90), width=max(1, round(1.5 * s)))
    out.alpha_composite(line)
    for x, y, size, turn in ((46, 44, 58, 8), (92, 30, 34, 40)):
        b = blossom(round(size * s), turn)
        out.alpha_composite(b, (w - round(x * s) - b.width // 2, max(0, round(y * s) - b.height // 2)))
    return out


def name_plate(w: int, h: int, s: float) -> Image.Image:
    """The box with the speaker's name on a text box."""
    return _framed(_gradient(w, h, (196, 42, 118), (222, 82, 146)), h // 2, max(2, round(3 * s)), (255, 240, 246), 255)


# ------------------------------------------------------------------- the icon's colours
ICON = dict(body=(226, 74, 142), body_hi=(255, 150, 194), shutter=(255, 226, 238), slot=(150, 32, 92),
            label=(255, 246, 250), heart=(226, 40, 112), spark=(255, 255, 255), edge=(92, 18, 58))


def in_heart(x: float, y: float) -> bool:
    """Whether (x, y), each about -1 … 1 with y down, is inside a heart."""
    x, y = x * 1.2, -y * 1.2 + 0.12
    return (x * x + y * y - 1) ** 3 - x * x * y ** 3 <= 0
