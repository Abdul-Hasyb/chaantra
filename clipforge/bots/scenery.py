"""Scene painter: illustrated places for stickman videos.

Every scene gets a full-screen, flat illustrated place (desert, battlefield, city, camp, night,
home, blacksmith's shop, mountains, meadow, sky) or a parchment card for quotes and references,
in the spirit of storybook stickman channels. Everything is drawn here from shapes, so there is
nothing to download or license, and the same place name always looks the same in a video.

Pictures are painted a little wider than the frame so the camera can pan across them.
"""
from __future__ import annotations

import hashlib
import math
import random
import re
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

SS = 2  # painted at twice the size, then shrunk: smooth edges
PAPER = (236, 233, 226)  # dull white, easy on the eyes
INK = (46, 43, 40)
PAN = 1.15  # pictures are this much wider than the frame

KINDS = ["desert", "battlefield", "city", "camp", "night", "home", "shop", "mountains", "meadow", "sky",
         "parchment"]
WORDS = {  # words in a place name or line -> kind of picture
    "battlefield": ["battle", "battlefield", "war", "wars", "uhud", "badr", "mu'tah", "mutah", "yarmouk", "yamama",
                    "army", "armies", "fight", "fighting", "battles", "forces", "commander", "commanders", "campaigns", "cavalry", "attack", "soldier", "soldiers", "campaign",
                    "front", "troops", "ridda", "conquest", "victory", "siege"],
    "city": ["makkah", "mecca", "madinah", "medina", "city", "town", "market", "syria", "damascus", "jerusalem",
             "iraq", "persia", "byzantine", "empire", "palace", "street", "kingdom"],
    "camp": ["camp", "tent", "tents", "march", "marched", "expedition", "journey", "travel", "travelled",
             "traveled", "caravan"],
    "night": ["night", "dark", "stars", "moon", "died", "death", "passed away", "final days", "grave"],
    "home": ["home", "house", "room", "bed", "family", "final", "inside"],
    "shop": ["shop", "blacksmith", "forge", "smith", "anvil", "sword", "swords"],
    "mountains": ["mountain", "mountains", "hill", "hills", "valley", "rock", "rocks", "cave"],
    "meadow": ["garden", "gardens", "paradise", "jannah", "green", "river", "rivers", "meadow", "trees"],
    "sky": ["sky", "heaven", "heavens", "fly", "flying", "clouds", "above"],
    "desert": ["desert", "arabia", "sand", "dunes", "tribe", "tribes", "quraysh", "years", "arabian"],
}


def kind_of(place: str, text: str = "") -> str:
    """Which picture a scene gets, from its place (e.g. 'Battle of Uhud' -> battlefield) or its words."""
    for src in (place or "", text or ""):
        low = " " + re.sub(r"[^a-z' ]", " ", src.lower()) + " "
        if not low.strip():
            continue
        for k in KINDS:
            if k in low.split():
                return k
        for k, words in WORDS.items():
            if any(f" {w} " in low for w in words):
                return k
    return "desert" if place else "parchment"


# ======================================================================= helpers
def _rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def _mix(a, b, t: float):
    a, b = (_rgb(a) if isinstance(a, str) else a), (_rgb(b) if isinstance(b, str) else b)
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _gradient(w: int, h: int, top, bottom, y0: int = 0, y1: int | None = None) -> np.ndarray:
    y1 = h if y1 is None else y1
    t = np.clip((np.arange(h) - y0) / max(1, y1 - y0), 0, 1)[:, None, None]
    a, b = np.array(_rgb(top) if isinstance(top, str) else top, float), np.array(
        _rgb(bottom) if isinstance(bottom, str) else bottom, float)
    return np.broadcast_to(a + (b - a) * t, (h, w, 3)).astype(np.uint8)


def _ridge(rng: random.Random, w: int, base: float, amp: float, n: int = 9, smooth: int = 60) -> list[tuple[float, float]]:
    """A smooth hilly line across the picture."""
    xs = np.linspace(-w * 0.05, w * 1.05, n)
    ys = [base - rng.uniform(0.2, 1.0) * amp for _ in xs]
    pts = []
    for i in range(len(xs) - 1):
        for k in range(smooth):
            t = k / smooth
            s = (1 - math.cos(t * math.pi)) / 2
            pts.append((xs[i] + (xs[i + 1] - xs[i]) * t, ys[i] + (ys[i + 1] - ys[i]) * s))
    return pts


def _fill_below(d: ImageDraw.ImageDraw, pts, h: int, colour):
    d.polygon(list(pts) + [(pts[-1][0], h), (pts[0][0], h)], fill=colour)


def _outline(d, pts, colour, width):
    d.line(pts, fill=colour, width=width, joint="curve")


def _cloud(d, x, y, s, colour=(255, 255, 255), shade=(225, 236, 248)):
    for dx, dy, r in [(-1.1, 0.25, 0.55), (-0.45, -0.15, 0.75), (0.35, -0.3, 0.85), (1.05, 0.15, 0.6), (0, 0.35, 0.7)]:
        d.ellipse([x + (dx - r) * s, y + (dy - r) * s + s * 0.08, x + (dx + r) * s, y + (dy + r) * s + s * 0.08],
                  fill=shade)
    for dx, dy, r in [(-1.1, 0.25, 0.55), (-0.45, -0.15, 0.75), (0.35, -0.3, 0.85), (1.05, 0.15, 0.6), (0, 0.3, 0.7)]:
        d.ellipse([x + (dx - r) * s, y + (dy - r) * s, x + (dx + r) * s, y + (dy + r) * s], fill=colour)


def _palm(d, x, base, h, lean, trunk="#7a5230", leaf="#3f8f4a", leaf2="#2f7038", ink=(40, 30, 20)):
    pts = [(x + lean * (t ** 1.6) * h, base - t * h) for t in np.linspace(0, 1, 24)]
    for i in range(len(pts) - 1):
        wdt = int(h * (0.075 - 0.035 * i / len(pts)))
        d.line([pts[i], pts[i + 1]], fill=trunk, width=max(2, wdt))
        if i % 3 == 0:
            d.line([(pts[i][0] - wdt / 2, pts[i][1]), (pts[i][0] + wdt / 2, pts[i][1] - wdt * 0.2)], fill=_mix(trunk, "#000000", 0.3),
                   width=max(1, wdt // 6))
    tx, ty = pts[-1]
    for k, ang in enumerate(range(-160, 200, 40)):
        a = math.radians(ang)
        length = h * (0.42 if abs(ang - 20) > 60 else 0.36)
        mid = (tx + math.cos(a) * length * 0.55, ty + math.sin(a) * length * 0.35 - h * 0.08)
        end = (tx + math.cos(a) * length, ty + math.sin(a) * length * 0.55 + h * 0.08)
        nrm = (-(end[1] - ty), end[0] - tx)
        ln = math.hypot(*nrm) or 1
        off = (nrm[0] / ln * h * 0.05, nrm[1] / ln * h * 0.05)
        d.polygon([(tx, ty), (mid[0] + off[0], mid[1] + off[1]), end, (mid[0] - off[0], mid[1] - off[1])],
                  fill=leaf if k % 2 else leaf2)
    d.ellipse([tx - h * 0.04, ty - h * 0.03, tx + h * 0.04, ty + h * 0.05], fill="#6b4a2a")


def _house(d, x, base, w, h, wall, shade, door="#5b3a22", ink=None):
    d.rectangle([x, base - h, x + w, base], fill=wall)
    d.rectangle([x + w * 0.82, base - h, x + w, base], fill=shade)
    d.rectangle([x - w * 0.03, base - h - h * 0.06, x + w * 1.03, base - h], fill=shade)
    dw = w * 0.22
    dx = x + w * 0.32
    d.rectangle([dx, base - h * 0.42, dx + dw, base], fill=door)
    d.pieslice([dx, base - h * 0.42 - dw / 2, dx + dw, base - h * 0.42 + dw / 2], 180, 360, fill=door)
    for wx in (x + w * 0.12, x + w * 0.62):
        if wx + w * 0.12 < x + w * 0.8:
            d.rectangle([wx, base - h * 0.75, wx + w * 0.12, base - h * 0.6], fill=_mix(door, "#000000", 0.2))


def _dome(d, x, base, w, h, wall, dome, shade):
    d.rectangle([x, base - h, x + w, base], fill=wall)
    d.rectangle([x + w * 0.8, base - h, x + w, base], fill=shade)
    r = w * 0.38
    cx = x + w / 2
    d.chord([cx - r, base - h - r * 1.1, cx + r, base - h + r * 0.9], 180, 360, fill=dome)
    d.line([(cx, base - h - r * 1.1), (cx, base - h - r * 1.45)], fill=dome, width=max(2, int(w * 0.03)))
    d.ellipse([cx - w * 0.03, base - h - r * 1.55, cx + w * 0.03, base - h - r * 1.43], fill=dome)
    for k in range(3):
        ax = x + w * (0.18 + k * 0.26)
        aw = w * 0.14
        d.rectangle([ax, base - h * 0.55, ax + aw, base - h * 0.1], fill=_mix(shade, "#000000", 0.25))
        d.pieslice([ax, base - h * 0.55 - aw / 2, ax + aw, base - h * 0.55 + aw / 2], 180, 360,
                   fill=_mix(shade, "#000000", 0.25))


def _tent(d, x, base, w, h, cloth, shade, ink=(60, 40, 25)):
    apex = (x + w / 2, base - h)
    d.polygon([(x, base), apex, (x + w, base)], fill=cloth)
    d.polygon([apex, (x + w, base), (x + w * 0.62, base)], fill=shade)
    d.polygon([(x + w * 0.42, base), (x + w / 2, base - h * 0.45), (x + w * 0.58, base)], fill=_mix(shade, "#000000", 0.35))
    for k in range(1, 4):
        t = k / 4
        d.line([(x + w / 2 - w / 2 * t, base - h + h * t), (x + w / 2 + w / 2 * t, base - h + h * t)],
               fill=_mix(cloth, "#000000", 0.12), width=max(2, int(h * 0.02)))
    d.line([apex, (apex[0], apex[1] - h * 0.15)], fill=ink, width=max(2, int(h * 0.025)))


def _flag(d, x, base, h, colour, wave: float = 0.0, ink=(50, 40, 30)):
    d.line([(x, base), (x, base - h)], fill=ink, width=max(2, int(h * 0.025)))
    fw, fh = h * 0.42, h * 0.24
    top = base - h
    pts = [(x, top)]
    for t in np.linspace(0, 1, 12):
        pts.append((x + fw * t, top + math.sin(t * 6 + wave) * fh * 0.12))
    for t in np.linspace(1, 0, 12):
        pts.append((x + fw * t, top + fh + math.sin(t * 6 + wave) * fh * 0.12))
    d.polygon(pts, fill=colour)


def _tiny_army(d, rng, x0, x1, base, size, colour, spears=True, flags=None):
    """A row of far-away faceless figures with spears and banners."""
    n = int((x1 - x0) / (size * 0.55))
    for k in range(n):
        x = x0 + k * size * 0.55 + rng.uniform(-size * 0.1, size * 0.1)
        b = base + rng.uniform(-size * 0.06, size * 0.06)
        r = size * 0.13
        d.ellipse([x - r, b - size, x + r, b - size + 2 * r], fill=colour)
        d.line([(x, b - size + 2 * r), (x, b - size * 0.35)], fill=colour, width=max(2, int(size * 0.07)))
        d.line([(x, b - size * 0.35), (x - size * 0.12, b)], fill=colour, width=max(2, int(size * 0.06)))
        d.line([(x, b - size * 0.35), (x + size * 0.12, b)], fill=colour, width=max(2, int(size * 0.06)))
        if spears and k % 2 == 0:
            d.line([(x + size * 0.15, b - size * 0.2), (x + size * 0.22, b - size * 1.45)], fill=colour,
                   width=max(1, int(size * 0.035)))
            d.polygon([(x + size * 0.22, b - size * 1.45), (x + size * 0.17, b - size * 1.3), (x + size * 0.27, b - size * 1.3)],
                      fill=colour)
        if flags and k % 7 == 3:
            _flag(d, x - size * 0.2, b - size * 0.2, size * 1.6, flags[k % len(flags)], wave=k)


def _dust(img: Image.Image, rng, n, y0, y1, colour=(235, 215, 175), alpha=120, scale=1.0):
    layer = Image.new("RGBA", img.size, colour + (0,))
    d = ImageDraw.Draw(layer)
    w = img.width
    for _ in range(n):
        x, y = rng.uniform(0, w), rng.uniform(y0, y1)
        r = rng.uniform(0.04, 0.1) * w * scale
        d.ellipse([x - r, y - r * 0.6, x + r, y + r * 0.6], fill=colour + (alpha,))
    layer = layer.filter(ImageFilter.GaussianBlur(w * 0.012))
    img.alpha_composite(layer)


def doodle(big: Image.Image, size: tuple[int, int], seed: int, wash: float = 0.13) -> Image.Image:
    """Turn a painted picture into a hand-drawn doodle on dull white paper: its shapes become wobbly
    ink lines, with only a faint wash of the original colours."""
    import cv2
    a = np.asarray(big.convert("RGB"))
    e = cv2.Canny(cv2.GaussianBlur(a, (5, 5), 0), 18, 55)
    h, w = e.shape
    g = np.random.default_rng(seed)  # wobble the lines a little, like a hand
    nx = cv2.resize(g.normal(0, 1, (max(2, h // 90), max(2, w // 90))).astype(np.float32), (w, h), interpolation=cv2.INTER_CUBIC)
    ny = cv2.resize(g.normal(0, 1, (max(2, h // 90), max(2, w // 90))).astype(np.float32), (w, h), interpolation=cv2.INTER_CUBIC)
    amp = max(1.0, h / 700)
    xx, yy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    e = cv2.remap(e, xx + nx * amp, yy + ny * amp, cv2.INTER_LINEAR)
    e = cv2.dilate(e, np.ones((3, 3), np.uint8), iterations=max(1, round(h / 900)))
    e = cv2.resize(e, size, interpolation=cv2.INTER_AREA).astype(np.float32) / 255
    col = cv2.resize(a, size, interpolation=cv2.INTER_AREA).astype(np.float32)
    paper = np.empty_like(col)
    paper[:] = PAPER
    out = paper * (1 - wash) + col * wash
    al = np.clip(e * 1.3, 0, 1)[..., None]
    out = out * (1 - al) + np.array(INK, np.float32) * al
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))


def paper(w: int, h: int, seed: int = 0) -> Image.Image:
    """Plain dull-white paper with a soft edge."""
    base = np.empty((h, w, 3), np.float32)
    base[:] = PAPER
    yy, xx = np.mgrid[0:h, 0:w]
    v = ((xx - w / 2) / (w / 2)) ** 2 + ((yy - h / 2) / (h / 2)) ** 2
    base *= (1 - 0.06 * np.clip(v - 0.5, 0, 1.5))[..., None]
    return _grain(Image.fromarray(base.astype(np.uint8)), seed, 3.0).convert("RGBA")


def _grain(img: Image.Image, seed: int, amount: float = 7.0) -> Image.Image:
    """Light paper grain over everything, so flat colours feel hand-made."""
    a = np.asarray(img.convert("RGB")).astype(np.int16)
    g = np.random.default_rng(seed).normal(0, amount, a.shape[:2])[..., None]
    return Image.fromarray(np.clip(a + g, 0, 255).astype(np.uint8))


# ======================================================================= places
def _sky(w, h, kind, rng):
    if kind == "night":
        return _gradient(w, h, "#0c1633", "#2c4170", 0, int(h * 0.75))
    if kind == "dusk":
        return _gradient(w, h, "#f2a46b", "#fde2b4", 0, int(h * 0.7))
    return _gradient(w, h, "#6fb2ec", "#e3f2fc", 0, int(h * 0.72))


def paint_desert(w, h, rng, time="day", battle=False):
    if time == "day" and rng.random() < 0.3:
        time = "dusk"
    img = Image.fromarray(_sky(w, h, "dusk" if time == "dusk" else "day", rng)).convert("RGBA")
    d = ImageDraw.Draw(img)
    sx, sy, sr = w * rng.uniform(0.62, 0.85), h * rng.uniform(0.14, 0.24), h * 0.065
    glow = Image.new("RGBA", img.size, (255, 244, 200, 0))
    ImageDraw.Draw(glow).ellipse([sx - sr * 3, sy - sr * 3, sx + sr * 3, sy + sr * 3], fill=(255, 244, 200, 150))
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(sr * 1.2)))
    d = ImageDraw.Draw(img)
    d.ellipse([sx - sr, sy - sr, sx + sr, sy + sr], fill="#ffe08a")
    for _ in range(rng.randint(2, 4)):
        _cloud(d, rng.uniform(0, w), rng.uniform(h * 0.08, h * 0.3), h * rng.uniform(0.05, 0.08))
    far = _ridge(rng, w, h * 0.55, h * 0.12, 7)
    _fill_below(d, far, h, "#e7c58f")
    mid = _ridge(rng, w, h * 0.64, h * 0.1, 6)
    _fill_below(d, mid, h, "#dcae6c")
    _outline(d, mid, "#c99654", max(2, h // 300))
    if battle:
        _tiny_army(d, rng, w * 0.05, w * 0.95, h * 0.635, h * 0.06, (95, 70, 50), flags=["#a33b2c", "#2d5a3d", "#d7a63a"])
    near = _ridge(rng, w, h * 0.78, h * 0.07, 5)
    _fill_below(d, near, h, "#cf9b56")
    _outline(d, near, "#b88242", max(3, h // 220))
    for _ in range(14):  # pebbles and tufts
        x, y = rng.uniform(0, w), rng.uniform(h * 0.82, h * 0.98)
        r = h * rng.uniform(0.004, 0.01)
        d.ellipse([x - r * 2, y - r, x + r * 2, y + r], fill="#b07a3e")
    if not battle:
        for _ in range(rng.randint(1, 3)):
            _palm(d, rng.uniform(0.02, 0.98) * w, h * rng.uniform(0.66, 0.72), h * rng.uniform(0.2, 0.3),
                  rng.uniform(-0.15, 0.15))
    if battle:  # thin dust over the far army
        _dust(img, rng, 7, h * 0.58, h * 0.66, alpha=55, scale=0.8)
    return img


def paint_city(w, h, rng, name=""):
    img = Image.fromarray(_sky(w, h, "day", rng)).convert("RGBA")
    d = ImageDraw.Draw(img)
    for _ in range(3):
        _cloud(d, rng.uniform(0, w), rng.uniform(h * 0.08, h * 0.28), h * rng.uniform(0.05, 0.08))
    hills = _ridge(rng, w, h * 0.5, h * 0.16, 6)
    _fill_below(d, hills, h, "#b9926a")  # the bare hills around Makkah/Madinah
    _outline(d, hills, "#a07b55", max(2, h // 300))
    base = h * 0.72
    walls = ["#e9d3a8", "#dfc191", "#f0dcb6", "#d8b582"]
    x = -w * 0.02
    while x < w:
        bw = w * rng.uniform(0.06, 0.11)
        bh = h * rng.uniform(0.12, 0.24)
        if rng.random() < 0.18:
            _dome(d, x, base - h * 0.02, bw * 1.2, bh, "#efe0c0", "#3f8c79", "#d9c49c")
            x += bw * 1.25
            continue
        c = rng.choice(walls)
        _house(d, x, base - rng.uniform(0, h * 0.03), bw, bh, c, _mix(c, "#000000", 0.14))
        x += bw * rng.uniform(0.95, 1.1)
    d.rectangle([0, base, w, h], fill="#d6b07a")
    d.line([(0, base), (w, base)], fill="#b58c58", width=max(3, h // 220))
    for k in range(rng.randint(2, 4)):
        _palm(d, rng.uniform(0, w), h * rng.uniform(0.74, 0.8), h * rng.uniform(0.18, 0.26), rng.uniform(-0.12, 0.12))
    for _ in range(18):
        x, y = rng.uniform(0, w), rng.uniform(h * 0.8, h * 0.98)
        d.ellipse([x - h * 0.012, y - h * 0.004, x + h * 0.012, y + h * 0.004], fill="#c39a63")
    return img


def paint_camp(w, h, rng):
    img = paint_desert(w, h, rng, time="dusk")
    d = ImageDraw.Draw(img)
    cloths = [("#efe4cf", "#cdbd9e"), ("#c9b48e", "#a8916a"), ("#b84d38", "#8e3a2a"), ("#e8d7b5", "#c2ae86")]
    for k in range(7):
        x = w * (0.03 + k * 0.14 + rng.uniform(-0.02, 0.02))
        s = h * rng.uniform(0.11, 0.17)
        c, sh = rng.choice(cloths)
        _tent(d, x, h * rng.uniform(0.68, 0.72), s * 1.4, s, c, sh)
    for k in range(3):
        _flag(d, w * rng.uniform(0.05, 0.95), h * 0.7, h * 0.2, rng.choice(["#a33b2c", "#2d5a3d", "#d7a63a"]), wave=k)
    return img


def paint_night(w, h, rng):
    img = Image.fromarray(_sky(w, h, "night", rng)).convert("RGBA")
    d = ImageDraw.Draw(img)
    for _ in range(160):
        x, y = rng.uniform(0, w), rng.uniform(0, h * 0.6)
        r = rng.choice([1, 1, 1.5, 2, 3]) * h / 1080 * SS
        d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 250, 225))
    mx, my, mr = w * rng.uniform(0.65, 0.85), h * 0.18, h * 0.06
    d.ellipse([mx - mr * 1.8, my - mr * 1.8, mx + mr * 1.8, my + mr * 1.8], fill=(60, 80, 120))
    d.ellipse([mx - mr, my - mr, mx + mr, my + mr], fill=(250, 240, 200))
    d.ellipse([mx - mr * 0.55, my - mr * 1.05, mx + mr * 1.3, my + mr * 0.75], fill=(24, 38, 75))  # crescent
    far = _ridge(rng, w, h * 0.62, h * 0.1, 7)
    _fill_below(d, far, h, (44, 52, 82))
    near = _ridge(rng, w, h * 0.76, h * 0.06, 5)
    _fill_below(d, near, h, (62, 58, 78))
    for k in range(rng.randint(1, 2)):
        _palm(d, rng.uniform(0, w), h * 0.76, h * rng.uniform(0.2, 0.28), rng.uniform(-0.12, 0.12),
              trunk="#2b2a3a", leaf="#1f2a3a", leaf2="#1a2433")
    return img


def paint_home(w, h, rng):
    img = Image.fromarray(_gradient(w, h, "#d9b88a", "#c49b68", 0, int(h * 0.75))).convert("RGBA")
    d = ImageDraw.Draw(img)
    floor = h * 0.74
    d.rectangle([0, floor, w, h], fill="#8a5f3a")
    for k in range(0, int(w), int(w / 9)):
        d.line([(k, floor), (k - w * 0.05, h)], fill="#7a5232", width=max(2, h // 400))
    d.line([(0, floor), (w, floor)], fill="#6b4529", width=max(3, h // 200))
    # arched window with the sky outside
    wx, ww = w * rng.uniform(0.55, 0.7), w * 0.16
    top = h * 0.2
    d.rectangle([wx - 12 * SS, top + ww / 2 - 12 * SS, wx + ww + 12 * SS, h * 0.55 + 12 * SS], fill="#9c7448")
    d.pieslice([wx - 12 * SS, top - 12 * SS, wx + ww + 12 * SS, top + ww + 12 * SS], 180, 360, fill="#9c7448")
    sky = Image.fromarray(_gradient(int(ww), int(h * 0.55 - top), "#ffb27a", "#ffe0b0")).convert("RGBA")
    mask = Image.new("L", sky.size, 0)
    md = ImageDraw.Draw(mask)
    md.rectangle([0, ww / 2, ww, sky.height], fill=255)
    md.pieslice([0, 0, ww, ww], 180, 360, fill=255)
    img.paste(sky, (int(wx), int(top)), mask)
    d.line([(wx + ww / 2, top), (wx + ww / 2, h * 0.55)], fill="#9c7448", width=max(3, int(ww * 0.04)))
    # rug, cushion, lamp
    d.rounded_rectangle([w * 0.12, h * 0.84, w * 0.5, h * 0.95], radius=h * 0.02, fill="#a33b2c")
    d.rounded_rectangle([w * 0.14, h * 0.855, w * 0.48, h * 0.935], radius=h * 0.015, outline="#e3b04b", width=max(3, h // 250))
    lx, ly = w * 0.88, h * 0.58
    glow = Image.new("RGBA", img.size, (255, 210, 120, 0))
    ImageDraw.Draw(glow).ellipse([lx - h * 0.2, ly - h * 0.2, lx + h * 0.2, ly + h * 0.2], fill=(255, 210, 120, 90))
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(h * 0.05)))
    d = ImageDraw.Draw(img)
    d.rectangle([lx - h * 0.015, ly, lx + h * 0.015, floor], fill="#6b4529")
    d.chord([lx - h * 0.04, ly - h * 0.03, lx + h * 0.04, ly + h * 0.03], 0, 180, fill="#d7a63a")
    d.polygon([(lx, ly - h * 0.06), (lx - h * 0.012, ly - h * 0.01), (lx + h * 0.012, ly - h * 0.01)], fill="#ffcf5a")
    return img


def paint_shop(w, h, rng):
    img = paint_home(w, h, rng)
    d = ImageDraw.Draw(img)
    floor = h * 0.74
    # forge glow
    fx = w * 0.18
    glow = Image.new("RGBA", img.size, (255, 120, 40, 0))
    ImageDraw.Draw(glow).ellipse([fx - h * 0.25, floor - h * 0.4, fx + h * 0.25, floor + h * 0.05], fill=(255, 120, 40, 120))
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(h * 0.06)))
    d = ImageDraw.Draw(img)
    d.rectangle([fx - h * 0.12, floor - h * 0.16, fx + h * 0.12, floor], fill="#5a4a44")
    d.chord([fx - h * 0.09, floor - h * 0.22, fx + h * 0.09, floor - h * 0.1], 180, 360, fill="#ff9a3c")
    # anvil
    ax, ay = w * 0.42, floor + h * 0.06
    d.polygon([(ax - h * 0.12, ay - h * 0.12), (ax + h * 0.1, ay - h * 0.12), (ax + h * 0.16, ay - h * 0.09),
               (ax + h * 0.05, ay - h * 0.07), (ax + h * 0.05, ay - h * 0.02), (ax + h * 0.08, ay),
               (ax - h * 0.09, ay), (ax - h * 0.06, ay - h * 0.02), (ax - h * 0.06, ay - h * 0.07)], fill="#3c3f47")
    # swords on the wall
    for k in range(4):
        sx = w * (0.08 + k * 0.05)
        d.line([(sx, h * 0.15), (sx, h * 0.38)], fill="#c9ced6", width=max(3, h // 160))
        d.line([(sx - h * 0.02, h * 0.36), (sx + h * 0.02, h * 0.36)], fill="#6b4529", width=max(3, h // 160))
        d.line([(sx, h * 0.36), (sx, h * 0.42)], fill="#6b4529", width=max(4, h // 120))
    return img


def paint_mountains(w, h, rng):
    img = Image.fromarray(_sky(w, h, "day", rng)).convert("RGBA")
    d = ImageDraw.Draw(img)
    for _ in range(3):
        _cloud(d, rng.uniform(0, w), rng.uniform(h * 0.06, h * 0.25), h * rng.uniform(0.05, 0.08))
    for k, (base, amp, col, line) in enumerate([(0.5, 0.26, "#9fb3c8", None), (0.6, 0.2, "#8a7a68", "#73654f"),
                                                (0.72, 0.12, "#b08c62", "#96754f")]):
        r = _ridge(rng, w, h * base, h * amp, 6 + k, 40)
        _fill_below(d, r, h, col)
        if line:
            _outline(d, r, line, max(2, h // 260))
    d.rectangle([0, h * 0.82, w, h], fill="#c9a06a")
    return img


def paint_meadow(w, h, rng):
    img = Image.fromarray(_sky(w, h, "day", rng)).convert("RGBA")
    d = ImageDraw.Draw(img)
    for _ in range(4):
        _cloud(d, rng.uniform(0, w), rng.uniform(h * 0.06, h * 0.25), h * rng.uniform(0.05, 0.09))
    r = _ridge(rng, w, h * 0.55, h * 0.18, 6)
    _fill_below(d, r, h, "#8fb3cf")
    r = _ridge(rng, w, h * 0.66, h * 0.08, 6)
    _fill_below(d, r, h, "#7cbf5a")
    r = _ridge(rng, w, h * 0.76, h * 0.05, 5)
    _fill_below(d, r, h, "#5ea844")
    _outline(d, r, "#4c8c36", max(2, h // 280))
    for _ in range(60):
        x, y = rng.uniform(0, w), rng.uniform(h * 0.8, h)
        c = rng.choice(["#ffd84a", "#ffffff", "#f29b38"])
        rr = h * 0.006
        d.ellipse([x - rr, y - rr, x + rr, y + rr], fill=c)
    for k in range(rng.randint(2, 4)):
        x = rng.uniform(0, w)
        b = h * rng.uniform(0.66, 0.72)
        d.rectangle([x - h * 0.01, b - h * 0.12, x + h * 0.01, b], fill="#6b4a2a")
        d.ellipse([x - h * 0.07, b - h * 0.26, x + h * 0.07, b - h * 0.1], fill="#3f8f4a")
    return img


def paint_sky(w, h, rng):
    img = Image.fromarray(_gradient(w, h, "#5aa6e6", "#d7ecfb")).convert("RGBA")
    d = ImageDraw.Draw(img)
    for _ in range(9):
        _cloud(d, rng.uniform(0, w), rng.uniform(h * 0.1, h * 0.9), h * rng.uniform(0.05, 0.1))
    return img


def paint_parchment(w, h, rng, seed: int = 0):
    """Old paper: warm base, soft blotches, darker burnt edges."""
    base = np.full((h, w, 3), _rgb("#ead7b0"), np.float32)
    g = np.random.default_rng(seed)
    blot = g.normal(0, 1, (max(2, h // 60), max(2, w // 60)))
    blot = np.asarray(Image.fromarray(((blot - blot.min()) / (np.ptp(blot) or 1) * 255).astype(np.uint8))
                      .resize((w, h), Image.BICUBIC)).astype(np.float32) / 255
    base -= (blot[..., None] - 0.5) * np.array([14, 16, 18])
    fibre = g.normal(0, 1, (h, max(2, w // 8)))
    fibre = np.asarray(Image.fromarray(((fibre - fibre.min()) / (np.ptp(fibre) or 1) * 255).astype(np.uint8))
                       .resize((w, h), Image.BILINEAR)).astype(np.float32) / 255
    base -= (fibre[..., None] - 0.5) * 10
    yy, xx = np.mgrid[0:h, 0:w]
    v = ((xx - w / 2) / (w / 2)) ** 2 + ((yy - h / 2) / (h / 2)) ** 2
    base *= (1 - 0.32 * np.clip(v - 0.35, 0, 1.2))[..., None]
    return Image.fromarray(np.clip(base, 0, 255).astype(np.uint8)).convert("RGBA")


PAINTERS = {
    "desert": lambda w, h, r: paint_desert(w, h, r),
    "battlefield": lambda w, h, r: paint_desert(w, h, r, battle=True),
    "city": paint_city, "camp": paint_camp, "night": paint_night, "home": paint_home, "shop": paint_shop,
    "mountains": paint_mountains, "meadow": paint_meadow, "sky": paint_sky,
}


def picture(place: str, text: str, W: int, H: int, cache: Path, kind: str | None = None,
            variant: int = 0) -> tuple[str, str]:
    """The painted picture for a place, a little wider than the frame (for panning).
    Returns (png path, kind). The same place always gets the same picture."""
    kind = kind or kind_of(place, text)
    key = re.sub(r"\W+", "", (place or kind).lower()) or kind
    seed = int(hashlib.sha1(f"{kind}|{key}|{variant}".encode()).hexdigest()[:8], 16)
    pw, ph = int(W * PAN) // 2 * 2, H
    out = cache / f"scene_{kind}_{seed:x}_{pw}x{ph}.png"
    if out.exists():
        return str(out), kind
    cache.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    if kind == "parchment":
        img = paper(pw, ph, seed)
    else:
        img = doodle(PAINTERS[kind](pw * SS, ph * SS, rng), (pw, ph), seed)
    _grain(img, seed, 2.5).save(out)
    return str(out), kind


# ======================================================================= quote cards
def _wrap(text: str, font, max_w: float, d: ImageDraw.ImageDraw) -> list[str]:
    lines, cur = [], ""
    for word in text.split():
        t = f"{cur} {word}".strip()
        if d.textlength(t, font=font) <= max_w or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def card(text: str, ref: str, W: int, H: int, cache: Path, font_path: str, style: str = "scroll") -> str:
    """A parchment card: the words on an unrolled scroll (or inside an Islamic arch), with the
    reference under it ('Sahih al-Bukhari')."""
    key = hashlib.sha1(f"{text}|{ref}|{W}|{H}|{style}".encode()).hexdigest()[:16]
    out = cache / f"card_{key}.png"
    if out.exists():
        return str(out)
    cache.mkdir(parents=True, exist_ok=True)
    pw = W
    img = paper(pw, H, 7)
    d = ImageDraw.Draw(img)
    cx = pw / 2
    long = W > H
    if style == "arch":
        aw, ah = (W * 0.62, H * 0.72) if long else (W * 0.86, H * 0.5)
        x0, y0 = cx - aw / 2, H * 0.12
        gold, deep = "#c79a3f", "#8a6420"

        def arch(inset):  # a pointed (Islamic) arch over straight sides
            xa, xb, top, bottom = x0 + inset, x0 + aw - inset, y0 + inset, y0 + ah - inset
            spring = top + (xb - xa) * 0.42
            pts = [(xa, bottom), (xa, spring)]
            for t in np.linspace(0, 1, 30):
                pts.append((xa + (xb - xa) / 2 * t, spring - (spring - top) * math.sin(t * math.pi / 2) ** 0.8))
            for t in np.linspace(1, 0, 30):
                pts.append((xb - (xb - xa) / 2 * t, spring - (spring - top) * math.sin(t * math.pi / 2) ** 0.8))
            pts += [(xb, spring), (xb, bottom)]
            return pts
        d.polygon(arch(0), fill="#f4f1ea")
        d.line(arch(0) + [arch(0)[0]], fill=gold, width=max(6, H // 90), joint="curve")
        d.line(arch(H * 0.02) + [arch(H * 0.02)[0]], fill=deep, width=max(2, H // 300), joint="curve")
        box = (x0 + aw * 0.1, y0 + ah * 0.3, aw * 0.8, ah * 0.6)
    else:  # an unrolled scroll with rolled ends
        sw, sh = (W * 0.7, H * 0.5) if long else (W * 0.88, H * 0.36)
        x0, y0 = cx - sw / 2, H * (0.14 if long else 0.2)
        d.rectangle([x0, y0, x0 + sw, y0 + sh], fill="#f6f1e4", outline=INK, width=max(3, H // 200))
        for xr in (x0, x0 + sw):
            d.rounded_rectangle([xr - H * 0.03, y0 - H * 0.03, xr + H * 0.03, y0 + sh + H * 0.03],
                                radius=H * 0.03, fill="#e3d5b6", outline=INK, width=max(3, H // 220))
        box = (x0 + sw * 0.07, y0 + sh * 0.1, sw * 0.86, sh * 0.8)
    bx, by, bw, bh = box
    size = int(H * (0.085 if long else 0.05))
    while size > 18:
        f = ImageFont.truetype(font_path, size)
        lines = _wrap(text, f, bw, d)
        if len(lines) * size * 1.25 <= bh:
            break
        size = int(size * 0.9)
    total = len(lines) * size * 1.25
    y = by + (bh - total) / 2
    for ln in lines:
        d.text((cx, y), ln, font=f, fill="#3a2a1a", anchor="ma")
        y += size * 1.25
    if ref:
        rf = ImageFont.truetype(font_path, int(H * (0.05 if long else 0.032)))
        ry = (y0 + (ah if style == "arch" else sh)) + H * 0.05
        d.text((cx, ry), ref, font=rf, fill="#7a2e1f", anchor="ma", stroke_width=2, stroke_fill="#f5e7c9")
    _grain(img, 7, 2.5).save(out)
    return str(out)


# ======================================================================= props
PROPS = ["sword", "swords", "broken_sword", "flag", "shield", "crown", "scroll", "hourglass", "bulb", "heart",
         "tent", "map_pin"]
PROP_WORDS = [  # first match wins
    ("broken_sword", ["swords had broken", "broken in his hand", "nine swords", "broke"]),
    ("sword", ["sword of allah", "swords of allah", "saifullah", "sword"]),
    ("swords", ["battle", "battles", "fought", "fighting", "fight", "war", "wars", "attack", "warfare", "conflict"]),
    ("crown", ["empire", "empires", "kingdom", "kingdoms", "caliph", "caliphate", "powers", "leadership", "command",
               "commander", "commanders", "legendary"]),
    ("flag", ["army", "armies", "troops", "forces", "banner", "campaign", "campaigns", "expedition", "victory",
              "victories", "marched"]),
    ("shield", ["protect", "protecting", "defense", "defence", "guarded", "survived", "wounded"]),
    ("hourglass", ["years", "year", "time", "passed", "later", "period", "eventually", "final days"]),
    ("bulb", ["realize", "realized", "recognize", "understand", "understood", "idea", "strategist", "intelligence",
              "awareness", "noticed", "opportunity", "decision", "reconsidering", "imagine"]),
    ("scroll", ["recorded", "account", "reports", "history", "historical", "story", "treaty", "documented"]),
    ("heart", ["emotional", "human", "faith", "embraced", "love", "pleased", "unity"]),
    ("tent", ["camp", "tent", "tribe", "tribes", "clan", "family"]),
]
NUMBERS = {"two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
           "ten": "10", "hundred": "100", "thousand": "1000"}


def prop_for(text: str) -> tuple[str, str]:
    """A picture that goes with what is said ('nine swords had broken' -> broken sword, '9'),
    or ('', '')."""
    low = " " + re.sub(r"[^a-z' ]", " ", (text or "").lower()) + " "
    prop = ""
    for name, words in PROP_WORDS:
        if any(f" {w} " in low for w in words):
            prop = name
            break
    num = ""
    m = re.search(r"\b(two|three|four|five|six|seven|eight|nine|ten|hundred|thousand)\s+([a-z]+)", low)
    if m and m.group(2) not in ("of", "years", "or", "and", "more", "times", "out"):
        num = NUMBERS[m.group(1)]
    return prop, num


def prop_picture(name: str, size: int, cache: Path, number: str = "", font_path: str = "") -> str:
    """A hand-drawn prop (sword, flag, crown...) with a soft outline, `size` px tall."""
    out = cache / f"prop_{name}_{number}_{size}.png"
    if out.exists():
        return str(out)
    cache.mkdir(parents=True, exist_ok=True)
    S = size * SS
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    ink = (34, 28, 24, 255)
    lw = max(3, S // 45)
    c = S / 2

    def poly(pts, fill):
        d.polygon(pts, fill=fill)
        d.line(pts + [pts[0]], fill=ink, width=lw, joint="curve")

    def sword(cx, cy, ang, length, broken=False):
        ca, sa = math.cos(ang), math.sin(ang)
        R = lambda x, y: (cx + x * ca - y * sa, cy + x * sa + y * ca)  # noqa: E731
        bl, bw = length * 0.68, length * 0.05
        tip = [R(bl * (0.55 if broken else 1.0), 0)]
        if broken:
            blade = [R(0, -bw), R(bl * 0.5, -bw), R(bl * 0.56, -bw * 0.2), R(bl * 0.52, bw * 0.4), R(bl * 0.58, bw),
                     R(0, bw)]
        else:
            blade = [R(0, -bw), R(bl * 0.88, -bw), tip[0], R(bl * 0.88, bw), R(0, bw)]
        poly(blade, (214, 220, 228, 255))
        d.line([R(0, 0), R(bl * (0.5 if broken else 0.85), 0)], fill=(170, 178, 190, 255), width=max(2, lw // 2))
        poly([R(-bw * 0.6, -bw * 3.2), R(bw * 0.6, -bw * 3.2), R(bw * 0.6, bw * 3.2), R(-bw * 0.6, bw * 3.2)],
             (200, 150, 60, 255))
        poly([R(-length * 0.22, -bw * 0.8), R(-bw * 0.6, -bw * 0.8), R(-bw * 0.6, bw * 0.8), R(-length * 0.22, bw * 0.8)],
             (110, 70, 40, 255))
        px, py = R(-length * 0.25, 0)
        d.ellipse([px - bw * 1.3, py - bw * 1.3, px + bw * 1.3, py + bw * 1.3], fill=(200, 150, 60, 255), outline=ink,
                  width=lw)
        if broken:
            fx, fy = R(bl * 0.8, bw * 3)
            poly([(fx, fy), (fx + bl * 0.25 * ca, fy + bl * 0.25 * sa), (fx + bw * 1.5 * -sa, fy + bw * 1.5 * ca)],
                 (214, 220, 228, 255))

    if name == "sword":
        sword(c - S * 0.32, c + S * 0.32, -math.pi / 4, S * 0.95)
        for k in range(8):  # a little shine around it
            a = k * math.pi / 4
            d.line([(c + math.cos(a) * S * 0.36, c + math.sin(a) * S * 0.36),
                    (c + math.cos(a) * S * 0.46, c + math.sin(a) * S * 0.46)], fill=(240, 190, 60, 255), width=lw)
    elif name == "swords":
        sword(c - S * 0.32, c + S * 0.32, -math.pi / 4, S * 0.9)
        sword(c + S * 0.32, c + S * 0.32, -3 * math.pi / 4, S * 0.9)
    elif name == "broken_sword":
        sword(c - S * 0.3, c + S * 0.25, -math.pi / 5, S * 0.95, broken=True)
    elif name == "flag":
        d.line([(S * 0.3, S * 0.95), (S * 0.3, S * 0.05)], fill=(110, 70, 40, 255), width=lw * 2)
        pts = [(S * 0.3, S * 0.08)]
        for t in np.linspace(0, 1, 14):
            pts.append((S * 0.3 + S * 0.6 * t, S * 0.08 + math.sin(t * 5) * S * 0.04))
        for t in np.linspace(1, 0, 14):
            pts.append((S * 0.3 + S * 0.6 * t, S * 0.46 + math.sin(t * 5) * S * 0.04))
        poly(pts, (47, 110, 70, 255))
    elif name == "shield":
        d.ellipse([S * 0.1, S * 0.1, S * 0.9, S * 0.9], fill=(160, 100, 55, 255), outline=ink, width=lw)
        d.ellipse([S * 0.18, S * 0.18, S * 0.82, S * 0.82], outline=(200, 150, 60, 255), width=lw * 2)
        d.ellipse([S * 0.4, S * 0.4, S * 0.6, S * 0.6], fill=(200, 150, 60, 255), outline=ink, width=lw)
    elif name == "crown":
        poly([(S * 0.1, S * 0.75), (S * 0.1, S * 0.3), (S * 0.3, S * 0.5), (S * 0.5, S * 0.22), (S * 0.7, S * 0.5),
              (S * 0.9, S * 0.3), (S * 0.9, S * 0.75)], (240, 190, 60, 255))
        for x, col in ((0.3, (180, 40, 40, 255)), (0.5, (40, 120, 180, 255)), (0.7, (180, 40, 40, 255))):
            d.ellipse([S * (x - 0.05), S * 0.58, S * (x + 0.05), S * 0.68], fill=col, outline=ink, width=lw // 2)
    elif name == "scroll":
        d.rectangle([S * 0.18, S * 0.22, S * 0.82, S * 0.78], fill=(243, 228, 195, 255), outline=ink, width=lw)
        for y in (0.2, 0.8):
            d.rounded_rectangle([S * 0.12, S * (y - 0.06), S * 0.88, S * (y + 0.06)], radius=S * 0.06,
                                fill=(216, 179, 122, 255), outline=ink, width=lw)
        for k in range(4):
            y = S * (0.36 + k * 0.1)
            d.line([(S * 0.28, y), (S * (0.72 - 0.08 * (k == 3)), y)], fill=(120, 90, 60, 255), width=max(2, lw // 2))
    elif name == "hourglass":
        d.rectangle([S * 0.2, S * 0.08, S * 0.8, S * 0.14], fill=(110, 70, 40, 255), outline=ink, width=lw)
        d.rectangle([S * 0.2, S * 0.86, S * 0.8, S * 0.92], fill=(110, 70, 40, 255), outline=ink, width=lw)
        poly([(S * 0.27, S * 0.14), (S * 0.73, S * 0.14), (S * 0.52, S * 0.5), (S * 0.73, S * 0.86), (S * 0.27, S * 0.86),
              (S * 0.48, S * 0.5)], (220, 235, 245, 255))
        d.polygon([(S * 0.33, S * 0.86), (S * 0.67, S * 0.86), (S * 0.5, S * 0.68)], fill=(230, 180, 90, 255))
        d.polygon([(S * 0.38, S * 0.24), (S * 0.62, S * 0.24), (S * 0.5, S * 0.42)], fill=(230, 180, 90, 255))
    elif name == "bulb":
        d.ellipse([S * 0.22, S * 0.08, S * 0.78, S * 0.64], fill=(255, 226, 110, 255), outline=ink, width=lw)
        d.rectangle([S * 0.38, S * 0.6, S * 0.62, S * 0.8], fill=(170, 175, 185, 255), outline=ink, width=lw)
        for k in range(7):
            a = math.pi + k * math.pi / 6
            d.line([(c + math.cos(a) * S * 0.36, S * 0.36 + math.sin(a) * S * 0.36),
                    (c + math.cos(a) * S * 0.46, S * 0.36 + math.sin(a) * S * 0.46)], fill=(240, 190, 60, 255), width=lw)
    elif name == "heart":
        pts = []
        for t in np.linspace(0, 2 * math.pi, 80):
            x = 16 * math.sin(t) ** 3
            y = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
            pts.append((c + x * S / 40, S * 0.45 - y * S / 40))
        poly(pts, (205, 55, 60, 255))
    elif name == "tent":
        poly([(S * 0.08, S * 0.85), (c, S * 0.15), (S * 0.92, S * 0.85)], (239, 228, 207, 255))
        poly([(S * 0.4, S * 0.85), (c, S * 0.45), (S * 0.6, S * 0.85)], (120, 80, 50, 255))
    elif name == "map_pin":
        d.pieslice([S * 0.25, S * 0.08, S * 0.75, S * 0.58], 0, 360, fill=(200, 50, 50, 255), outline=ink, width=lw)
        poly([(S * 0.3, S * 0.45), (c, S * 0.92), (S * 0.7, S * 0.45)], (200, 50, 50, 255))
        d.ellipse([S * 0.4, S * 0.22, S * 0.6, S * 0.42], fill=(255, 255, 255, 255))
    if number and font_path:
        f = ImageFont.truetype(font_path, int(S * 0.42))
        d.text((S * 0.82, S * 0.2), number, font=f, anchor="mm", fill=(192, 57, 43, 255), stroke_width=max(3, S // 60),
               stroke_fill=(255, 255, 255, 255))
    img.resize((size, size), Image.LANCZOS).save(out)
    return str(out)


# ======================================================================= battle map
MAP_WORDS = ["from behind", "around the hill", "formation", "positions", "position", "withdrawal", "reorganized",
             "reorganised", "flank", "cavalry attack", "on a hill", "properly guarded", "outcome of an entire battle",
             "positioning", "coordination", "move troops", "struck"]


def wants_map(text: str) -> bool:
    low = (text or "").lower()
    return any(w in low for w in MAP_WORDS)


ARROW_STEPS = 10


def battle_map(W: int, H: int, cache: Path, variant: int = 0) -> tuple[str, str]:
    """A parchment battle map seen from above: a hill, two armies, and the red arrow of the move
    (drawn as a separate picture so it can be animated). Returns (map png, arrow png)."""
    out, arr = cache / f"map_{variant}_{W}x{H}.png", cache / f"maparrow_{variant}_{W}x{H}.png"
    if out.exists() and arr.exists() and (cache / f"maparrow_{variant}_{W}x{H}_{ARROW_STEPS}.png").exists():
        return str(out), str(arr)
    cache.mkdir(parents=True, exist_ok=True)
    rng = random.Random(100 + variant)
    w, h = W * SS, H * SS
    img = Image.new("RGBA", (w, h), PAPER + (255,))
    d = ImageDraw.Draw(img)
    ink = (90, 60, 35, 255)
    # hill with contour lines
    hx, hy = w * 0.36, h * 0.34
    for k in range(4):
        rx, ry = w * (0.16 - k * 0.035), h * (0.14 - k * 0.03)
        d.ellipse([hx - rx, hy - ry, hx + rx, hy + ry], fill=_mix("#cfb688", "#9c8a5c", k / 4) + (255,) if k == 0 else None,
                  outline=ink, width=SS * 3)
    # river
    pts = [(w * (0.3 + 0.68 * t), h * (0.84 - 0.1 * t) + math.sin(t * 7) * h * 0.025) for t in np.linspace(0, 1, 60)]
    d.line(pts, fill=(110, 160, 200, 255), width=SS * 14, joint="curve")

    def block(cx, cy, colour, n=4, m=6):
        for i in range(n):
            for j in range(m):
                x, y = cx + (j - m / 2) * w * 0.018, cy + (i - n / 2) * h * 0.04
                d.rectangle([x - w * 0.006, y - h * 0.012, x + w * 0.006, y + h * 0.012], fill=colour, outline=ink)
    block(w * 0.6, h * 0.55, (47, 110, 70, 255))  # one side
    block(w * 0.36, h * 0.2, (47, 110, 70, 255), n=2, m=4)  # archers on the hill
    block(w * 0.86, h * 0.3, (170, 50, 40, 255), n=3, m=4)  # the other side's riders
    doodle(img, (W, H), 11 + variant, wash=0.22).save(out)
    path = []
    for t in np.linspace(0, 1, 60):  # around the hill and in from behind
        path.append((w * 0.82 - w * 0.6 * t, h * 0.28 - math.sin(t * math.pi) * h * 0.24 + t * h * 0.22))
    steps = []
    for k in range(1, ARROW_STEPS + 1):  # the arrow drawn bit by bit, so it can grow on screen
        part = path[:max(2, int(len(path) * k / ARROW_STEPS))]
        a = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ad = ImageDraw.Draw(a)
        for i in range(0, len(part) - 1, 2):
            ad.line([part[i], part[i + 1]], fill=(192, 40, 35, 255), width=SS * 12)
        (x1, y1), (x2, y2) = part[-2], part[-1]
        ang = math.atan2(y2 - y1, x2 - x1)
        L = w * 0.03
        ad.polygon([(x2 + math.cos(ang) * L, y2 + math.sin(ang) * L),
                    (x2 + math.cos(ang + 2.5) * L, y2 + math.sin(ang + 2.5) * L),
                    (x2 + math.cos(ang - 2.5) * L, y2 + math.sin(ang - 2.5) * L)], fill=(192, 40, 35, 255))
        p = cache / f"maparrow_{variant}_{W}x{H}_{k}.png"
        a.resize((W, H), Image.LANCZOS).save(p)
        steps.append(str(p))
    import shutil
    shutil.copy(steps[-1], arr)
    return str(out), str(arr)


def arrow_steps(W: int, H: int, cache: Path, variant: int = 0) -> list[str]:
    battle_map(W, H, cache, variant)
    return [str(cache / f"maparrow_{variant}_{W}x{H}_{k}.png") for k in range(1, ARROW_STEPS + 1)]
