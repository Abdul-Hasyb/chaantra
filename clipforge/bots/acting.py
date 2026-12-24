"""Story scenes, drawn by hand: the video shows the story itself.

Every line of the voiceover becomes one or two short shots that act out what is said, in the
style of explainer channels: clean off-white paper, one clear drawing (two armies facing each
other, archers on a hill, riders charging round it), simple faceless stick people doing things,
and the key words popping up big in bold letters.

Your own stickman is the narrator. He is not in the story: he pops up big from the bottom of the
frame only for the hook, when he talks to you ("imagine...", "think about that"), at the big
turns, and at the end.

Pictures are drawn with a slightly shaky pen (like a hand), not filtered from a picture, and each
shot is rendered frame by frame here and piped to ffmpeg.
"""
from __future__ import annotations

import hashlib
import math
import random
import re
import subprocess
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

FPS = 30
SS = 2  # drawings are made at twice the size, then shrunk: smooth lines
PAPER = (238, 235, 228)
INK = (40, 38, 36)
NAVY = (31, 42, 92)
RED = (192, 57, 43)
TEAMS = {  # robe wash, headwear, flag
    "us": ((150, 178, 140), (70, 120, 80), (47, 110, 70)),
    "them": ((205, 150, 135), (150, 60, 50), (170, 50, 40)),
    "plain": ((200, 195, 185), (120, 110, 100), (120, 110, 100)),
}
TITLE_FONT = "Fredoka-Bold.ttf"


# ======================================================================= pen
def _wobble(pts, amp, seed):
    """A hand-drawn line: the points nudged a little, smoothly."""
    rng = np.random.default_rng(seed)
    pts = np.asarray(pts, np.float32)
    if len(pts) < 2 or amp <= 0:
        return [tuple(p) for p in pts]
    # resample so long lines wobble along their length
    seg = np.r_[0, np.cumsum(np.hypot(*np.diff(pts, axis=0).T))]
    n = max(2, int(seg[-1] / max(amp * 6, 1)) + 1)
    s = np.linspace(0, seg[-1], n)
    x, y = np.interp(s, seg, pts[:, 0]), np.interp(s, seg, pts[:, 1])
    k = max(2, n // 4)
    nx = np.interp(np.linspace(0, k - 1, n), np.arange(k), rng.normal(0, amp, k))
    ny = np.interp(np.linspace(0, k - 1, n), np.arange(k), rng.normal(0, amp, k))
    return list(zip(x + nx, y + ny))


class Pen:
    """Draws on a supersampled RGBA canvas; coordinates are in output pixels."""

    def __init__(self, w: int, h: int, bg=(0, 0, 0, 0), width: float = 3.0, seed: int = 1):
        self.w, self.h = w, h
        self.im = Image.new("RGBA", (w * SS, h * SS), bg)
        self.d = ImageDraw.Draw(self.im)
        self.lw = width
        self.seed = seed

    def _s(self, pts):
        return [(x * SS, y * SS) for x, y in pts]

    def line(self, pts, width=None, colour=INK, wobble=1.0, closed=False):
        self.seed += 1
        pts = list(pts) + ([pts[0]] if closed else [])
        p = _wobble(pts, wobble * (width or self.lw) * 0.35, self.seed)
        w = int(round((width or self.lw) * SS))
        self.d.line(self._s(p), fill=colour, width=w, joint="curve")
        r = w / 2
        for x, y in (self._s(p)[0], self._s(p)[-1]):
            self.d.ellipse([x - r, y - r, x + r, y + r], fill=colour)

    def shape(self, pts, fill, width=None, colour=INK, wobble=1.0):
        self.seed += 1
        p = _wobble(list(pts) + [pts[0]], wobble * (width or self.lw) * 0.35, self.seed)
        self.d.polygon(self._s(p), fill=fill)
        if width != 0:
            self.d.line(self._s(p), fill=colour, width=int(round((width or self.lw) * SS)), joint="curve")

    def circle(self, cx, cy, r, fill=None, width=None, colour=INK, wobble=0.6):
        pts = [(cx + r * math.cos(a), cy + r * math.sin(a)) for a in np.linspace(0, 2 * math.pi, 28, endpoint=False)]
        if fill is not None:
            self.d.ellipse([(cx - r) * SS, (cy - r) * SS, (cx + r) * SS, (cy + r) * SS], fill=fill)
        self.line(pts, width=width, colour=colour, wobble=wobble, closed=True)

    def done(self) -> Image.Image:
        return self.im.resize((self.w, self.h), Image.LANCZOS)


def _rgba(im: Image.Image):
    a = np.asarray(im.convert("RGBA"))
    return np.ascontiguousarray(a[..., :3]), (a[..., 3:4].astype(np.float32) / 255.0)


def blend(dst: np.ndarray, spr, x: float, y: float, alpha: float = 1.0):
    """Paint sprite (rgb, a) with its top-left at (x, y)."""
    rgb, a = spr
    h, w = a.shape[:2]
    x, y = int(round(x)), int(round(y))
    x0, y0, x1, y1 = max(0, x), max(0, y), min(dst.shape[1], x + w), min(dst.shape[0], y + h)
    if x1 <= x0 or y1 <= y0:
        return
    sa = a[y0 - y:y1 - y, x0 - x:x1 - x] * alpha
    roi = dst[y0:y1, x0:x1]
    roi[:] = (roi * (1 - sa) + rgb[y0 - y:y1 - y, x0 - x:x1 - x] * sa).astype(np.uint8)


# ======================================================================= paper and places
def paper(W: int, H: int, seed: int = 3) -> np.ndarray:
    base = np.empty((H, W, 3), np.float32)
    base[:] = PAPER
    yy, xx = np.mgrid[0:H, 0:W]
    v = ((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2
    base *= (1 - 0.07 * np.clip(v - 0.45, 0, 1.6))[..., None]
    rng = np.random.default_rng(seed)
    noise = cv2.resize(rng.normal(0, 1, (H // 6, W // 6)).astype(np.float32), (W, H))
    base += noise[..., None] * 2.2
    return np.clip(base, 0, 255).astype(np.uint8)


def ground(pen: Pen, W: int, H: int, y: float, seed: int, wash=(226, 214, 186, 255), ticks=True):
    """A wobbly horizon with a light sand wash below and a few pebbles and grass ticks."""
    rng = random.Random(seed)
    pts = [(x, y + math.sin(x / W * 5 + seed) * H * 0.008) for x in np.linspace(-20, W + 20, 30)]
    pen.shape(pts + [(W + 20, H + 20), (-20, H + 20)], fill=wash, width=0)
    pen.line(pts, width=pen.lw)
    if ticks:
        for _ in range(16):
            x, yy = rng.uniform(0, W), rng.uniform(y + H * 0.05, H * 0.98)
            if rng.random() < 0.5:
                pen.circle(x, yy, rng.uniform(3, 7), width=pen.lw * 0.6)
            else:
                pen.line([(x, yy), (x + 4, yy - 10)], width=pen.lw * 0.6)
                pen.line([(x + 8, yy), (x + 9, yy - 13)], width=pen.lw * 0.6)


def mountain(pen: Pen, x0, x1, base, top, seed, fill=(214, 204, 182, 255)):
    rng = random.Random(seed)
    n = 9
    pts = [(x0, base)]
    for i in range(1, n):
        f = i / n
        hgt = math.sin(f * math.pi) ** 0.8 * (1 - 0.18 * rng.random())
        pts.append((x0 + (x1 - x0) * f, base - (base - top) * hgt))
    pts.append((x1, base))
    pen.shape(pts, fill=fill)
    for i in range(2, n - 1, 2):  # a few hatch strokes on the slopes
        x, yy = pts[i]
        pen.line([(x, yy + (base - yy) * 0.15), (x - (x1 - x0) * 0.03, yy + (base - yy) * 0.45)], width=pen.lw * 0.6)


def hill(pen: Pen, cx, base, w, h, fill=(220, 208, 178, 255)):
    pts = [(cx - w / 2 + w * t, base - h * math.sin(t * math.pi) ** 0.7) for t in np.linspace(0, 1, 18)]
    pen.shape(pts, fill=fill)
    for k in range(3):
        x = cx - w * 0.25 + k * w * 0.22
        pen.line([(x, base - h * 0.35), (x - w * 0.05, base - h * 0.1)], width=pen.lw * 0.6)


# ======================================================================= stick people (faceless)
def figure(h: int, team: str = "plain", pose: str = "stand", k: int = 0, carry: str = "spear",
           facing: int = 1, seed: int = 0) -> tuple:
    """A simple stick person in a robe with headwear, no face. pose: stand, walk, run, cheer,
    fall; k is the step (0-3). Returns a sprite with its feet at the bottom centre."""
    w = int(h * 0.9)
    pen = Pen(w, h + 4, width=max(2.0, h / 34), seed=seed * 31 + k)
    robe, cap, _ = TEAMS.get(team, TEAMS["plain"])
    cx, foot = w / 2, h
    hr = h * 0.11
    head = (cx, hr + 2)
    neck = (cx, hr * 2 + 3)
    hip = (cx, h * 0.58)
    lean = {"run": 0.12, "walk": 0.04}.get(pose, 0.0) * facing
    neck = (neck[0] + lean * h * 0.3, neck[1])
    head = (head[0] + lean * h * 0.35, head[1])
    ph = k / 4 * 2 * math.pi
    swing = {"walk": 0.35, "run": 0.7}.get(pose, 0.0)
    legs = []
    for s in (1, -1):
        a = math.sin(ph) * swing * s
        knee = (hip[0] + math.sin(a) * h * 0.2, hip[1] + math.cos(a) * h * 0.2)
        back = 0.25 if (pose == "run" and s * math.sin(ph) < 0) else 0
        legs.append([hip, knee, (knee[0] + math.sin(a - back * facing) * h * 0.21, min(foot, knee[1] + h * 0.21))])
    # robe: a light wash trapezoid from the shoulders to the knees
    pen.shape([(neck[0] - h * 0.07, neck[1] + 4), (neck[0] + h * 0.07, neck[1] + 4),
               (hip[0] + h * 0.12, h * 0.74), (hip[0] - h * 0.12, h * 0.74)], fill=robe + (255,), width=pen.lw * 0.8)
    for lg in legs:
        pen.line(lg)
    # arms
    if pose == "cheer":
        arms = [[(neck[0], neck[1] + 6), (neck[0] - h * 0.12, neck[1] - h * 0.08), (neck[0] - h * 0.16, neck[1] - h * 0.2)],
                [(neck[0], neck[1] + 6), (neck[0] + h * 0.12, neck[1] - h * 0.08), (neck[0] + h * 0.16, neck[1] - h * 0.2)]]
    else:
        arms = []
        for s in (1, -1):
            a = -math.sin(ph) * swing * s * 0.8
            el = (neck[0] + math.sin(a) * h * 0.14, neck[1] + 6 + math.cos(a) * h * 0.14)
            arms.append([(neck[0], neck[1] + 6), el, (el[0] + math.sin(a + 0.3 * facing) * h * 0.13, el[1] + h * 0.12)])
    for ar in arms:
        pen.line(ar)
    hand = arms[0][-1] if facing > 0 else arms[1][-1]
    if carry == "spear" and pose != "cheer":
        top = (hand[0] + facing * h * 0.05, hand[1] - h * 0.55)
        pen.line([(hand[0] - facing * h * 0.02, hand[1] + h * 0.15), top], width=pen.lw * 0.8)
        pen.shape([(top[0] - 5, top[1] + 4), (top[0] + facing * 2, top[1] - 12), (top[0] + 5, top[1] + 4)],
                  fill=(200, 200, 205, 255), width=pen.lw * 0.6)
    elif carry == "bow":
        bx = hand[0] + facing * h * 0.06
        pen.line([(bx - facing * 4, hand[1] - h * 0.2), (bx + facing * h * 0.08, hand[1]),
                  (bx - facing * 4, hand[1] + h * 0.2)], width=pen.lw * 0.8)
        pen.line([(bx - facing * 4, hand[1] - h * 0.2), (bx - facing * 4, hand[1] + h * 0.2)], width=1.2, wobble=0)
    elif carry == "flag":
        pole = (hand[0], hand[1] - h * 0.65)
        pen.line([(hand[0], hand[1] + h * 0.15), pole], width=pen.lw * 0.9)
        _, _, flag = TEAMS.get(team, TEAMS["plain"])
        pen.shape([pole, (pole[0] + facing * h * 0.3, pole[1] + h * 0.07), (pole[0], pole[1] + h * 0.16)],
                  fill=flag + (255,), width=pen.lw * 0.7)
    # head: blank, with a turban/cap in the team colour
    pen.circle(*head, hr, fill=(250, 248, 242, 255))
    pen.shape([(head[0] - hr * 1.02, head[1] - hr * 0.15), (head[0] - hr * 0.8, head[1] - hr * 0.85),
               (head[0], head[1] - hr * 1.12), (head[0] + hr * 0.8, head[1] - hr * 0.85),
               (head[0] + hr * 1.02, head[1] - hr * 0.15)], fill=cap + (255,), width=pen.lw * 0.7)
    im = pen.done()
    if facing < 0:
        im = im.transpose(Image.FLIP_LEFT_RIGHT)
    return _rgba(im)


def rider(h: int, team: str = "them", k: int = 0, facing: int = 1, seed: int = 0) -> tuple:
    """A faceless rider with a spear on a galloping horse; h is the full height."""
    w = int(h * 1.5)
    pen = Pen(w, h + 4, width=max(2.0, h / 40), seed=seed * 17 + k)
    robe, cap, _ = TEAMS[team]
    horse = (165, 120, 85, 255)
    ph = k / 4 * 2 * math.pi
    by = h * 0.52 + math.sin(ph * 2) * h * 0.015  # body bobs
    bx0, bx1 = w * 0.22, w * 0.72
    body = [(bx0, by), (bx0 + 6, by - h * 0.14), (bx1 - 10, by - h * 0.16), (bx1, by - h * 0.06), (bx1 - 6, by + h * 0.06),
            (bx0 + 8, by + h * 0.07)]
    # legs (behind the body), galloping
    for j, (lx, off) in enumerate(((bx0 + 14, 0), (bx0 + 30, 1.2), (bx1 - 28, 2.4), (bx1 - 14, 3.6))):
        a = math.sin(ph + off) * 0.6
        knee = (lx + math.sin(a) * h * 0.14, by + h * 0.05 + math.cos(a) * h * 0.14)
        pen.line([(lx, by + h * 0.03), knee, (knee[0] + math.sin(a * 1.4) * h * 0.1, min(h, knee[1] + h * 0.17))],
                 width=pen.lw * 1.1)
    pen.shape(body, fill=horse)
    # neck and head
    nk = [(bx1 - 14, by - h * 0.12), (bx1 + w * 0.08, by - h * 0.34), (bx1 + w * 0.17, by - h * 0.3),
          (bx1 + w * 0.15, by - h * 0.22), (bx1 + w * 0.06, by - h * 0.2), (bx1 + 2, by - h * 0.02)]
    pen.shape(nk, fill=horse)
    pen.line([(bx1 + w * 0.06, by - h * 0.33), (bx1 + w * 0.04, by - h * 0.12)], width=pen.lw * 1.6, colour=INK)  # mane
    pen.line([(bx0, by - h * 0.1), (bx0 - w * 0.12, by + math.sin(ph) * h * 0.05), (bx0 - w * 0.15, by + h * 0.1)],
             width=pen.lw * 1.4)  # tail
    pen.shape([(bx0 + w * 0.18, by - h * 0.16), (bx0 + w * 0.34, by - h * 0.16), (bx0 + w * 0.32, by - h * 0.04),
               (bx0 + w * 0.2, by - h * 0.04)], fill=robe + (255,), width=pen.lw * 0.6)  # saddle cloth
    # the rider
    sx, sy = bx0 + w * 0.26, by - h * 0.17
    hr = h * 0.075
    pen.shape([(sx - h * 0.05, sy - h * 0.28), (sx + h * 0.06, sy - h * 0.28), (sx + h * 0.09, sy),
               (sx - h * 0.08, sy)], fill=robe + (255,), width=pen.lw * 0.8)
    pen.line([(sx, sy - h * 0.02), (sx + h * 0.08, sy + h * 0.1), (sx + h * 0.06, sy + h * 0.2)])
    pen.line([(sx + 2, sy - h * 0.24), (sx + h * 0.12, sy - h * 0.14), (sx + h * 0.2, sy - h * 0.16)])
    tip = (sx + w * 0.55, sy - h * 0.3)
    pen.line([(sx - w * 0.05, sy - h * 0.08), tip], width=pen.lw * 0.8)
    pen.shape([(tip[0] - 10, tip[1] - 2), (tip[0] + 10, tip[1] - 6), (tip[0] - 6, tip[1] + 6)], fill=(200, 200, 205, 255),
              width=pen.lw * 0.6)
    hx, hy = sx + 3, sy - h * 0.28 - hr
    pen.circle(hx, hy, hr, fill=(250, 248, 242, 255))
    pen.shape([(hx - hr * 1.02, hy - hr * 0.15), (hx - hr * 0.8, hy - hr * 0.85), (hx, hy - hr * 1.12),
               (hx + hr * 0.8, hy - hr * 0.85), (hx + hr * 1.02, hy - hr * 0.15)], fill=cap + (255,), width=pen.lw * 0.7)
    im = pen.done()
    if facing < 0:
        im = im.transpose(Image.FLIP_LEFT_RIGHT)
    return _rgba(im)


def dust(r: int, k: int, seed: int = 0) -> tuple:
    """A puffy dust cloud (k = 0..5 grows and thins)."""
    rng = random.Random(seed)
    pen = Pen(r * 3, r * 2, width=max(2.0, r / 30), seed=seed + k)
    for _ in range(9):
        cx, cy = r * 1.5 + rng.uniform(-r, r), r + rng.uniform(-r * 0.4, r * 0.5)
        rr = r * rng.uniform(0.3, 0.55) * (0.7 + k * 0.08)
        pen.circle(cx, cy, rr, fill=(232, 222, 200, 255), width=pen.lw * 0.8)
    rgb, a = _rgba(pen.done())
    return rgb, a * max(0.0, 1 - k * 0.1)


def clash_star(r: int) -> tuple:
    pen = Pen(r * 2, r * 2, width=max(2.0, r / 18), seed=7)
    pts = []
    for i in range(16):
        a = i * math.pi / 8
        rr = r * (0.95 if i % 2 == 0 else 0.42)
        pts.append((r + math.cos(a) * rr, r + math.sin(a) * rr))
    pen.shape(pts, fill=(255, 214, 90, 255))
    return _rgba(pen.done())


# ======================================================================= big words
_FONTS: dict = {}


def title_sprite(text: str, H: int, fonts: str, colour=NAVY, size: float = 0.095) -> tuple:
    """Big bold words with a white edge, like the key words in explainer videos."""
    key = (text, H, size, colour)
    if key in _FONTS:
        return _FONTS[key]
    fpath = Path(fonts) / TITLE_FONT
    sz = int(H * size)
    f = ImageFont.truetype(str(fpath), sz) if fpath.exists() else ImageFont.load_default()
    d = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    w = int(d.textlength(text, font=f)) + sz
    im = Image.new("RGBA", (w, int(sz * 1.5)), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((w / 2, sz * 0.75), text, font=f, anchor="mm", fill=colour + (255,),
                            stroke_width=max(4, sz // 12), stroke_fill=(255, 255, 255, 255))
    _FONTS[key] = _rgba(im)
    return _FONTS[key]


def scaled(spr, s: float):
    rgb, a = spr
    if abs(s - 1) < 0.01:
        return spr
    h, w = a.shape[:2]
    nw, nh = max(1, int(w * s)), max(1, int(h * s))
    return (cv2.resize(rgb, (nw, nh), interpolation=cv2.INTER_LINEAR),
            cv2.resize(a, (nw, nh), interpolation=cv2.INTER_LINEAR)[..., None])


def pop(t: float, at: float, dur: float = 0.35) -> float:
    """Scale for a 'pop in': 0 before `at`, overshoots a little, settles at 1."""
    if t < at:
        return 0.0
    u = min(1.0, (t - at) / dur)
    return 1 + 0.18 * math.sin(u * math.pi) if u < 1 else 1.0


# ======================================================================= narrator (your stickman)
def narrator_pics(cast: dict, H: int, cache: Path) -> dict:
    """Your main character's pictures, cropped, at narrator size (big, from the bottom)."""
    out = {}
    hgt = int(H * 1.05)
    for reaction, paths in cast["main"].items():
        pics = []
        for p in paths[:24]:
            key = hashlib.sha1(f"{p}|{Path(p).stat().st_mtime}|{hgt}".encode()).hexdigest()[:14]
            fp = cache / f"narr_{key}.png"
            if not fp.exists():
                cache.mkdir(parents=True, exist_ok=True)
                im = Image.open(p).convert("RGBA")
                box = im.getchannel("A").getbbox() or (0, 0, im.width, im.height)
                im = im.crop(box)
                im = im.resize((max(1, int(im.width * hgt / im.height)), hgt), Image.LANCZOS)
                im.save(fp)
            pics.append(_rgba(Image.open(fp)))
        out[reaction] = pics
    return out


# ======================================================================= what a line shows
BEATS = [  # (beat, words), first match wins
    ("game", ["video game", "game character", "superhero", "movie character", "cartoon"]),
    ("real", ["was real", "true story", "really happened", "really existed", "not a myth"]),
    ("fear", ["reputation", "terrified", "afraid", "feared", "fear of", "tremble", "hearing your name",
              "hearing his name", "life choices"]),
    ("name", ["his name was", "her name was", "known as", "called"]),
    ("join", ["embraced islam", "became a muslim", "became muslim", "accepted islam", "joined the muslims",
              "converted to islam"]),
    ("soldier", ["random soldier", "ordinary soldier", "just a soldier", "just some", "not just"]),
    ("against", ["fought against", "fighting against", "opposite side", "other side", "against the muslims",
                 "enemy of"]),
    ("history", ["in history", "islamic history", "most famous", "greatest", "legendary", "remembered"]),
    ("archers", ["archers were", "archers to", "remain on a hill", "stay on the hill"]),
    ("strike", ["struck from behind", "attacked from behind", "from behind", "charged into", "crashed into"]),
    ("flank", ["around the hill", "cavalry attack", "led a cavalry", "flank", "charged", "cavalry"]),
    ("retreat", ["retreating", "retreat", "fled", "withdrew", "withdrawal", "pulled back", "ran away"]),
    ("archers", ["archers", "on a hill", "the hill", "remain on"]),
    ("chaos", ["changed dramatically", "under pressure", "chaos", "suddenly", "panic", "difficult", "painful"]),
    ("fall", ["were killed", "was killed", "martyred", "fell", "killed"]),
    ("flag", ["stepped forward", "took command", "took the flag", "appointed", "led the army", "lead forces",
              "commander"]),
    ("march", ["marched", "army set out", "sent an army", "expedition", "campaign", "troops"]),
    ("journey", ["travelled", "traveled", "journey", "went to", "migrated", "set off"]),
    ("faceoff", ["facing", "against the", "fought against", "fighting against", "enemy", "army", "armies",
                 "battle", "fight", "war"]),
    ("crowd", ["tribe", "family", "people", "community", "muslims", "quraysh", "clan"]),
]
NARRATOR = re.compile(r"^(imagine|think about|now,? (you|imagine|this)|so,|well,|yes,|but here'?s|and here'?s|"
                      r"here'?s|and honestly|just imagine|sounds like|absolutely|trust me|if you enjoyed|"
                      r"because there are|you might|let'?s|but this is where|and this is where|this is where|"
                      r"the situation changed|everything changed|but wait)|\?\s*$|\byou\b", re.I)
TITLE_WORDS = [  # (words in the line, big title)
    ("struck from behind", "FROM BEHIND!"), ("around the hill", "AROUND THE HILL"), ("cavalry", "CAVALRY"),
    ("opportunity", "OPPORTUNITY"), ("retreat", "RETREAT!"), ("archers", "ARCHERS"), ("revenge", "REVENGE"),
    ("changed dramatically", "EVERYTHING CHANGED"), ("sword of allah", "SWORD OF ALLAH"),
    ("never lost", "UNDEFEATED"), ("undefeated", "UNDEFEATED"), ("legendary", "LEGENDARY"), ("twist", "THE TWIST"),
    ("embraced islam", "HE BECAME MUSLIM"), ("became a muslim", "HE BECAME MUSLIM"), ("empire", "EMPIRES"),
    ("victory", "VICTORY"), ("strategist", "STRATEGIST"), ("leadership", "LEADERSHIP"),
    ("humble", "HUMILITY"), ("real", "THIS WAS REAL"), ("over", "IT'S OVER?"), ("guarded", "UNGUARDED"),
    ("reputation", "REPUTATION"), ("so crazy", "SO CRAZY"), ("opposite side", "OPPOSITE SIDE"),
    ("random soldier", "NOT JUST A SOLDIER"), ("islamic history", "ISLAMIC HISTORY"),
    ("military commanders", "MILITARY COMMANDER"), ("fought against the muslims", "AGAINST THE MUSLIMS"),
    ("interesting", "BUT..."), ("heard that right", "YES, REALLY"), ("video game", "VIDEO GAME?"),
]
NUMWORD = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
           "hundred": 100}


def beat_of(text: str) -> str:
    low = f" {text.lower()} "
    for beat, words in BEATS:
        if any(w in low for w in words):
            return beat
    return ""


def is_narrator(text: str, i: int, n: int) -> bool:
    return i < 2 or i >= n - 2 or bool(NARRATOR.search(text.strip()))


def titles_for(text: str) -> list[str]:
    """The key words of a line, to pop up big (at most two)."""
    from .stickman import EVENT_RE
    low = text.lower()
    out = []
    m = EVENT_RE.search(text)
    if m and not re.search(r"\b(after|revenge|defeat|loss|since|before|like|than|victory)\b[^.]{0,40}$",
                           text[:m.start()], re.I):
        out.append(m.group(1).upper())
    m = re.search(r"\b(two|three|four|five|six|seven|eight|nine|ten|hundred|\d+)\s+([a-z]+)", low)
    if m and m.group(2) not in ("of", "or", "and", "times", "more", "out", "year", "years"):
        n = NUMWORD.get(m.group(1), m.group(1))
        out.append(f"{n} {m.group(2).upper()}")
    for words, title in TITLE_WORDS:
        if re.search(rf"\b{re.escape(words)}(s|ing|ed)?\b", low) and title not in out:
            out.append(title)
    return out[:2]


NOT_SUBJECT = {"Islam", "Muslims", "Muslim", "Allah", "Prophet", "Quraysh", "Makkah", "Madinah", "Battle", "But",
               "And", "The", "He", "His", "Yes", "Well", "So", "Now", "This", "Imagine", "In", "At", "Before"}


def subject_of(lines: list[str]) -> str:
    """Who the story is about: the name said most often ('Khalid')."""
    from collections import Counter
    c = Counter(w for t in lines for w in re.findall(r"\b[A-Z][a-z]{2,}\b", t) if w not in NOT_SUBJECT)
    return c.most_common(1)[0][0] if c else ""


ARABIC_NAMES = {"khalid ibn al-walid": "خالد بن الوليد", "khalid": "خالد", "umar": "عمر", "abu bakr": "أبو بكر",
                "salahuddin": "صلاح الدين", "bilal": "بلال", "hamzah": "حمزة", "abu ubaydah": "أبو عبيدة"}


def full_name(text: str, subject: str) -> str:
    m = re.search(rf"\b({re.escape(subject)}(?:\s+(?:ibn|bin|al|abu)[\s-][\w'-]+(?:[\s-][\w'-]+)?)?)", text) if subject else None
    return m.group(1) if m else subject


def side_of(text: str) -> tuple[str, str]:
    """Which side a line is about: ('us'|'them', other)."""
    low = text.lower()
    them = sum(low.count(w) for w in ("quraysh", "enemy", "byzantine", "persian", "romans"))
    us = low.count("muslim")
    return ("them", "us") if them > us else ("us", "them")


# ======================================================================= a shot
class Shot:
    """One shot: a static background, moving things, big words and a camera."""

    def __init__(self, W: int, H: int, dur: float):
        self.W, self.H, self.dur = W, H, dur
        self.bg = None  # world picture (np rgb), may be wider than the frame
        self.actors = []  # callables (frame, t) drawing in world coordinates
        self.overlays = []  # callables (frame, t) drawing in screen coordinates
        self.cam = [(0.0, (0.5, 0.5, 1.0)), (1.0, (0.5, 0.5, 1.0))]  # (t/dur, (cx, cy, zoom)) in world fractions
        self.shake = []  # (start, end, strength px)
        self.t_offset = 0.0  # a second angle on the same action carries on from here
        self.sfx = [(0.0, "swish", 0.25)]  # (time, sound, volume)

    def camera(self, t):
        u = (t - self.t_offset) / max(self.dur, 1e-3)
        a, b = self.cam[0], self.cam[-1]
        for k in range(len(self.cam) - 1):
            if self.cam[k][0] <= u <= self.cam[k + 1][0]:
                a, b = self.cam[k], self.cam[k + 1]
                break
        f = 0 if b[0] == a[0] else (u - a[0]) / (b[0] - a[0])
        f = f * f * (3 - 2 * f)
        return tuple(a[1][i] + (b[1][i] - a[1][i]) * f for i in range(3))

    def frame(self, t: float) -> np.ndarray:
        t = t + self.t_offset
        world = self.bg.copy()
        for act in self.actors:
            act(world, t)
        wh, ww = world.shape[:2]
        cx, cy, z = self.camera(t)
        s = z * self.H / wh
        dx, dy = 0.0, 0.0
        for a, b, p in self.shake:
            if a <= t <= b:
                dx += math.sin(t * 53) * p
                dy += math.cos(t * 47) * p
        tx = self.W / 2 - cx * ww * s + dx
        ty = self.H / 2 - cy * wh * s + dy
        tx = min(0, max(self.W - ww * s, tx)) + (dx if self.shake else 0)
        ty = min(0, max(self.H - wh * s, ty))
        M = np.float32([[s, 0, tx], [0, s, ty]])
        out = cv2.warpAffine(world, M, (self.W, self.H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        for ov in self.overlays:
            ov(out, t)
        return out


def sfx_events(shots: list[Shot], start: float = 0.0) -> list[tuple[float, str, float]]:
    """All the sound effects of a run of shots, at their times in the video."""
    out, t = [], start
    for sh in shots:
        for at, name, vol in sh.sfx:
            rel = at - sh.t_offset
            if 0 <= rel < sh.dur:
                out.append((t + rel, name, vol))
        t += sh.dur
    return out


def render(shot: Shot, out: str, fade_in: bool = False):
    W, H = shot.W, shot.H
    n = max(1, int(round(shot.dur * FPS)))
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
           "-r", str(FPS), out]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for i in range(n):
            t = i / FPS
            fr = shot.frame(t)
            if fade_in and t < 0.25:
                fr = cv2.addWeighted(fr, t / 0.25, np.full_like(fr, 250), 1 - t / 0.25, 0)
            p.stdin.write(fr.tobytes())
    finally:
        p.stdin.close()
        p.wait()
    if p.returncode:
        raise RuntimeError(f"ffmpeg failed on {out}")
    return out


# ======================================================================= building blocks
def _cycle(frames, t, fps=8):
    return frames[int(t * fps) % len(frames)]


def add_titles(shot: Shot, titles: list[str], fonts: str, y: float = 0.1, at: float = 0.25):
    """Big words pop in one after the other near the top, then breathe."""
    H, W = shot.H, shot.W
    gap = shot.dur / max(len(titles), 1)
    starts = [at + j * max(gap, 1.2) for j in range(len(titles))]
    for j, txt in enumerate(titles):
        if starts[j] > shot.dur - 0.6:
            break
        spr = title_sprite(txt, H, fonts, colour=RED if txt.endswith("!") else NAVY)
        t0 = starts[j]
        t1 = starts[j + 1] if j + 1 < len(titles) else 1e9  # one big phrase at a time
        yy = H * y
        shot.sfx.append((t0, "marker", 0.5))

        def draw(fr, t, spr=spr, t0=t0, yy=yy, t1=t1):
            s = pop(t, t0)
            if s <= 0 or t >= t1:
                return
            s *= 1 + 0.015 * math.sin(t * 2.5)
            sp = scaled(spr, s)
            h, w = sp[1].shape[:2]
            blend(fr, sp, W / 2 - w / 2, yy - h / 2)
        shot.overlays.append(draw)


def add_narrator(shot: Shot, pics: dict, reaction: str, side: str = "right", talking: bool = True):
    """Your stickman pops up from the bottom edge, big, and talks to the camera."""
    W, H = shot.W, shot.H
    shot.sfx = [(0.0, "whoosh", 0.45)]
    have = pics.get(reaction) or pics.get("talking") or pics.get("idle") or next(iter(pics.values()))
    talk = pics.get("talking") if talking and reaction in ("talking", "idle") else None
    idle = pics.get("idle") or have
    x = W * (0.74 if side == "right" else 0.26)

    flip = side == "right" and reaction == "pointing"  # point toward the middle, not off the screen
    if flip:
        have = [(np.ascontiguousarray(rgb[:, ::-1]), np.ascontiguousarray(a[:, ::-1])) for rgb, a in have]

    def draw(fr, t):
        if talk and reaction in ("talking", "idle"):
            spr = (talk if int(t * 5.5) % 2 == 0 else idle)[0]
        else:
            spr = have[0]
        h, w = spr[1].shape[:2]
        rise = 1 - (1 - min(1.0, t / 0.35)) ** 3  # noqa
        y = H - h * 0.62 * rise + H * 0.004 * math.sin(t * 3)
        blend(fr, spr, x - w / 2, y)
    shot.overlays.append(draw)


def army_line(world, sprites, x0, x1, y, n, facing, t, march=0.0, start=0.0, fps=7):
    for i in range(n):
        f = i / max(n - 1, 1)
        x = x0 + (x1 - x0) * f + march * max(0.0, t - start)
        frs = sprites
        spr = frs[(int(t * fps) + i) % len(frs)] if march else frs[i % len(frs)]
        h, w = spr[1].shape[:2]
        blend(world, spr, x - w / 2, y - h + (i % 2) * 6)


# ======================================================================= scenes
def base_world(W, H, seed, wide=1.25, horizon=0.62, mount=True, hill_at=None):
    """Paper with a hand-drawn horizon (and Mount Uhud style ridge behind)."""
    ww = int(W * wide)
    pen = Pen(ww, H, bg=(0, 0, 0, 0), width=3.2, seed=seed)
    if mount:
        mountain(pen, ww * 0.05, ww * 0.6, H * horizon, H * 0.3, seed)
        mountain(pen, ww * 0.5, ww * 0.95, H * horizon, H * 0.42, seed + 1, fill=(222, 213, 194, 255))
    ground(pen, ww, H, H * horizon, seed)
    if hill_at:
        hill(pen, ww * hill_at[0], H * hill_at[1], ww * hill_at[2], H * hill_at[3])
    world = paper(ww, H, seed)
    blend(world, _rgba(pen.done()), 0, 0)
    return world


class Kit:
    """Sprites shared by all scenes of a video, made once, and what the story knows so far
    (who it is about, which side he is on)."""

    def __init__(self, W, H, cast, cache, fonts, subject: str = "", lines: list[str] | None = None):
        self.W, self.H, self.fonts, self.cache = W, H, fonts, Path(cache)
        self._c: dict = {}
        self.subject = subject or subject_of(lines or [])
        self.side = "them"  # the hero's side until the story says he joined the Muslims
        self.seen: dict = {}  # how often each kind of scene has been shown
        self.clips = Clipart(Path(fonts).parent / "clipart.zip")
        self.narr = narrator_pics(cast, H, cache) if cast.get("main") else {}

    def get(self, key, fn):
        if key not in self._c:
            self._c[key] = fn()
        return self._c[key]

    def soldiers(self, team, h, pose="stand", facing=1, carry="spear"):
        n = 4 if pose in ("walk", "run") else 3
        return self.get(("fig", team, h, pose, facing, carry),
                        lambda: [figure(h, team, pose, k if pose in ("walk", "run") else 0, carry, facing, seed=k)
                                 for k in range(n)])

    def riders(self, team, h, facing):
        return self.get(("rider", team, h, facing), lambda: [rider(h, team, k, facing) for k in range(4)])

    def dust(self, r):
        return self.get(("dust", r), lambda: [dust(r, k, seed=r) for k in range(6)])


def scene_faceoff(kit, text, dur, seed):
    W, H = kit.W, kit.H
    sh = Shot(W, H, dur)
    sh.focus = (0.5, 0.74, 0.32)  # where the action is, for the closer angle
    sh.angles = True
    sh.bg = base_world(W, H, seed)
    ww = sh.bg.shape[1]
    a, b = side_of(text)
    left = kit.soldiers("us", int(H * 0.25), facing=1)
    right = kit.soldiers("them", int(H * 0.25), facing=-1)
    lflag = kit.soldiers("us", int(H * 0.28), carry="flag", facing=1)
    rflag = kit.soldiers("them", int(H * 0.28), carry="flag", facing=-1)

    def act(world, t):
        army_line(world, left, ww * 0.06, ww * 0.34, H * 0.86, 6, 1, t)
        army_line(world, right, ww * 0.66, ww * 0.94, H * 0.86, 6, -1, t)
        blend(world, lflag[0], ww * 0.39 - lflag[0][1].shape[1] / 2, H * 0.86 - lflag[0][1].shape[0])
        blend(world, rflag[0], ww * 0.61 - rflag[0][1].shape[1] / 2, H * 0.86 - rflag[0][1].shape[0])
    sh.actors.append(act)
    sh.cam = [(0, (0.3, 0.55, 1.15)), (1, (0.7, 0.55, 1.15))] if seed % 2 else [(0, (0.5, 0.6, 1.0)), (1, (0.5, 0.6, 1.12))]
    labels = []

    def team_labels(fr, t):
        pass
    sh.overlays.append(team_labels)
    return sh, labels


def scene_archers(kit, text, dur, seed, leave=False, empty=False):
    W, H = kit.W, kit.H
    sh = Shot(W, H, dur)
    sh.focus = (0.3, 0.5, 0.42)  # where the action is, for the closer angle
    sh.angles = True
    sh.bg = base_world(W, H, seed, mount=False, hill_at=(0.3, 0.8, 0.42, 0.32))
    ww = sh.bg.shape[1]
    arch = kit.soldiers("us", int(H * 0.16), carry="bow", facing=1)
    run = kit.soldiers("us", int(H * 0.16), pose="run", carry="bow", facing=1)
    army = kit.soldiers("us", int(H * 0.17), facing=1)
    top = H * 0.8 - H * 0.32 * 0.96
    xs = [ww * (0.22 + 0.04 * i) for i in range(5)]
    leave_at = dur * 0.45

    def act(world, t):
        army_line(world, army, ww * 0.55, ww * 0.9, H * 0.86, 7, 1, t)
        for i, x in enumerate(xs):
            if empty:
                continue
            if leave and t > leave_at + i * 0.12:
                u = t - leave_at - i * 0.12
                spr = run[int(t * 10 + i) % len(run)]
                px = x + u * W * 0.28
                py = top + min(1.0, u / 1.2) * H * 0.3
                h, w = spr[1].shape[:2]
                blend(world, spr, px - w / 2, py - h + 6)
            else:
                spr = arch[i % len(arch)]
                h, w = spr[1].shape[:2]
                blend(world, spr, x - w / 2, top - h + 10 + abs(i - 2) * 6)
    sh.actors.append(act)
    if not leave:  # a dashed ring around the archers: "stay here"
        ring = Pen(int(W * 0.36), int(H * 0.34), width=4, seed=seed)
        pts = [(W * 0.18 + math.cos(a) * W * 0.16, H * 0.17 + math.sin(a) * H * 0.14) for a in np.linspace(0, 2 * math.pi, 40)]
        for k in range(0, 40, 2):
            ring.line(pts[k:k + 2], colour=RED, width=4, wobble=0.3)
        ring_spr = _rgba(ring.done())

        def act2(world, t):
            if t > 0.6:
                blend(world, ring_spr, xs[2] - W * 0.18, top - H * 0.24, alpha=min(1.0, (t - 0.6) / 0.4))
        sh.actors.append(act2)
    sh.cam = [(0, (0.3, 0.45, 1.35)), (1, (0.32, 0.5, 1.2))] if not leave else [(0, (0.35, 0.5, 1.1)), (1, (0.5, 0.55, 1.0))]
    return sh


def scene_retreat(kit, text, dur, seed):
    W, H = kit.W, kit.H
    sh = Shot(W, H, dur)
    sh.focus = (0.62, 0.7, 0.3)  # where the action is, for the closer angle
    sh.angles = True
    sh.bg = base_world(W, H, seed)
    ww = sh.bg.shape[1]
    us = kit.soldiers("us", int(H * 0.2), facing=1)
    cheer = kit.soldiers("us", int(H * 0.2), pose="cheer")
    them = kit.soldiers("them", int(H * 0.2), pose="run", facing=1)
    dst = kit.dust(int(H * 0.08))

    def act(world, t):
        for i in range(7):
            x = ww * (0.1 + 0.05 * i)
            spr = cheer[i % 3] if (t > 0.8 and (int(t * 3) + i) % 2) else us[i % 3]
            h, w = spr[1].shape[:2]
            blend(world, spr, x - w / 2, H * 0.8 - h + (i % 2) * 6)
        for i in range(7):
            x = ww * (0.5 + 0.05 * i) + max(0.0, t - 0.3) * W * 0.32
            spr = them[(int(t * 10) + i) % 4]
            h, w = spr[1].shape[:2]
            blend(world, spr, x - w / 2, H * 0.8 - h + (i % 2) * 6)
            if i % 3 == 0 and t > 0.4:
                d = dst[int((t * 6 + i)) % 6]
                blend(world, d, x - w - d[1].shape[1] / 2, H * 0.8 - d[1].shape[0] * 0.8, alpha=0.8)
    sh.actors.append(act)
    sh.cam = [(0, (0.45, 0.6, 1.1)), (1, (0.6, 0.6, 1.05))]
    return sh


def scene_flank(kit, text, dur, seed):
    """Riders gallop in from the right, swing round behind the hill, and come out the other side."""
    W, H = kit.W, kit.H
    sh = Shot(W, H, dur)
    sh.focus = (0.55, 0.66, 0.3)  # where the action is, for the closer angle
    sh.angles = True
    sh.bg = base_world(W, H, seed, mount=False, hill_at=(0.42, 0.72, 0.4, 0.3))
    ww = sh.bg.shape[1]
    rd = kit.riders("them", int(H * 0.22), -1)
    dst = kit.dust(int(H * 0.09))
    # the hill is drawn in the background: riders "behind" it are hidden by a copy of its front
    front = base_world(W, H, seed, mount=False, hill_at=(0.42, 0.72, 0.4, 0.3))
    mask = np.zeros(front.shape[:2], np.float32)
    hx, hb, hw, hh = ww * 0.42, H * 0.72, ww * 0.4, H * 0.3
    pts = np.array([(hx - hw / 2 + hw * t, hb - hh * math.sin(t * math.pi) ** 0.7) for t in np.linspace(0, 1, 30)] +
                   [(hx + hw / 2, H), (hx - hw / 2, H)], np.int32)
    cv2.fillPoly(mask, [pts], 1.0)
    front_spr = (front, mask[..., None])
    group = [(0, 0), (0.1, -0.03), (0.2, 0.02), (0.3, -0.02), (0.42, 0.01)]

    def pos(u):  # along the path, 0..1 -> world x, ground y; behind the hill in the middle
        x = ww * (1.05 - 1.1 * u)
        y = H * (0.8 - 0.14 * math.sin(min(1.0, max(0.0, u)) * math.pi))
        return x, y

    def act(world, t):
        for j, (lag, dy) in enumerate(group):
            u = (t - 0.2) / max(dur - 0.6, 1) - lag * 0.25
            if u < -0.1 or u > 1.1:
                continue
            x, y = pos(u)
            spr = rd[(int(t * 12) + j) % 4]
            h, w = spr[1].shape[:2]
            if j % 2 == 0:
                d = dst[int(t * 8 + j) % 6]
                blend(world, d, x + w * 0.3, y + H * dy - d[1].shape[0] * 0.8, alpha=0.7)
            blend(world, spr, x - w / 2, y + H * dy - h)
        blend(world, front_spr, 0, 0)  # the hill hides them while they pass behind
    sh.actors.append(act)
    sh.cam = [(0, (0.7, 0.55, 1.15)), (1, (0.3, 0.55, 1.15))]
    return sh


def scene_strike(kit, text, dur, seed):
    W, H = kit.W, kit.H
    sh = Shot(W, H, dur)
    sh.bg = base_world(W, H, seed)
    ww = sh.bg.shape[1]
    us = kit.soldiers("us", int(H * 0.24), facing=-1)
    rd = kit.riders("them", int(H * 0.26), -1)
    dst = kit.dust(int(H * 0.12))
    star = kit.get(("star", H), lambda: clash_star(int(H * 0.07)))
    hit = 0.45

    def act(world, t):
        for i in range(6):
            x = ww * (0.18 + 0.06 * i)
            spr = us[i % 3]
            h, w = spr[1].shape[:2]
            blend(world, spr, x - w / 2 + (math.sin(t * 30 + i) * 6 if t > hit else 0), H * 0.82 - h)
        for j in range(3):
            x = ww * (0.95 - min(t, hit) / hit * 0.38) + j * ww * 0.07
            spr = rd[(int(t * 12) + j) % 4]
            h, w = spr[1].shape[:2]
            blend(world, spr, x - w / 2, H * 0.8 - h + j * 8)
        if t > hit:
            k = min(5, int((t - hit) * 5))
            d = dst[k]
            blend(world, d, ww * 0.52 - d[1].shape[1] / 2, H * 0.84 - d[1].shape[0], alpha=0.9)
            s = pop(t, hit, 0.25)
            sp = scaled(star, max(0.01, s))
            blend(world, sp, ww * 0.5 - sp[1].shape[1] / 2, H * 0.6 - sp[1].shape[0] / 2)
    sh.actors.append(act)
    sh.shake = [(hit, hit + 0.6, H * 0.008)]
    sh.sfx.append((hit, "impact", 0.9))
    sh.cam = [(0, (0.55, 0.6, 1.2)), (1, (0.5, 0.6, 1.3))]
    return sh


def scene_chaos(kit, text, dur, seed):
    W, H = kit.W, kit.H
    sh = Shot(W, H, dur)
    sh.focus = (0.5, 0.72, 0.3)  # where the action is, for the closer angle
    sh.angles = True
    sh.bg = base_world(W, H, seed)
    ww = sh.bg.shape[1]
    run_l = kit.soldiers("us", int(H * 0.18), pose="run", facing=-1)
    run_r = kit.soldiers("them", int(H * 0.18), pose="run", facing=1)
    dst = kit.dust(int(H * 0.14))
    rng = random.Random(seed)
    people = [(rng.uniform(0.15, 0.85), rng.choice((-1, 1)), rng.uniform(0.78, 0.9)) for _ in range(12)]

    def act(world, t):
        for k in range(3):
            d = dst[int(t * 4 + k * 2) % 6]
            blend(world, d, ww * (0.25 + 0.25 * k) - d[1].shape[1] / 2, H * 0.82 - d[1].shape[0], alpha=0.85)
        for i, (x0, f, y) in enumerate(people):
            frs = run_r if f > 0 else run_l
            spr = frs[(int(t * 10) + i) % 4]
            x = ww * x0 + f * t * W * 0.12
            h, w = spr[1].shape[:2]
            blend(world, spr, x - w / 2, H * y - h)
    sh.actors.append(act)
    sh.shake = [(0, dur, H * 0.004)]
    sh.cam = [(0, (0.5, 0.6, 1.25)), (1, (0.5, 0.6, 1.05))]
    return sh


def scene_narrator(kit, text, dur, seed, reaction="talking"):
    """Your stickman on plain paper, big, popping up from the bottom."""
    W, H = kit.W, kit.H
    sh = Shot(W, H, dur)
    sh.bg = paper(W, H, seed)
    if kit.narr:
        side = "right" if seed % 2 else "left"
        add_narrator(sh, kit.narr, reaction, side=side)
        mini = mini_scene(kit, text, dur, seed) if reaction == "thinking" else None
        if mini is not None:  # a thought cloud with a small moving picture of what he imagines
            add_thought_scene(sh, kit, mini, side)
        elif reaction == "thinking":  # a thought cloud with a picture of what he imagines
            from .scenery import prop_for, prop_picture
            prop, num = prop_for(text)
            if prop:
                cloud = thought(kit, prop, num)
                cx = W * (0.5 if side == "left" else 0.5) - cloud[1].shape[1] / 2

                def draw(fr, t, cloud=cloud, cx=cx):
                    s_ = pop(t, 0.35, 0.4)
                    if s_ > 0:
                        c = scaled(cloud, s_)
                        blend(fr, c, cx + (cloud[1].shape[1] - c[1].shape[1]) / 2, H * 0.2)
                sh.overlays.append(draw)
    sh.cam = [(0, (0.5, 0.5, 1.0)), (1, (0.5, 0.5, 1.0))]
    return sh


def mini_scene(kit, text, dur, seed):
    """What the narrator imagines, as a small scene: a battle, an army marching, a journey..."""
    low = text.lower()
    beat = beat_of(text)
    if re.search(r"\b(battle|battles|fight|war|attack|fought)\b", low) and beat not in ("flank", "retreat", "archers"):
        return scene_strike(kit, text, dur, seed)
    fn = {"strike": scene_strike, "flank": scene_flank, "retreat": scene_retreat, "chaos": scene_chaos,
          "faceoff": scene_faceoff, "against": scene_against, "join": scene_join}.get(beat)
    return _one(fn, kit, text, dur, seed) if fn else None


def add_thought_scene(sh: Shot, kit, mini: Shot, side: str):
    """A big thought cloud over the narrator with a moving scene playing inside it."""
    W, H = kit.W, kit.H
    cw, ch = int(W * 0.6), int(H * 0.68)

    def make():
        pen = Pen(cw, ch, width=4, seed=6)
        pts = []
        for a in np.linspace(0, 2 * math.pi, 13, endpoint=False):
            for b in np.linspace(-0.22, 0.22, 4):
                r = 1 + 0.07 * math.cos(b * math.pi / 0.44)
                pts.append((cw / 2 + math.cos(a + b) * cw * 0.47 * r, ch * 0.44 + math.sin(a + b) * ch * 0.4 * r))
        pen.shape(pts, fill=(255, 255, 255, 255))
        for x, y, r in ((0.2 if side == "left" else 0.8, 0.9, 0.035), (0.13 if side == "left" else 0.87, 0.98, 0.022)):
            pen.circle(cw * x, ch * y, ch * r, fill=(255, 255, 255, 255))
        cloud = _rgba(pen.done())
        mask = np.zeros((ch, cw), np.float32)
        cv2.ellipse(mask, (cw // 2, int(ch * 0.44)), (int(cw * 0.42), int(ch * 0.35)), 0, 0, 360, 1.0, -1)
        mask = cv2.GaussianBlur(mask, (31, 31), 0)[..., None]
        return cloud, mask
    cloud, mask = kit.get(("tcloud", side), make)
    x0 = W * (0.34 if side == "left" else 0.06)
    y0 = H * 0.02
    iw, ih = int(cw * 0.86), int(ch * 0.72)

    def draw(fr, t):
        s_ = pop(t, 0.3, 0.35)
        if s_ <= 0:
            return
        c = scaled(cloud, s_)
        ox = x0 + (cw - c[1].shape[1]) / 2
        oy = y0 + (ch - c[1].shape[0]) / 2
        blend(fr, c, ox, oy)
        if s_ == 1.0:
            sub_ = cv2.resize(mini.frame(max(0.0, t - 0.3)), (iw, ih), interpolation=cv2.INTER_AREA)
            m = cv2.resize(mask, (cw, ch))[int(ch * 0.44) - ih // 2:int(ch * 0.44) - ih // 2 + ih,
                                            (cw - iw) // 2:(cw - iw) // 2 + iw][..., None]
            blend(fr, (sub_, m), x0 + (cw - iw) / 2, y0 + ch * 0.44 - ih / 2)
    sh.overlays.append(draw)


def scene_plain(kit, text, dur, seed):
    """Nothing to act out: the place, quiet, and the key words carry it."""
    W, H = kit.W, kit.H
    sh = Shot(W, H, dur)
    sh.bg = base_world(W, H, seed)
    people = kit.soldiers("plain", int(H * 0.18), facing=1, carry="")
    ww = sh.bg.shape[1]

    def act(world, t):
        for i in range(3):
            spr = people[i]
            h, w = spr[1].shape[:2]
            blend(world, spr, ww * (0.4 + 0.08 * i) - w / 2, H * 0.8 - h)
    sh.actors.append(act)
    sh.cam = [(0, (0.45, 0.55, 1.1)), (1, (0.55, 0.55, 1.2))]
    return sh




# ======================================================================= more things to draw
def thought(kit, prop: str, num: str = ""):
    """A thought cloud with a doodled picture inside."""
    def make():
        from .scenery import prop_picture
        H = kit.H
        w, h = int(H * 0.62), int(H * 0.5)
        pen = Pen(w, h, width=3.5, seed=6)
        pts = []
        for k, a in enumerate(np.linspace(0, 2 * math.pi, 11, endpoint=False)):
            for b in np.linspace(-0.3, 0.3, 4):
                r = 1 + 0.08 * math.cos(b * math.pi / 0.6)
                pts.append((w / 2 + math.cos(a + b) * w * 0.42 * r, h * 0.42 + math.sin(a + b) * h * 0.33 * r))
        pen.shape(pts, fill=(255, 255, 255, 255))
        for k, (x, y, r) in enumerate(((0.3, 0.84, 0.045), (0.22, 0.95, 0.028))):
            pen.circle(w * x, h * y, h * r, fill=(255, 255, 255, 255))
        im = pen.done()
        pic = Image.open(prop_picture(prop, int(h * 0.48), kit.cache, num,
                                      str(Path(kit.fonts) / "PatrickHand-Regular.ttf"))).convert("RGBA")
        im.alpha_composite(pic, (int(w / 2 - pic.width / 2), int(h * 0.42 - pic.height / 2)))
        return _rgba(im)
    return kit.get(("thought", prop, num), make)


def tag(kit, text: str):
    """A handwritten red name tag with an arrow pointing down at someone."""
    def make():
        H = kit.H
        f = ImageFont.truetype(str(Path(kit.fonts) / "PatrickHand-Regular.ttf"), int(H * 0.055))
        d = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
        tw = int(d.textlength(text, font=f))
        w, h = tw + 40, int(H * 0.16)
        pen = Pen(w, h, width=3.5, seed=5)
        pen.line([(w / 2, h * 0.5), (w / 2 + 6, h * 0.93)], colour=RED, width=4)
        pen.line([(w / 2 - 12, h * 0.8), (w / 2 + 6, h * 0.95), (w / 2 + 18, h * 0.78)], colour=RED, width=4)
        im = pen.done()
        ImageDraw.Draw(im).text((w / 2, h * 0.22), text, font=f, anchor="mm", fill=RED + (255,),
                                stroke_width=4, stroke_fill=(255, 255, 255, 255))
        return _rgba(im)
    return kit.get(("tag", text), make)


def sweat(kit, r):
    def make():
        pen = Pen(r * 2, r * 3, width=2.5, seed=3)
        pen.shape([(r, 2), (r * 1.8, r * 1.9), (r, r * 2.8), (r * 0.2, r * 1.9)], fill=(150, 200, 235, 255))
        return _rgba(pen.done())
    return kit.get(("sweat", r), make)


def bubble(kit, text: str):
    """A speech bubble with handwritten words."""
    def make():
        H = kit.H
        f = ImageFont.truetype(str(Path(kit.fonts) / "PatrickHand-Regular.ttf"), int(H * 0.06))
        d = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
        tw = int(d.textlength(text, font=f))
        w, h = tw + 70, int(H * 0.2)
        pen = Pen(w, h, width=3.5, seed=9)
        pts = [(w / 2 + math.cos(a) * (w / 2 - 8), h * 0.4 + math.sin(a) * h * 0.36) for a in np.linspace(0, 2 * math.pi, 30)]
        pen.shape(pts, fill=(255, 255, 255, 255))
        pen.shape([(w * 0.3, h * 0.66), (w * 0.22, h * 0.98), (w * 0.42, h * 0.7)], fill=(255, 255, 255, 255))
        im = pen.done()
        ImageDraw.Draw(im).text((w / 2, h * 0.4), text, font=f, anchor="mm", fill=INK + (255,))
        return _rgba(im)
    return kit.get(("bubble", text), make)


def stamp(kit, text: str):
    def make():
        H = kit.H
        f = ImageFont.truetype(str(Path(kit.fonts) / TITLE_FONT), int(H * 0.12))
        d = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
        tw = int(d.textlength(text, font=f))
        w, h = tw + 80, int(H * 0.22)
        pen = Pen(w, h, width=7, seed=4)
        pen.line([(14, 14), (w - 14, 14), (w - 14, h - 14), (14, h - 14)], colour=RED, width=7, closed=True)
        im = pen.done()
        ImageDraw.Draw(im).text((w / 2, h / 2), text, font=f, anchor="mm", fill=RED + (255,))
        return _rgba(im.rotate(-12, expand=True, resample=Image.BICUBIC))
    return kit.get(("stamp", text), make)


def game_card(kit, name: str):
    """A doodled video-game character card: the hero on a horse, LVL 99, stat bars (drawn empty;
    the bars fill on screen)."""
    def make():
        W, H = kit.W, kit.H
        w, h = int(W * 0.4), int(H * 0.66)
        pen = Pen(w, h, width=4, seed=12)
        pen.shape([(8, 8), (w - 8, 8), (w - 8, h - 8), (8, h - 8)], fill=(250, 248, 240, 255))
        pen.shape([(24, 24), (w - 24, 24), (w - 24, h * 0.5), (24, h * 0.5)], fill=(232, 224, 205, 255), width=3)
        for k, lab in enumerate(("STRENGTH", "SPEED", "STRATEGY")):
            y = h * (0.62 + 0.11 * k)
            pen.line([(w * 0.42, y), (w * 0.9, y), (w * 0.9, y + h * 0.05), (w * 0.42, y + h * 0.05)], width=3, closed=True)
        im = pen.done()
        d = ImageDraw.Draw(im)
        f = ImageFont.truetype(str(Path(kit.fonts) / "PatrickHand-Regular.ttf"), int(h * 0.055))
        fb = ImageFont.truetype(str(Path(kit.fonts) / TITLE_FONT), int(h * 0.07))
        for k, lab in enumerate(("STRENGTH", "SPEED", "STRATEGY")):
            d.text((w * 0.08, h * (0.62 + 0.11 * k) + h * 0.025), lab, font=f, anchor="lm", fill=INK + (255,))
        d.text((w * 0.92, h * 0.09), "LVL 99", font=fb, anchor="rm", fill=RED + (255,))
        im = _rgba(im)
        r = rider(int(h * 0.36), "plain", 1, 1)
        blend(im[0], r, w / 2 - r[1].shape[1] / 2, h * 0.47 - r[1].shape[0])
        im[1][:] = np.maximum(im[1], r[1].mean() * 0)  # keep the card's own alpha
        return im
    return kit.get(("game", name), make)


def history_book(kit):
    def make():
        W, H = kit.W, kit.H
        w, h = int(W * 0.5), int(H * 0.42)
        pen = Pen(w, h, width=4, seed=21)
        pen.shape([(w * 0.5, h * 0.25), (w * 0.05, h * 0.12), (w * 0.03, h * 0.85), (w * 0.5, h * 0.98)],
                  fill=(250, 246, 232, 255))
        pen.shape([(w * 0.5, h * 0.25), (w * 0.95, h * 0.12), (w * 0.97, h * 0.85), (w * 0.5, h * 0.98)],
                  fill=(250, 246, 232, 255))
        for k in range(6):
            y = h * (0.3 + k * 0.09)
            pen.line([(w * 0.1, y - h * 0.03), (w * 0.43, y + h * 0.02)], width=2, colour=(140, 130, 120))
            pen.line([(w * 0.57, y + h * 0.02), (w * 0.9, y - h * 0.03)], width=2, colour=(140, 130, 120))
        return _rgba(pen.done())
    return kit.get(("book",), make)


def sparkle(kit, r):
    def make():
        pen = Pen(r * 2, r * 2, width=3, seed=8)
        pts = [(r + math.cos(a) * (r * 0.95 if k % 2 == 0 else r * 0.25), r + math.sin(a) * (r * 0.95 if k % 2 == 0 else r * 0.25))
               for k, a in enumerate(np.linspace(0, 2 * math.pi, 8, endpoint=False))]
        pen.shape(pts, fill=(255, 214, 90, 255))
        return _rgba(pen.done())
    return kit.get(("sparkle", r), make)


def hero(kit, team=None, h=None, facing=-1, k=0):
    """The person the story is about, on his horse (faceless)."""
    team = team or kit.side
    return kit.riders(team, h or int(kit.H * 0.26), facing)[k % 4]


def scene_fear(kit, text, dur, seed):
    """Soldiers hear his name: they shake and sweat, one drops everything and runs."""
    W, H = kit.W, kit.H
    sh = Shot(W, H, dur)
    sh.bg = base_world(W, H, seed)
    ww = sh.bg.shape[1]
    stand = kit.soldiers("plain", int(H * 0.27), facing=1)
    run = kit.soldiers("plain", int(H * 0.27), pose="run", facing=-1, carry="")
    drop = sweat(kit, int(H * 0.018))
    bub = bubble(kit, f"...{kit.subject}?!" if kit.subject else "...him?!")
    xs = [ww * (0.3 + 0.1 * i) for i in range(5)]
    flee = dur * 0.62

    def act(world, t):
        for i, x in enumerate(xs):
            if i == 3 and t > flee:
                spr = run[int(t * 12) % 4]
                x = x - (t - flee) * W * 0.6
            else:
                spr = stand[i % 3]
                x = x + (math.sin(t * 40 + i) * 3 if t > 0.5 else 0)  # shaking
            h, w = spr[1].shape[:2]
            y = H * 0.88 - h
            blend(world, spr, x - w / 2, y)
            if t > 0.8 + i * 0.15 and not (i == 3 and t > flee):  # sweat drops
                fall = ((t * 1.3 + i * 0.3) % 1.0)
                blend(world, drop, x + w * 0.18, y + h * 0.05 + fall * h * 0.12, alpha=1 - fall)
        if t > 0.3:
            s = pop(t, 0.3)
            b = scaled(bub, s)
            blend(world, b, xs[1] - b[1].shape[1] * 0.25, H * 0.88 - int(H * 0.27) - b[1].shape[0] * 0.95)
    sh.actors.append(act)
    sh.cam = [(0, (0.55, 0.62, 1.25)), (1, (0.55, 0.62, 1.4))]
    return sh


def scene_name(kit, text, dur, seed):
    """'His name was ...': the hero rides in and his name is written big, in English and Arabic."""
    W, H = kit.W, kit.H
    sh = Shot(W, H, dur)
    sh.bg = base_world(W, H, seed, mount=True)
    ww = sh.bg.shape[1]
    name = full_name(text, kit.subject) or kit.subject
    big = kit.get(("name", name), lambda: title_sprite(name.upper(), H, kit.fonts, colour=NAVY, size=0.11))
    ar = ARABIC_NAMES.get(name.lower()) or ARABIC_NAMES.get(kit.subject.lower(), "")
    arab = None
    if ar and (Path(kit.fonts) / "AmiriArabic-Regular.ttf").exists():
        def mk():
            f = ImageFont.truetype(str(Path(kit.fonts) / "AmiriArabic-Regular.ttf"), int(H * 0.09))
            im = Image.new("RGBA", (int(W * 0.6), int(H * 0.16)), (0, 0, 0, 0))
            try:
                ImageDraw.Draw(im).text((im.width / 2, im.height / 2), ar, font=f, anchor="mm", fill=RED + (255,),
                                        direction="rtl", features=["-kern"], stroke_width=3, stroke_fill=(255, 255, 255, 255))
            except Exception:  # no text-shaping library: leave the Arabic out
                return None
            return _rgba(im)
        arab = kit.get(("ar", ar), mk)
    stop = min(1.4, dur * 0.4)

    def act(world, t):
        u = min(1.0, t / stop)
        x = ww * (1.0 - 0.45 * (1 - (1 - u) ** 3))
        spr = hero(kit, h=int(H * 0.34), k=int(t * 12) if u < 1 else 1)
        h, w = spr[1].shape[:2]
        blend(world, spr, x - w / 2, H * 0.9 - h)
    sh.actors.append(act)

    def words(fr, t):
        s = pop(t, stop * 0.6)
        if s > 0:
            b = scaled(big, s)
            blend(fr, b, W / 2 - b[1].shape[1] / 2, H * 0.12 - b[1].shape[0] / 2)
        if arab and t > stop:
            a = min(1.0, (t - stop) / 0.4)
            blend(fr, arab, W / 2 - arab[1].shape[1] / 2, H * 0.21, alpha=a)
    sh.overlays.append(words)
    sh.cam = [(0, (0.6, 0.6, 1.1)), (1, (0.55, 0.62, 1.2))]
    return sh


def scene_history(kit, text, dur, seed):
    """'One of the most famous ... in history': a history book opens, the hero rides onto its page."""
    W, H = kit.W, kit.H
    sh = Shot(W, H, dur)
    sh.bg = paper(W, H, seed)
    book = history_book(kit)
    spk = sparkle(kit, int(H * 0.04))
    rng = random.Random(seed)
    sparks = [(rng.uniform(0.25, 0.75), rng.uniform(0.25, 0.6), rng.uniform(0, 2)) for _ in range(7)]

    def act(world, t):
        bw = book[1].shape[1]
        blend(world, book, W / 2 - bw / 2, H * 0.52)
        spr = hero(kit, h=int(H * 0.3), k=1)
        s = pop(t, 0.3, 0.4)
        if s > 0:
            sp = scaled(spr, s)
            blend(world, sp, W / 2 - sp[1].shape[1] / 2, H * 0.7 - sp[1].shape[0])
        for x, y, ph in sparks:
            a = 0.5 + 0.5 * math.sin(t * 4 + ph * 3)
            if t > 0.6:
                blend(world, spk, W * x, H * y, alpha=a)
    sh.actors.append(act)
    sh.cam = [(0, (0.5, 0.55, 1.0)), (1, (0.5, 0.55, 1.12))]
    return sh


def scene_against(kit, text, dur, seed):
    """Two armies face each other, 'VS' between them, and a tag marks the hero on the other side."""
    W, H = kit.W, kit.H
    sh = Shot(W, H, dur)
    sh.bg = base_world(W, H, seed)
    ww = sh.bg.shape[1]
    left = kit.soldiers("us", int(H * 0.25), facing=1)
    right = kit.soldiers("them", int(H * 0.25), facing=-1)
    vs = kit.get(("vs",), lambda: title_sprite("VS", H, kit.fonts, colour=RED, size=0.14))
    t1 = tag(kit, kit.subject or "him")
    split = "opposite" in text.lower() or "other side" in text.lower()
    dash = None
    if split:
        pen = Pen(8, H, width=4, seed=2)
        for y in range(0, H, 40):
            pen.line([(4, y), (4, y + 22)], colour=RED, width=4, wobble=0.2)
        dash = _rgba(pen.done())

    def act(world, t):
        army_line(world, left, ww * 0.06, ww * 0.34, H * 0.88, 5, 1, t)
        army_line(world, right, ww * 0.7, ww * 0.94, H * 0.88, 4, -1, t)
        ours = kit.side == "us"  # after he joined the Muslims he leads them against the others
        spr = hero(kit, kit.side, int(H * 0.3), 1 if ours else -1, 1)
        h, w = spr[1].shape[:2]
        hx = ww * (0.38 if ours else 0.62)
        blend(world, spr, hx - w / 2, H * 0.9 - h)
        if t > 0.5:
            b = scaled(t1, pop(t, 0.5))
            blend(world, b, hx - b[1].shape[1] / 2 - w * 0.05, H * 0.9 - h - b[1].shape[0] * 0.95)
        if dash is not None and t > 0.2:
            blend(world, dash, ww * 0.5, 0, alpha=min(1.0, (t - 0.2) / 0.3))
        elif t > 0.35:
            v = scaled(vs, pop(t, 0.35))
            blend(world, v, ww * 0.48 - v[1].shape[1] / 2, H * 0.62 - v[1].shape[0] / 2)
    sh.actors.append(act)
    sh.cam = [(0, (0.5, 0.6, 1.0)), (1, (0.58, 0.6, 1.12))]
    return sh


def scene_join(kit, text, dur, seed):
    """He changes sides: rides from the other army across the line to the Muslims' side."""
    W, H = kit.W, kit.H
    sh = Shot(W, H, dur)
    sh.bg = base_world(W, H, seed)
    ww = sh.bg.shape[1]
    left = kit.soldiers("us", int(H * 0.25), facing=1)
    right = kit.soldiers("them", int(H * 0.25), facing=-1)
    cheer = kit.soldiers("us", int(H * 0.25), pose="cheer")
    spk = sparkle(kit, int(H * 0.045))
    pen = Pen(8, H, width=4, seed=2)
    for y in range(0, H, 40):
        pen.line([(4, y), (4, y + 22)], colour=RED, width=4, wobble=0.2)
    dash = _rgba(pen.done())
    go, arrive = 0.4, min(dur * 0.65, 2.2)
    t1 = tag(kit, kit.subject or "him")

    def act(world, t):
        crossed = t > (go + arrive) / 2
        for i in range(5):
            spr = cheer[(int(t * 4) + i) % 3] if t > go + arrive else left[i % 3]
            h, w = spr[1].shape[:2]
            blend(world, spr, ww * (0.06 + 0.06 * i) - w / 2, H * 0.88 - h)
        army_line(world, right, ww * 0.72, ww * 0.95, H * 0.88, 4, -1, t)
        blend(world, dash, ww * 0.5, 0)
        u = min(1.0, max(0.0, (t - go) / (arrive - go)))
        x = ww * (0.64 - 0.28 * (1 - (1 - u) ** 2))
        spr = kit.riders("us" if crossed else "them", int(H * 0.3), -1)[int(t * 12) % 4 if 0 < u < 1 else 1]
        h, w = spr[1].shape[:2]
        blend(world, spr, x - w / 2, H * 0.9 - h)
        b = scaled(t1, 1.0)
        blend(world, b, x - b[1].shape[1] / 2 - w * 0.05, H * 0.9 - h - b[1].shape[0] * 0.95)
        if crossed:
            for k in range(3):
                a = 0.5 + 0.5 * math.sin(t * 6 + k * 2)
                blend(world, spk, x - w * 0.4 + k * w * 0.35, H * 0.9 - h - spk[1].shape[0] * (1.6 + k % 2 * 0.4), alpha=a)
    sh.actors.append(act)
    sh.sfx.append(((go + arrive) / 2, "ding", 0.6))
    sh.cam = [(0, (0.55, 0.6, 1.1)), (1, (0.42, 0.62, 1.2))]
    return sh


def scene_soldier(kit, text, dur, seed):
    """A row of ordinary soldiers, all the same - and the hero rides out in front of them."""
    W, H = kit.W, kit.H
    sh = Shot(W, H, dur)
    sh.bg = base_world(W, H, seed)
    ww = sh.bg.shape[1]
    row = kit.soldiers("them" if kit.side == "them" else "us", int(H * 0.22), facing=1)
    spk = sparkle(kit, int(H * 0.035))
    out_at = dur * 0.35

    def act(world, t):
        for i in range(9):
            spr = row[i % 3]
            h, w = spr[1].shape[:2]
            blend(world, spr, ww * (0.08 + 0.1 * i) - w / 2, H * 0.78 - h)
        u = min(1.0, max(0.0, (t - out_at) / 0.6))
        spr = hero(kit, h=int(H * 0.34), facing=1, k=int(t * 12) if u < 1 else 1)
        h, w = spr[1].shape[:2]
        x = ww * (-0.1 + 0.6 * (1 - (1 - u) ** 3))
        blend(world, spr, x - w / 2, H * 0.95 - h)
        if u >= 1:
            for k in range(3):
                a = 0.5 + 0.5 * math.sin(t * 5 + k * 2)
                blend(world, spk, x - w * 0.4 + k * w * 0.35, H * 0.95 - h - spk[1].shape[0] * (1 + k % 2 * 0.5), alpha=a)
    sh.actors.append(act)
    sh.cam = [(0, (0.45, 0.6, 1.1)), (1, (0.48, 0.65, 1.25))]
    return sh


def scene_narrator_with(kit, text, dur, seed, reaction, thing: str):
    """Your stickman on one side, and a picture of what he talks about on the other."""
    W, H = kit.W, kit.H
    sh = Shot(W, H, dur)
    sh.bg = paper(W, H, seed)
    if kit.narr:
        add_narrator(sh, kit.narr, reaction, side="left")
    if thing == "game":
        card = game_card(kit, kit.subject)
        cw, chh = card[1].shape[1], card[1].shape[0]
        cx, cy = W * 0.66 - cw / 2, H * 0.2

        def draw(fr, t):
            s = pop(t, 0.15, 0.3)
            if s <= 0:
                return
            c = scaled(card, s)
            blend(fr, c, W * 0.66 - c[1].shape[1] / 2, cy + (chh - c[1].shape[0]) / 2)
            if s == 1.0:  # stat bars fill up
                for k, full in enumerate((0.95, 0.9, 1.0)):
                    f = min(1.0, max(0.0, (t - 0.45 - k * 0.15) / 0.5)) * full
                    x0, y0 = int(cx + cw * 0.42) + 3, int(cy + chh * (0.62 + 0.11 * k)) + 3
                    x1, y1 = x0 + int((cw * 0.48 - 6) * f), y0 + int(chh * 0.05) - 6
                    if x1 > x0:
                        fr[y0:y1, x0:x1] = (RED if k == 2 else (90, 150, 90))
        sh.overlays.append(draw)
    elif thing == "real":
        st = stamp(kit, "REAL")

        def draw(fr, t):
            if t < 0.35:
                return
            s = 1 + max(0.0, 0.6 - (t - 0.35) * 4)  # slams down from bigger
            c = scaled(st, s)
            blend(fr, c, W * 0.66 - c[1].shape[1] / 2, H * 0.45 - c[1].shape[0] / 2, alpha=min(1.0, (t - 0.35) * 6))
        sh.overlays.append(draw)
        sh.shake = [(0.45, 0.7, H * 0.006)]
        sh.sfx.append((0.4, "stamp", 0.9))
    return sh


def scene_hero(kit, text, dur, seed):
    """The person the story is about, on his horse - riding along, standing with the flag, or
    galloping with dust behind - with his name tag. Used when a line has nothing else to show."""
    W, H = kit.W, kit.H
    sh = Shot(W, H, dur)
    sh.bg = base_world(W, H, seed, wide=1.5)
    ww = sh.bg.shape[1]
    style = seed % 3
    nm = tag(kit, kit.subject) if kit.subject else None
    dst = kit.dust(int(H * 0.08))
    flag = kit.soldiers(kit.side, int(H * 0.3), carry="flag", facing=1)
    army = kit.soldiers(kit.side, int(H * 0.2), pose="walk", facing=1)

    def act(world, t):
        speed = {0: 0.05, 1: 0.0, 2: 0.16}[style]
        x = ww * (0.3 if style != 2 else 0.15) + t * W * speed
        if style == 1:  # standing with his men and the flag
            for i in range(5):
                spr = army[i % 4]
                h, w = spr[1].shape[:2]
                blend(world, spr, ww * (0.42 + 0.07 * i) - w / 2, H * 0.84 - h)
            f = flag[0]
            blend(world, f, ww * 0.38 - f[1].shape[1] / 2, H * 0.86 - f[1].shape[0])
        spr = kit.riders(kit.side, int(H * 0.34), 1)[int(t * (12 if style == 2 else 6)) % 4 if style != 1 else 1]
        h, w = spr[1].shape[:2]
        if style == 2:
            d = dst[int(t * 8) % 6]
            blend(world, d, x - w * 0.8, H * 0.92 - d[1].shape[0] * 0.8, alpha=0.8)
        blend(world, spr, x - w / 2, H * 0.92 - h)
        if nm is not None and t > 0.3:
            b = scaled(nm, pop(t, 0.3))
            blend(world, b, x - b[1].shape[1] / 2, H * 0.92 - h - b[1].shape[0] * 0.95)
    sh.actors.append(act)
    sh.focus = (0.35, 0.7, 0.34)
    sh.cam = [(0, (0.32, 0.62, 1.1)), (1, (0.42 if style != 1 else 0.36, 0.64, 1.25))]
    return sh


def scene_map(kit, text, dur, seed):
    """A battle map seen from above; the red arrow of the move draws itself."""
    from . import scenery
    W, H = kit.W, kit.H
    sh = Shot(W, H, dur)
    sh.keep = True
    v = seed % 3
    png, _ = scenery.battle_map(W, H, kit.cache, v)
    sh.bg = np.ascontiguousarray(np.asarray(Image.open(png).convert("RGB")))
    steps = [_rgba(Image.open(p)) for p in scenery.arrow_steps(W, H, kit.cache, v)]
    grow = min(2.0, dur * 0.6)

    def draw(fr, t):
        k = int(min(len(steps) - 1, max(0.0, (t - 0.3) / grow) * len(steps)))
        if t > 0.3:
            blend(fr, steps[k], 0, 0)
    sh.overlays.append(draw)
    sh.sfx.append((0.3, "marker", 0.7))
    sh.cam = [(0, (0.5, 0.5, 1.0)), (1, (0.45, 0.45, 1.12))]
    return sh


def scene_march(kit, text, dur, seed):
    """An army marches across the land, flags up, dust behind."""
    W, H = kit.W, kit.H
    sh = Shot(W, H, dur)
    sh.bg = base_world(W, H, seed, wide=1.4)
    ww = sh.bg.shape[1]
    team = kit.side
    walk = kit.soldiers(team, int(H * 0.22), pose="walk", facing=1)
    flag = kit.soldiers(team, int(H * 0.25), pose="walk", carry="flag", facing=1)
    rd = kit.riders(team, int(H * 0.26), 1)
    dst = kit.dust(int(H * 0.07))

    def act(world, t):
        for i in range(10):
            x = ww * (0.05 + 0.07 * i) + t * W * 0.09
            frs = flag if i % 4 == 0 else walk
            spr = frs[(int(t * 8) + i) % len(frs)]
            h, w = spr[1].shape[:2]
            blend(world, spr, x - w / 2, H * (0.84 + 0.03 * (i % 2)) - h)
            if i % 3 == 0:
                d = dst[int(t * 6 + i) % 6]
                blend(world, d, x - w - d[1].shape[1] * 0.3, H * 0.88 - d[1].shape[0] * 0.7, alpha=0.5)
        spr = rd[int(t * 10) % 4]
        h, w = spr[1].shape[:2]
        blend(world, spr, ww * 0.78 + t * W * 0.09 - w / 2, H * 0.9 - h)
    sh.actors.append(act)
    sh.focus = (0.55, 0.72, 0.3)
    sh.angles = True
    sh.cam = [(0, (0.35, 0.62, 1.1)), (1, (0.55, 0.62, 1.1))]
    return sh


def scene_journey(kit, text, dur, seed):
    """The hero rides a long way across the desert; the land rolls past, a dotted path behind him."""
    W, H = kit.W, kit.H
    sh = Shot(W, H, dur)
    sh.bg = base_world(W, H, seed, wide=2.2, mount=True)
    ww = sh.bg.shape[1]
    from .scenery import WORDS  # noqa: F401
    to = re.search(r"\b(?:to|towards|toward|reach(?:ed)?)\s+([A-Z][\w'-]+)", text)
    dest = tag(kit, to.group(1)) if to else None

    def act(world, t):
        u = t / max(dur, 0.1)
        x = ww * (0.12 + 0.62 * u)
        spr = kit.riders(kit.side, int(H * 0.3), 1)[int(t * 11) % 4]
        h, w = spr[1].shape[:2]
        for k in range(0, int((x - ww * 0.08) / 40)):  # the dotted path behind him
            cv2.circle(world, (int(ww * 0.08 + k * 40), int(H * 0.9)), 4, RED, -1, cv2.LINE_AA)
        blend(world, spr, x - w / 2, H * 0.9 - h)
        if dest is not None:
            blend(world, dest, ww * 0.86 - dest[1].shape[1] / 2, H * 0.62 - dest[1].shape[0])
    sh.actors.append(act)
    sh.cam = [(0, (0.12, 0.62, 1.15)), (1, (0.72, 0.62, 1.15))]
    return sh


def scene_flag(kit, text, dur, seed):
    """Someone steps forward and raises the flag high; the army behind him cheers."""
    W, H = kit.W, kit.H
    sh = Shot(W, H, dur)
    sh.bg = base_world(W, H, seed)
    ww = sh.bg.shape[1]
    team = kit.side
    cheer = kit.soldiers(team, int(H * 0.2), pose="cheer")
    stand = kit.soldiers(team, int(H * 0.2), facing=1)
    holder = kit.soldiers(team, int(H * 0.34), carry="flag", facing=1)
    spk = sparkle(kit, int(H * 0.04))
    up = 0.5

    def act(world, t):
        for i in range(8):
            spr = (cheer[(int(t * 4) + i) % 3] if t > up + 0.4 else stand[i % 3])
            h, w = spr[1].shape[:2]
            blend(world, spr, ww * (0.12 + 0.1 * i) - w / 2, H * 0.78 - h)
        u = min(1.0, max(0.0, (t - up) / 0.4))
        spr = holder[0]
        h, w = spr[1].shape[:2]
        y = H * 0.97 - h - u * H * 0.06
        blend(world, spr, ww * 0.5 - w / 2, y)
        if u >= 1:
            for k in range(3):
                blend(world, spk, ww * 0.5 + (k - 1) * w * 0.5, y - spk[1].shape[0] * (0.6 + k % 2 * 0.5),
                      alpha=0.5 + 0.5 * math.sin(t * 6 + k))
    sh.actors.append(act)
    sh.sfx.append((up + 0.4, "ding", 0.6))
    sh.cam = [(0, (0.5, 0.62, 1.05)), (1, (0.5, 0.66, 1.3))]
    return sh


def scene_fall(kit, text, dur, seed):
    """Flags fall one after another (leaders lost) - no blood, just the banners going down."""
    W, H = kit.W, kit.H
    sh = Shot(W, H, dur)
    sh.bg = base_world(W, H, seed)
    ww = sh.bg.shape[1]
    m = re.search(r"\b(two|three|four|five)\b", text.lower())
    n = NUMWORD.get(m.group(1), 3) if m else 3
    pole_h = int(H * 0.42)

    def make_flag():
        pen = Pen(int(pole_h * 0.6), pole_h, width=4, seed=3)
        pen.line([(8, pole_h - 4), (8, 6)], width=6)
        pen.shape([(8, 8), (pole_h * 0.55, pole_h * 0.12), (8, pole_h * 0.26)], fill=TEAMS[kit.side][2] + (255,))
        return _rgba(pen.done())
    fl = kit.get(("flagpole", pole_h, kit.side), make_flag)
    gap = min(1.0, (dur - 0.6) / max(n, 1))

    def act(world, t):
        for k in range(n):
            x = ww * (0.5 + (k - (n - 1) / 2) * 0.16)
            fall_t = 0.4 + k * gap
            ang = 0.0 if t < fall_t else min(80.0, (t - fall_t) ** 2 * 400)
            rgb, a = fl
            hh, w = a.shape[:2]
            M = cv2.getRotationMatrix2D((8.0, float(hh)), -ang, 1.0)
            r = cv2.warpAffine(rgb, M, (w + hh, hh), borderValue=(0, 0, 0))
            aa = cv2.warpAffine(a, M, (w + hh, hh), borderValue=0)[..., None]
            blend(world, (r, aa), x - 8, H * 0.86 - hh)
    sh.actors.append(act)
    for k in range(n):
        sh.sfx.append((0.4 + k * gap + 0.25, "impact", 0.5))
    sh.cam = [(0, (0.5, 0.6, 1.1)), (1, (0.5, 0.6, 1.2))]
    return sh


NARRATOR_REACTION = [("?", "thinking"), ("imagine", "thinking"), ("think", "thinking"), ("changed", "shocked"),
                     ("suddenly", "shocked"), ("crazy", "shocked"), ("twist", "shocked"), ("heard that right", "shocked"),
                     ("real", "pointing"), ("where", "pointing"), ("here's", "pointing"), ("subscribe", "pointing")]
STORY = {"strike": scene_strike, "flank": scene_flank, "retreat": scene_retreat, "chaos": scene_chaos,
         "faceoff": scene_faceoff, "fear": scene_fear, "name": scene_name, "history": scene_history,
         "against": scene_against, "soldier": scene_soldier, "join": scene_join, "march": scene_march,
         "journey": scene_journey, "flag": scene_flag, "fall": scene_fall}


def _one(fn, kit, text, dur, seed):
    sh = fn(kit, text, dur, seed)
    return sh[0] if isinstance(sh, tuple) else sh


def shots_for_line(kit, text: str, dur: float, i: int, n: int, seed: int, words: list | None = None,
                   plan: dict | None = None) -> list[Shot]:
    """What one line shows: shots that act it out, quick cut-aways to pictures of what is said,
    and the narrator only when he talks to you. `words` are the spoken words with times from the
    start of the line."""
    words = words or []
    hits = hits_from_plan(plan, words) if plan and plan.get("pictures") else clip_hits(kit, words)
    shots = _story_shots(kit, text, dur, i, n, seed, words, plan, hits)
    return _with_cutaways(kit, shots, hits, seed)


def _with_cutaways(kit, shots: list[Shot], hits: list, seed: int) -> list[Shot]:
    """Long shots get quick cuts to pictures of the words said later in them, so the picture
    changes every second or two, like explainer channels."""
    out, t0 = [], 0.0
    for sh in shots:
        t1 = t0 + sh.dur
        cuts = []
        if sh.dur > 2.8 and not getattr(sh, "keep", False) and not getattr(sh, "clip", False):
            cuts = [h for h in hits if t0 + 1.4 <= h[0] <= t1 - 0.8]
        if cuts:
            sh.dur = cuts[0][0] - t0
            out.append(sh)
            for k, (t, icon, word) in enumerate(cuts):
                end = cuts[k + 1][0] if k + 1 < len(cuts) else t1
                out.append(scene_clip(kit, icon, word, end - t, seed + len(out)))
        elif sh.dur > 3.2 and getattr(sh, "angles", False):
            out += _two_angles(sh, seed + len(out))
        else:
            out.append(sh)
        t0 = t1
    return out


def _two_angles(sh: Shot, seed: int) -> list[Shot]:
    """A long shot is cut in two: the wide view, then a closer look at the same action, carrying on."""
    import copy
    a = sh.dur * 0.55
    b = copy.copy(sh)
    b.dur, b.t_offset = sh.dur - a, a
    fx, fy, fh = getattr(sh, "focus", None) or (sh.cam[-1][1][0], 0.62, 0.3)
    z = min(1.7, max(1.25, 0.62 / fh))  # the subject fills about 60% of the frame height, head included
    b.cam = [(0, (fx, fy, z)), (1, (fx + (0.02 if seed % 2 else -0.02), fy, z * 1.05))]
    b.overlays = []  # the words already popped in the wide shot
    b.sfx = [(a, "swish", 0.25)] + [e for e in sh.sfx if e[0] >= a]
    sh.dur = a
    return [sh, b]


def _clip_run(kit, text, dur, seed, hits, titles, start=0.0) -> list[Shot]:
    """From `start` to the end of the line: a cut to a picture at each word that has one."""
    hits = [h for h in hits if h[0] >= start - 0.2]
    out = []
    if not hits:
        if titles and dur - start > 1.2:
            out.append(scene_word(kit, titles[0], min(2.2, dur - start), seed))
            start += out[-1].dur
        if dur - start > 0.4:
            sh = scene_hero(kit, text, dur - start, seed + 1)
            add_titles(sh, titles[1:2] if out else titles[:1], kit.fonts)
            out.append(sh)
        return out
    if hits[0][0] - start > 1.1:  # something before the first picture
        first = scene_word(kit, titles[0], hits[0][0] - start, seed) if titles else \
            scene_hero(kit, text, hits[0][0] - start, seed)
        out.append(first)
    else:
        hits[0] = (start, hits[0][1], hits[0][2])
    for k, (t, icon, word) in enumerate(hits):
        end = hits[k + 1][0] if k + 1 < len(hits) else dur
        out.append(scene_clip(kit, icon, word, end - t, seed + k))
    return out


def _story_shots(kit, text: str, dur: float, i: int, n: int, seed: int, words: list, plan: dict | None,
                 hits: list) -> list[Shot]:
    from .stickman import auto_card
    low = text.lower()
    if re.search(r"\b(embraced islam|became (a )?muslim|accepted islam|converted)\b", low):
        kit.side = "us"
    beat = beat_of(text)
    if beat == "against" and re.search(r"\b(to becoming|to being|would now|later became|then became)\b", low):
        beat = "join"  # from one side to the other
    titles = titles_for(text)
    if plan:  # the AI director's choice wins where it made one
        if plan.get("scene"):
            beat = "" if plan["scene"] in ("pictures", "narrator") else plan["scene"]
        if plan.get("titles"):
            titles = plan["titles"]
    reaction = next((r for w, r in NARRATOR_REACTION if w in low), "talking")
    quote, ref = auto_card(text)
    if quote:  # a quote or a reference: on its own card
        sh = scene_card(kit, text, dur, seed, quote, ref)
        return [sh]
    shots = []
    if beat in ("game", "real") and kit.narr:  # the narrator shows you something
        sh = scene_narrator_with(kit, text, dur, seed, reaction if beat == "game" else "pointing", beat)
        sh.keep = True
        if beat == "game":
            add_titles(sh, titles[:1], kit.fonts)
        return [sh]
    narr = (is_narrator(text, i, n) or (plan or {}).get("scene") == "narrator") and kit.narr
    if narr:
        # the narrator opens the line; then the story, or quick pictures of what he says
        if beat:
            nd = dur if dur < 3.0 else min(2.4, dur * 0.4)
        else:
            later = [h for h in hits if h[0] >= 1.2]
            nd = later[0][0] if later else dur
        ns = scene_narrator(kit, text, nd, seed, reaction)
        add_titles(ns, [] if (beat or nd < dur) else titles[:1], kit.fonts)
        ns.keep = True
        shots.append(ns)
        if dur - nd < 0.5:
            return shots
        if not beat:
            return shots + _clip_run(kit, text, dur, seed + 1, hits, titles, start=nd)
        dur -= nd
    elif not beat:
        return _clip_run(kit, text, dur, seed, hits, titles)
    fn = STORY.get(beat)
    n_seen = kit.seen.get(beat, 0)
    kit.seen[beat] = n_seen + 1
    if beat == "faceoff":  # armies again? march them, or show the map, every other time
        fn = [scene_faceoff, scene_march, scene_faceoff, scene_map][n_seen % 4]
    elif beat == "march" and n_seen % 2:
        fn = scene_hero
    if beat == "retreat" and "archers" in low and dur > 4:  # they retreat... and the archers leave the hill
        a = scene_retreat(kit, text, dur * 0.5, seed)
        b = scene_archers(kit, text, dur * 0.5, seed + 1, leave=True)
        add_titles(a, titles[:1], kit.fonts)
        add_titles(b, titles[1:2], kit.fonts)
        return shots + [a, b]
    if beat == "flank" and any(w in low for w in ("guarded", "position", "unprotected")) and dur > 4:
        a = scene_archers(kit, text, dur * 0.4, seed, empty=True)
        b = scene_flank(kit, text, dur * 0.6, seed + 1)
        add_titles(a, ["UNGUARDED"], kit.fonts)
        add_titles(b, [t for t in titles if t != "UNGUARDED"][:1], kit.fonts)
        return shots + [a, b]
    if beat == "name" and dur > 5:  # the name, then why he matters
        a = scene_name(kit, text, dur * 0.5, seed)
        b = scene_history(kit, text, dur * 0.5, seed + 1)
        add_titles(b, [t for t in titles if "HISTORY" in t or "COMMANDER" in t][:1] or titles[:1], kit.fonts)
        return shots + [a, b]
    if beat == "archers":
        leave = any(w in low for w in ("believed", "left", "leave", "over", "abandon", "came down"))
        sh = scene_archers(kit, text, dur, seed, leave=leave)
    elif fn:
        sh = _one(fn, kit, text, dur, seed)
    else:  # nothing to act out: pictures of what is said
        return shots + _clip_run(kit, text, dur, seed, hits, titles)
    if beat == "name":
        return shots + [sh]
    # long lines: a second angle on the same thing
    if dur > 6.5 and beat in ("faceoff", "retreat", "chaos", "fear") and not getattr(sh, "keep", False):
        sh.dur = dur * 0.55
        sh2 = _one(fn, kit, text, dur - sh.dur, seed + 1)
        add_titles(sh, titles[:1], kit.fonts)
        add_titles(sh2, titles[1:2], kit.fonts)
        return shots + [sh, sh2]
    add_titles(sh, titles, kit.fonts)
    return shots + [sh]


# ======================================================================= clipart cut-aways
# Like explainer channels: every few words, a quick cut to a picture of what is being said
# ("strategist" -> a light bulb, "courage" -> a strong arm). Flat clipart (Fluent Emoji, MIT),
# objects and places only - no faces, no people, no animals.
CLIP_WORDS = {
    "crossed-swords": "battle fight fighting fought war warfare combat clash duel conflict conflicts battlefield wars "
                      "battles fights",
    "dagger": "sword blade swords",
    "military-helmet": "army armies soldier soldiers troops",
    "bow-and-arrow": "archer archers arrow arrows bow",
    "trophy": "victory victories win won winning victorious undefeated champion success successful",
    "crown": "king kings emperor empire empires kingdom kingdoms caliph caliphate leader leadership ruler rule royal "
             "commander commanders command",
    "scroll": "history historical story recorded record account accounts document letter treaty agreement written",
    "books": "book books knowledge learn learned scholars",
    "hourglass-not-done": "time years later eventually period passed waiting wait months",
    "light-bulb": "idea ideas realize realized noticed opportunity smart clever strategy strategist plan genius "
                  "understand understood",
    "brain": "brain mind intelligence intelligent think thinking awareness",
    "flexed-biceps": "strong strength courage brave bravery power powerful mighty tough",
    "money-bag": "wealth wealthy rich money gold riches spoils booty",
    "gem-stone": "treasure precious valuable jewel",
    "houses": "city cities town towns village",
    "house-with-garden": "home house family families respected",
    "camping": "tribe tribes clan camp tents",
    "desert": "desert arabia sand arabian",
    "mountain": "mountain mountains",
    "crescent-moon": "night nights moon",
    "mosque": "islam mosque prayer pray prayed madinah medina",
    "kaaba": "makkah mecca kaaba",
    "star-and-crescent": "muslim muslims faith ummah",
    "red-heart": "heart love loved emotional kindness",
    "anger-symbol": "angry anger furious rage",
    "collision": "attack attacked struck hit crash strike impact",
    "fire": "fire burn burned burning fierce",
    "shield": "protect protected protection defense defence defend guard guarded",
    "world-map": "map position positions route territory territories land lands region",
    "footprints": "journey travel travelled traveled walked march marched steps path",
    "key": "key secret secrets",
    "chains": "prisoner prisoners captive chained trapped",
    "balance-scale": "justice fair fairness judge",
    "headstone": "death died dies killed martyred grave buried",
    "candle": "hope light",
    "hundred-points": "hundred",
    "envelope": "message messages wrote news",
    "water-wave": "river rivers sea water flood",
    "sun": "sun day morning",
    "glowing-star": "famous legend legendary star greatest best",
    "speech-balloon": "said says talk spoke speech name reputation",
    "sweat-droplets": "scared afraid fear nervous terrified",
    "handshake": "peace alliance allies joined join together unity",
    "stopwatch": "fast quick quickly speed",
    "warning": "danger dangerous threat",
    "cross-mark": "wrong mistake failed lost defeat",
    "check-mark-button": "right correct true real",
    "sunrise-over-mountains": "beginning began start started",
    "classical-building": "government power state",
    "palm-tree": "oasis",
}
_WORD_TO_CLIP = {w: icon for icon, ws in CLIP_WORDS.items() for w in ws.split()}
COMMON = set("""that this with from have were they them their there then than when what which would could
should about into over after before because while where those these some such very much more most just only even also
still being been make made like time years year people thing things something everything nothing going went come came
take took give gave know knew said says think thought same other another many each every first last next back well
really right left good great long little high part life live lives world point place number show shown called become
became start started turn turned look looked need needed keep kept hold held find found mean meant moment moments
already later around against during again since toward towards until within without among both either never always
often sometimes enough whole away along across""".split())
NO_MATCH = re.compile(r"(cricket|growing|place-medal|knot|button|japanese|carousel|kimono|page-|repeat|plunger|-arrow|arrow-|keycap|mahjong|"
                      r"sari|bikini|lipstick|clown|circus|roller|ferris|slot|pinata|merry|teddy|toilet|drop-of-blood)")
HOLDABLE = {"trophy", "crown", "money-bag", "gem-stone", "key", "scroll", "light-bulb", "red-heart", "glowing-star",
            "books", "dagger", "shield", "hundred-points", "envelope", "hourglass-not-done", "star-and-crescent"}


def _lemmas(w: str) -> list[str]:
    w = re.sub(r"['’]s$", "", w.lower().strip(".,!?;:\"“”()—-"))
    out = [w]
    for suf in ("ies", "es", "s", "ed", "ing", "ly"):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            out.append(w[: -len(suf)] + ("y" if suf == "ies" else ""))
    return out


class Clipart:
    """The clipart pictures in assets/clipart.zip, loaded when first used."""

    def __init__(self, path: Path):
        import zipfile
        self.zip = zipfile.ZipFile(path) if Path(path).exists() else None
        self.names = {Path(n).stem for n in self.zip.namelist() if n.endswith(".png")} if self.zip else set()
        self._c: dict = {}
        # keywords for each picture (from emoji names and tags): word -> [(score, picture)]
        self.words: dict[str, list] = {}
        if self.zip and "index.json" in self.zip.namelist():
            import json
            for name, info in json.loads(self.zip.read("index.json")).items():
                if name not in self.names:
                    continue
                for w in re.findall(r"[a-z]+", info.get("label", "").lower()):
                    self.words.setdefault(w, []).append((3, name))
                for tg in info.get("tags", []):
                    for w in re.findall(r"[a-z]+", tg.lower()):
                        self.words.setdefault(w, []).append((1, name))

    def sprite(self, name: str, size: int):
        key = (name, size)
        if key not in self._c:
            import io
            im = Image.open(io.BytesIO(self.zip.read(f"{name}.png"))).convert("RGBA")
            im = im.resize((size, int(im.height * size / im.width)), Image.LANCZOS)
            self._c[key] = _rgba(im)
        return self._c[key]

    def match(self, word: str) -> str:
        if not self.zip:
            return ""
        for l in _lemmas(word):
            icon = _WORD_TO_CLIP.get(l)
            if icon and icon in self.names:
                return icon
        for l in _lemmas(word):  # a picture named just that ("castle", "tent", "candle")
            if len(l) >= 4 and l in self.names:
                return l
        for l in _lemmas(word):  # a picture whose name or tags have the word
            if len(l) < 4 or l in COMMON:
                continue
            cands = [c for c in self.words.get(l, []) if not NO_MATCH.search(c[1])]
            # the word must be what the picture is ("coin" for "coins"), not a side word ("sun behind cloud")
            heads = [c[1] for c in cands if c[0] == 3 and c[1].split("-")[-1] == l and c[1].count("-") <= 1]
            if heads:
                return min(heads, key=len)
            tags = {c[1] for c in cands if c[0] == 1}
            if len(l) >= 5 and len(tags) == 1:  # a rare keyword that only one picture has
                return next(iter(tags))
        return ""


def clip_hits(kit, words: list[dict]) -> list[tuple[float, str, str]]:
    """(time, picture, word) for the words that have a picture, at least ~1s apart, and not the
    picture that was just on screen."""
    out = []
    recent = set(getattr(kit, "recent", [])[-2:])
    for w in words:
        icon = kit.clips.match(w.get("word") or w.get("text") or "")
        if not icon or (out and (out[-1][1] == icon or w["start"] - out[-1][0] < 0.7)):
            continue
        if any(o[1] == icon for o in out) or icon in recent:
            continue
        out.append((w["start"], icon, (w.get("word") or w.get("text") or "").strip(".,!?;:\"“”")))
    return out


def scene_clip(kit, icon: str, word: str, dur: float, seed: int) -> Shot:
    """A quick cut to a picture of what is being said, always moving."""
    W, H = kit.W, kit.H
    sh = Shot(W, H, dur)
    sh.clip = True
    kit.recent = (getattr(kit, "recent", []) + [icon])[-4:]
    sh.bg = paper(W, H, seed)
    style = seed % 5
    sh.sfx = [(0.0, "whoosh", 0.5)] if style == 3 else [(0.05, "pop", 0.55)]
    if icon in HOLDABLE and style in (1, 3):
        style = 4  # someone holds it up
    size = int(H * (0.42 if style in (0, 2) else 0.32))
    spr = kit.clips.sprite(icon, size)
    sh_, sw = spr[1].shape[:2]
    wordspr = title_sprite(word.upper(), H, kit.fonts, colour=NAVY, size=0.085) if style == 1 and word else None
    # a hand-drawn scribble circle or burst behind the picture
    back = kit.get(("back", style, size), lambda: _backdrop(size, style, seed))

    def draw(fr, t):
        s = pop(t, 0.05, 0.3)
        if s <= 0:
            return
        wob = math.sin(t * 2.2 + seed) * 4  # degrees
        if style == 3:  # slides in from the side with speed lines
            u = min(1.0, t / 0.3)
            cx = W * (1.2 - 0.7 * (1 - (1 - u) ** 3)) if seed % 2 else W * (-0.2 + 0.7 * (1 - (1 - u) ** 3))
        else:
            cx = W * (0.36 if style == 1 else 0.5)
        cy = H * (0.47 if style != 4 else 0.36) + math.sin(t * 2.6) * H * 0.012
        z = s * (1 + 0.06 * t / max(dur, 0.1))
        if back is not None and style in (0, 2):
            b = scaled(back, z * (1 + 0.04 * math.sin(t * 5)))
            blend(fr, b, cx - b[1].shape[1] / 2, cy - b[1].shape[0] / 2)
        img = scaled(spr, z)
        rgb, a = img
        M = cv2.getRotationMatrix2D((a.shape[1] / 2, a.shape[0] / 2), wob, 1.0)
        rgb = cv2.warpAffine(rgb, M, (a.shape[1], a.shape[0]), borderValue=(0, 0, 0))
        a = cv2.warpAffine(a, M, (a.shape[1], a.shape[0]), borderValue=0)[..., None]
        blend(fr, (rgb, a), cx - a.shape[1] / 2, cy - a.shape[0] / 2)
        if style == 3 and t < 0.45:
            for k in range(4):
                y = cy - sh_ * 0.3 + k * sh_ * 0.2
                x0 = cx + (sw * 0.6 if seed % 2 else -sw * 0.6)
                L = W * 0.12 * (1 - t / 0.45)
                cv2.line(fr, (int(x0), int(y)), (int(x0 + (L if seed % 2 else -L)), int(y)), INK, 3, cv2.LINE_AA)
        if wordspr is not None and t > 0.2:
            ws = scaled(wordspr, pop(t, 0.2))
            blend(fr, ws, W * 0.68 - ws[1].shape[1] / 2, cy - ws[1].shape[0] / 2)
    sh.overlays.append(draw)
    if style == 4:  # a faceless doodle person holding it up, cheering
        fig = kit.soldiers("plain", int(H * 0.42), pose="cheer", carry="")

        def person(fr, t):
            f = fig[int(t * 3) % len(fig)]
            h, w = f[1].shape[:2]
            blend(fr, f, W * 0.5 - w / 2, H * 0.98 - h + math.sin(t * 6) * H * 0.008)
        sh.overlays.insert(0, person)
    sh.cam = [(0, (0.5, 0.5, 1.0)), (1, (0.5, 0.5, 1.0))]
    return sh


def _backdrop(size: int, style: int, seed: int):
    if style not in (0, 2):
        return None
    r = int(size * 0.72)
    pen = Pen(r * 2 + 20, r * 2 + 20, width=4, seed=seed)
    c = r + 10
    if style == 0:  # soft scribbled circle
        pen.circle(c, c, r * 0.92, fill=(228, 218, 196, 255), width=4, wobble=1.4)
    else:  # sun-burst lines
        for k in range(14):
            a = k * 2 * math.pi / 14
            pen.line([(c + math.cos(a) * r * 0.62, c + math.sin(a) * r * 0.62),
                      (c + math.cos(a) * r * 0.95, c + math.sin(a) * r * 0.95)], width=5, colour=(214, 170, 70))
    return _rgba(pen.done())


def scene_word(kit, word: str, dur: float, seed: int) -> Shot:
    """Just the word, big, in the middle (like 'faithful')."""
    W, H = kit.W, kit.H
    sh = Shot(W, H, dur)
    sh.bg = paper(W, H, seed)
    spr = title_sprite(word, H, kit.fonts, colour=NAVY if seed % 3 else RED, size=0.15)

    def draw(fr, t):
        s = pop(t, 0.05, 0.3)
        if s > 0:
            sp = scaled(spr, s * (1 + 0.05 * t / max(dur, 0.1)))
            blend(fr, sp, W / 2 - sp[1].shape[1] / 2, H * 0.47 - sp[1].shape[0] / 2)
    sh.overlays.append(draw)
    return sh


# ======================================================================= quote cards
def scene_card(kit, text, dur, seed, quote: str, ref: str):
    """A quote or a hadith/Qur'an reference on a card inside an Islamic arch; the words appear as
    they are read, the reference fades in under it."""
    from . import scenery
    W, H = kit.W, kit.H
    sh = Shot(W, H, dur)
    sh.keep = True
    png = scenery.card(quote, ref, W, H, kit.cache, str(Path(kit.fonts) / "PatrickHand-Regular.ttf"),
                       style="arch" if ref else "scroll")
    sh.bg = np.ascontiguousarray(np.asarray(Image.open(png).convert("RGB")))
    sh.cam = [(0, (0.5, 0.5, 1.0)), (1, (0.5, 0.5, 1.06))]
    sh.sfx = [(0.0, "swish", 0.4)]
    return sh


# ======================================================================= the AI director
BEAT_HELP = {
    "strike": "riders crash into an army from behind (an attack, an impact)",
    "flank": "riders gallop around a hill (a clever move, going round)",
    "retreat": "one army runs away while the other cheers",
    "archers": "archers stand on a hill (add 'leave' when they leave it)",
    "chaos": "dust and people running everywhere (confusion, pressure, everything changed)",
    "faceoff": "two armies face each other with flags (a battle about to start)",
    "fear": "soldiers shake and sweat when they hear the hero's name (reputation, fear)",
    "name": "the hero rides in and his name is written big (introducing someone)",
    "history": "a history book opens with the hero on it (famous, remembered, legacy)",
    "against": "the hero tagged on the enemy side, 'VS' between two armies",
    "join": "the hero rides from the other side over to the Muslims (changing sides, accepting Islam)",
    "soldier": "a row of ordinary soldiers and the hero rides out in front (stands out)",
    "game": "the narrator shows a video-game character card (like a game, unreal)",
    "real": "the narrator points at a REAL stamp (true story)",
    "narrator": "only the narrator, talking to the viewer",
    "pictures": "quick cuts to pictures of the words being said",
}


def director_prompt(lines: list[str], pictures: list[str], subject: str) -> str:
    rows = "\n".join(f"{i + 1}. {t}" for i, t in enumerate(lines))
    beats = "\n".join(f"- {k}: {v}" for k, v in BEAT_HELP.items())
    return f"""You are the editor of a fast-paced stickman explainer video (Islamic history, hand-drawn
doodle style, off-white paper). The video is about {subject or "the person in the story"}. A narrator
stickman appears only for the hook, when he speaks to the viewer, and at the end. For each numbered
line of the voiceover, pick what is on screen.

Scenes you can use:
{beats}

Pictures you can cut to (flat clipart of objects and places; use these names exactly):
{", ".join(pictures)}

Rules:
- Something new on screen every 1-3 seconds: give each line 1-4 pictures, each tied to a word in that
  line where it should appear.
- Act out the story when the line describes an action; use "pictures" for ideas and facts.
- Never show the Prophet (peace be upon him), other prophets, or the best-known Companions as figures.
- "titles": at most two short key phrases in capitals that pop up big (2-4 words each), or none.

Answer with only a JSON array, one object per line, like:
[{{"scene": "faceoff", "titles": ["REVENGE"], "pictures": [{{"word": "Quraysh", "picture": "camping"}}]}}]

Lines:
{rows}"""


def plan_with_ai(lines: list[str], llm, cfg: dict, clips: "Clipart", subject: str, log=print) -> list[dict | None]:
    """The AI's choice of scene, big words and pictures for every line (None where it gave nothing)."""
    import json
    plans: list[dict | None] = [None] * len(lines)
    names = sorted(clips.names)
    for a in range(0, len(lines), 30):
        chunk = lines[a:a + 30]
        try:
            raw = llm(director_prompt(chunk, names, subject), cfg)
            m = re.search(r"\[.*\]", raw, re.S)
            got = json.loads(m.group(0)) if m else []
        except Exception as e:  # noqa: BLE001
            log(f"planning by AI failed ({str(e)[:120]}) - using the built-in rules")
            got = []
        for j, g in enumerate(got[:len(chunk)]):
            if not isinstance(g, dict):
                continue
            scene = str(g.get("scene") or "").strip().lower()
            pics = []
            for p in g.get("pictures") or []:
                if isinstance(p, dict) and str(p.get("picture")) in clips.names and not NO_MATCH.search(str(p.get("picture"))):
                    pics.append((str(p.get("word") or ""), str(p["picture"])))
            titles = [str(t).upper()[:28] for t in (g.get("titles") or []) if str(t).strip()][:2]
            plans[a + j] = {"scene": scene if scene in BEAT_HELP else "", "titles": titles, "pictures": pics[:4]}
    return plans


def hits_from_plan(plan: dict, words: list[dict]) -> list[tuple[float, str, str]]:
    """The AI's pictures placed at the time their word is said."""
    out, used = [], set()
    for word, pic in plan.get("pictures") or []:
        key = re.sub(r"\W+", "", word.lower())
        for k, w in enumerate(words):
            if k in used:
                continue
            if re.sub(r"\W+", "", (w.get("word") or "").lower()) == key:
                out.append((w["start"], pic, w.get("word", "").strip(".,!?")))
                used.add(k)
                break
    out.sort()
    keep = []
    for h in out:
        if not keep or h[0] - keep[-1][0] >= 0.7:
            keep.append(h)
    return keep


# ======================================================================= the whole video
def make_video_shots(lines: list[dict], words: list[dict], total: float, cast: dict, W: int, H: int,
                     fonts: str, cache: Path, out_dir: Path, plans: list | None = None, log=print,
                     progress=None) -> tuple[list[dict], list]:
    """Every line of the voiceover drawn and rendered: [{src, dur}] and the sound effects."""
    out_dir.mkdir(parents=True, exist_ok=True)
    kit = Kit(W, H, cast, cache, fonts, lines=[l["text"] for l in lines])
    shots, events, t_line, n = [], [], 0.0, 0
    for i, ln in enumerate(lines):
        start = ln["start"] if i else 0.0
        end = lines[i + 1]["start"] if i + 1 < len(lines) else total
        d = max(0.3, end - start)
        ws = [dict(w, start=w["start"] - start, end=w["end"] - start) for w in words
              if start - 0.05 <= w["start"] < end - 0.05]
        plan = plans[i] if plans and i < len(plans) else None
        made = shots_for_line(kit, ln["text"], d, i, len(lines), i * 7 + 3, words=ws, plan=plan)
        # the shots must fill the line exactly
        got = sum(s.dur for s in made)
        if made and abs(got - d) > 1e-3:
            made[-1].dur = max(0.2, made[-1].dur + d - got)
        events += sfx_events(made, t_line)
        for sh in made:
            out = str(out_dir / f"shot_{n:05d}.mp4")
            render(sh, out, fade_in=(n == 0))
            shots.append({"src": out, "dur": sh.dur})
            n += 1
        t_line += d
        if progress:
            progress((i + 1) / len(lines), f"Drawing scenes ({i + 1} of {len(lines)})")
        if (i + 1) % 20 == 0:
            log(f"drew {i + 1}/{len(lines)} lines ({n} shots)")
    return shots, events
